"""Seed the DB with realistic fake jobs for offline dashboard testing.

Includes genuine data roles that pass, plus jobs that must be dropped for
German-level, experience, or non-data reasons. No API keys needed.

Run: python scripts/seed_sample_data.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv

load_dotenv()

from src import database as db  # noqa: E402
from src.utils import dedup_hash  # noqa: E402

SAMPLES = [
    # ------------------------------ PASSING JOBS ------------------------------
    dict(source="seed", title="Junior Data Analyst", company="OHB System AG",
         location_raw="Bremen, Germany", parsed_location="Bremen, Germany",
         url="https://example.com/ohb", distance_km=4.2, priority=1,
         german_level="B1", min_years_experience=1, is_genuine_data_role=True,
         data_focus_area="data analysis",
         tools=["SQL", "Python", "Power BI", "Excel"],
         data_relevance_confidence=95, ats_score=86, interview_prob=38,
         ats_justification="Strong keyword and tooling overlap; junior level fits.",
         interview_reason="P1 location and tight skill match, junior market is competitive.",
         status="Applied",
         description="Analyze satellite telemetry data with SQL and Python, build Power BI dashboards for engineering teams. English working language, German B1 a plus."),
    dict(source="seed", title="Data Engineer (m/w/d)", company="EWE AG",
         location_raw="Oldenburg, Germany", parsed_location="Oldenburg, Germany",
         url="https://example.com/ewe", distance_km=42.0, priority=1,
         german_level="A2", min_years_experience=2, is_genuine_data_role=True,
         data_focus_area="data engineering",
         tools=["Airflow", "Python", "Snowflake", "dbt", "SQL"],
         data_relevance_confidence=98, ats_score=81, interview_prob=31,
         ats_justification="Airflow/AWS thesis maps directly to the stack.",
         interview_reason="Close P1 commute and pipeline experience; 2y minimum is the edge.",
         status="Interview call",
         description="Build ELT pipelines with Airflow and dbt into Snowflake. 2+ years experience. English-speaking team."),
    dict(source="seed", title="BI Developer", company="Otto Group",
         location_raw="Hamburg, Germany", parsed_location="Hamburg, Germany",
         url="https://example.com/otto", distance_km=95.0, priority=2,
         german_level="B1", min_years_experience=None, is_genuine_data_role=True,
         data_focus_area="business intelligence",
         tools=["Power BI", "SQL", "DAX", "Azure"],
         data_relevance_confidence=92, ats_score=78, interview_prob=24,
         ats_justification="PL-300 preparation and BI coursework align well.",
         interview_reason="P2 distance, solid BI fit, large applicant pool in Hamburg.",
         status="None",
         description="Develop Power BI reports and semantic models on Azure. Junior candidates welcome. German B1, English fluent."),
    dict(source="seed", title="Analytics Engineer (Remote Germany)", company="GetYourGuide",
         location_raw="Remote, Germany", parsed_location="Berlin, Germany (remote)",
         url="https://example.com/gyg", distance_km=None, priority=3,
         german_level="None", min_years_experience=1, is_genuine_data_role=True,
         is_remote_germany=True, data_focus_area="analytics",
         tools=["dbt", "SQL", "Looker", "BigQuery"],
         data_relevance_confidence=97, ats_score=74, interview_prob=19,
         ats_justification="Modern stack overlap; dbt not yet on the CV explicitly.",
         interview_reason="Remote roles attract many applicants; English-only helps.",
         status="In progress",
         description="Own dbt models in BigQuery, partner with product analytics. Fully remote within Germany, English-only environment."),
    dict(source="seed", title="Data Analyst", company="Booking.com",
         location_raw="Amsterdam, Netherlands", parsed_location="Amsterdam, Netherlands",
         url="https://example.com/booking", distance_km=290.0, priority=4,
         german_level="None", min_years_experience=2, is_genuine_data_role=True,
         data_focus_area="data analysis",
         tools=["SQL", "Python", "Tableau", "A/B testing"],
         data_relevance_confidence=94, ats_score=79, interview_prob=15,
         ats_justification="Experimentation coursework and SQL depth match.",
         interview_reason="International P4; relocation adds friction despite English-only.",
         status="None",
         description="Run A/B tests and product analytics in SQL/Python. English-only, no Dutch required. Visa sponsorship available."),

    # ------------------------------ DROPPED JOBS ------------------------------
    dict(source="seed", title="Senior Data Scientist", company="Allianz",
         location_raw="München, Germany", parsed_location="Munich, Germany",
         distance_km=580.0, priority=3, german_level="B1",
         min_years_experience=5, is_genuine_data_role=True,
         data_focus_area="data science", tools=["Python", "MLflow"],
         data_relevance_confidence=96, passed=False,
         drop_reason="Requires >2 years experience (5)",
         description="5+ years in ML required."),
    dict(source="seed", title="Data Analyst (m/w/d)", company="Sparkasse Bremen",
         location_raw="Bremen, Germany", parsed_location="Bremen, Germany",
         distance_km=3.0, priority=1, german_level="C1",
         min_years_experience=1, is_genuine_data_role=True,
         data_focus_area="data analysis", tools=["SQL", "Excel"],
         data_relevance_confidence=90, passed=False,
         drop_reason="German level too high: C1 (verhandlungssicher)",
         description="Verhandlungssicheres Deutsch erforderlich."),
    dict(source="seed", title="Business Analyst", company="Deutsche Bahn",
         location_raw="Frankfurt, Germany", parsed_location="Frankfurt, Germany",
         distance_km=340.0, priority=3, german_level="B1",
         min_years_experience=1, is_genuine_data_role=False,
         data_focus_area="other", tools=[],
         data_relevance_confidence=20, passed=False,
         drop_reason="Not a genuine data role (process/requirements analysis, no data tooling)",
         description="Requirements engineering and stakeholder workshops; no data tooling mentioned."),
    dict(source="seed", title="Data Analyst", company="Carrefour",
         location_raw="Paris, France", parsed_location="Paris, France",
         distance_km=700.0, priority=None, german_level="None",
         min_years_experience=1, is_genuine_data_role=True,
         data_focus_area="data analysis", tools=["SQL", "Tableau"],
         data_relevance_confidence=93, passed=False,
         drop_reason="International role requires local language: French",
         description="French fluency required."),
]


def run() -> None:
    session = db.get_session()
    added = 0
    try:
        for s in SAMPLES:
            h = dedup_hash(s["company"], s["title"], s["location_raw"])
            if db.job_exists(session, h):
                continue
            row = db.Job(
                dedup_hash=h,
                source=s["source"],
                title=s["title"],
                company=s["company"],
                location_raw=s["location_raw"],
                parsed_location=s.get("parsed_location"),
                url=s.get("url"),
                description=s.get("description"),
                distance_km=s.get("distance_km"),
                priority=s.get("priority"),
                german_level=s.get("german_level"),
                min_years_experience=s.get("min_years_experience"),
                is_remote_germany=s.get("is_remote_germany", False),
                is_genuine_data_role=s.get("is_genuine_data_role", False),
                data_focus_area=s.get("data_focus_area"),
                data_tools_mentioned=json.dumps(s.get("tools", [])),
                data_relevance_confidence=s.get("data_relevance_confidence"),
                ats_score=s.get("ats_score"),
                ats_justification=s.get("ats_justification"),
                interview_prob=s.get("interview_prob"),
                interview_reason=s.get("interview_reason"),
                passed_filters=s.get("passed", True),
                drop_reason=s.get("drop_reason"),
                status=s.get("status", db.DEFAULT_STATUS),
                processed_at=datetime.now(timezone.utc),
            )
            session.add(row)
            added += 1
        session.commit()
        print(f"Seeded {added} sample jobs into {db.DB_PATH}")
    finally:
        session.close()


if __name__ == "__main__":
    run()
