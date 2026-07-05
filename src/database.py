"""SQLite persistence layer (SQLAlchemy 2.0 style).

One table: `jobs`. Every scraped job gets a row; jobs dropped by filters keep
their drop_reason so the pipeline is auditable from the dashboard.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean, Column, DateTime, Float, Integer, String, Text, create_engine,
)
from sqlalchemy.orm import declarative_base, sessionmaker

DB_PATH = os.getenv("DB_PATH", "data/jobs.db")

Base = declarative_base()

# The dashboard status dropdown MUST use exactly these options, in this order.
STATUS_OPTIONS = ["None", "Applied", "In progress", "Rejected", "Interview call", "HR round"]
DEFAULT_STATUS = "None"


class Job(Base):
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # Identity / dedup
    dedup_hash = Column(String(64), unique=True, index=True, nullable=False)
    source = Column(String(32))                 # linkedin / indeed / xing / jobteaser / seed
    external_id = Column(String(255))

    # Core job data
    title = Column(String(500))
    company = Column(String(300))
    location_raw = Column(String(300))
    url = Column(Text)
    description = Column(Text)
    posted_date = Column(String(64))

    # Geo / priority
    parsed_location = Column(String(300))
    latitude = Column(Float)
    longitude = Column(Float)
    distance_km = Column(Float)
    priority = Column(Integer)                  # 1..4 (see utils.calculate_priority)

    # JD analysis (LLM)
    min_years_experience = Column(Integer, nullable=True)
    german_level = Column(String(16))           # None/A1/A2/B1/B2/C1/Native
    is_remote_germany = Column(Boolean, default=False)
    is_genuine_data_role = Column(Boolean, default=False)
    data_focus_area = Column(String(64))
    data_tools_mentioned = Column(Text)         # JSON-encoded list
    data_relevance_confidence = Column(Integer)

    # Tailoring / scoring
    ats_score = Column(Integer, nullable=True)
    ats_justification = Column(Text)
    interview_prob = Column(Integer, nullable=True)
    interview_reason = Column(Text)
    tailored_cv_path = Column(Text)             # ATS single-column format
    german_cv_path = Column(Text)               # German Lebenslauf format

    # Workflow
    status = Column(String(32), default=DEFAULT_STATUS, nullable=False)
    passed_filters = Column(Boolean, default=False)
    drop_reason = Column(Text)

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    processed_at = Column(DateTime, nullable=True)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Job {self.id} {self.company} – {self.title} P{self.priority}>"


_engine = None
_SessionFactory = None


def _migrate(engine) -> None:
    """Lightweight forward-migration: add any columns missing from an
    existing SQLite file (created by an older version of this code)."""
    from sqlalchemy import inspect, text
    existing = {c["name"] for c in inspect(engine).get_columns("jobs")}
    wanted = {c.name: c.type for c in Job.__table__.columns}
    with engine.begin() as conn:
        for name, ctype in wanted.items():
            if name not in existing:
                conn.execute(text(f"ALTER TABLE jobs ADD COLUMN {name} {ctype}"))


def get_engine():
    global _engine
    if _engine is None:
        os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
        _engine = create_engine(f"sqlite:///{DB_PATH}", future=True)
        Base.metadata.create_all(_engine)
        _migrate(_engine)
    return _engine


def get_session():
    """Return a new Session. Caller is responsible for closing it."""
    global _SessionFactory
    if _SessionFactory is None:
        _SessionFactory = sessionmaker(bind=get_engine(), future=True)
    return _SessionFactory()


def job_exists(session, dedup_hash: str) -> bool:
    return session.query(Job.id).filter(Job.dedup_hash == dedup_hash).first() is not None


def update_status(session, job_id: int, new_status: str) -> None:
    if new_status not in STATUS_OPTIONS:
        raise ValueError(f"Invalid status {new_status!r}; must be one of {STATUS_OPTIONS}")
    session.query(Job).filter(Job.id == job_id).update({"status": new_status})
    session.commit()
