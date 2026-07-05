"""Nightly orchestrator.

Flow: scrape -> dedup -> deep JD analysis + strict filters -> geo/priority ->
tailor CV -> ATS score -> interview probability -> persist.

Run:  python scripts/nightly_pipeline.py
Cron: see README.md
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import yaml
from dotenv import load_dotenv

load_dotenv()

from src import database as db  # noqa: E402
from src.notifier import notify_new_jobs  # noqa: E402
from src.processor import (  # noqa: E402
    LLMClient, load_master_resume, should_process_job, tailor_and_score_job,
)
from src.scraper import scrape_all  # noqa: E402
from src.utils import (  # noqa: E402
    calculate_priority, dedup_hash, distance_from_bremen, geocode, setup_logging,
)

log = setup_logging("pipeline")


def load_config(path: str = "config.yaml") -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def run() -> None:
    start = datetime.now(timezone.utc)
    log.info("===== Nightly pipeline start %s =====", start.isoformat())

    config = load_config()
    llm = LLMClient(config)
    master = load_master_resume(config.get("master_resume_path", "master_resume.yaml"))
    session = db.get_session()

    stats = {"scraped": 0, "duplicates": 0, "dropped": 0, "passed": 0, "errors": 0}
    notify_list: list[dict] = []

    try:
        for job in scrape_all(config):
            stats["scraped"] += 1
            h = dedup_hash(job["company"], job["title"], job["location_raw"])
            if db.job_exists(session, h):
                stats["duplicates"] += 1
                continue

            try:
                passed, analysis, drop_reason = should_process_job(llm, job)

                # Geo + priority (needed even for logging dropped jobs' context)
                coords = geocode(analysis.get("parsed_location") or job["location_raw"])
                dist = distance_from_bremen(coords)
                priority = calculate_priority(
                    job["location_raw"], dist,
                    analysis.get("is_remote_germany", False),
                    analysis.get("german_level"),
                    analysis.get("country"),
                )

                # International jobs with a required local language -> drop
                if passed and priority == 4 and analysis.get("other_language_required"):
                    passed = False
                    drop_reason = (
                        f"International role requires local language: "
                        f"{analysis['other_language_required']}"
                    )
                if passed and priority is None:
                    passed = False
                    drop_reason = "Could not assign location priority"

                row = db.Job(
                    dedup_hash=h,
                    source=job["source"],
                    external_id=job.get("external_id"),
                    title=job["title"],
                    company=job["company"],
                    location_raw=job["location_raw"],
                    url=job.get("url"),
                    description=job.get("description"),
                    posted_date=str(job.get("posted_date") or ""),
                    parsed_location=analysis.get("parsed_location"),
                    latitude=coords[0] if coords else None,
                    longitude=coords[1] if coords else None,
                    distance_km=dist,
                    priority=priority,
                    min_years_experience=analysis.get("min_years_experience"),
                    german_level=analysis.get("german_level"),
                    is_remote_germany=bool(analysis.get("is_remote_germany")),
                    is_genuine_data_role=bool(analysis.get("is_genuine_data_role")),
                    data_focus_area=analysis.get("data_focus_area"),
                    data_tools_mentioned=json.dumps(
                        analysis.get("data_tools_mentioned", []), ensure_ascii=False
                    ),
                    data_relevance_confidence=analysis.get("data_relevance_confidence"),
                    passed_filters=passed,
                    drop_reason=drop_reason,
                    status=db.DEFAULT_STATUS,
                    processed_at=datetime.now(timezone.utc),
                )

                if passed:
                    scores = tailor_and_score_job(
                        llm, master, job, analysis, priority, dist, config
                    )
                    for k, v in scores.items():
                        setattr(row, k, v)
                    stats["passed"] += 1
                    if priority in (1, 2):
                        notify_list.append({
                            "company": job["company"], "title": job["title"],
                            "priority": priority, "distance_km": dist,
                            "ats_score": row.ats_score,
                            "interview_prob": row.interview_prob,
                            "url": job.get("url"),
                        })
                    log.info("PASS  P%s %s — %s (ATS %s, prob %s%%)",
                             priority, job["company"], job["title"],
                             row.ats_score, row.interview_prob)
                else:
                    stats["dropped"] += 1
                    log.info("DROP  %s — %s: %s", job["company"], job["title"], drop_reason)

                session.add(row)
                session.commit()

            except Exception as exc:  # noqa: BLE001 — one job must never kill the run
                stats["errors"] += 1
                session.rollback()
                log.exception("Job processing error for %r: %s", job.get("title"), exc)
    finally:
        session.close()

    dur = (datetime.now(timezone.utc) - start).total_seconds()
    log.info("===== Done in %.0fs | %s =====", dur, stats)
    notify_new_jobs(notify_list, stats)


if __name__ == "__main__":
    run()
