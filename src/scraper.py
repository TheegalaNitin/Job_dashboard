"""Apify scraping wrappers — Germany-focused actor lineup.

Platforms and actors (verified July 2026):
  linkedin       crawlworks/linkedin-jobs-scraper      (query+location, timePostedRange, $1/1K)
  indeed         automation-lab/indeed-scraper         (country=DE param, full descriptions, $3/1K)
  stepstone      unfenced-group/stepstone-de-scraper   (German board, $1.50/1K)
  arbeitsagentur unfenced-group/arbeitsagentur-de-scraper (federal board, radius filter, ~$2/1K)
  xing           easyapi/xing-jobs-scraper             (German-native)

Each platform maps raw actor items to the common job dict:
    {source, external_id, title, company, location_raw, url, description, posted_date}
Actor IDs and input overrides live in config.yaml (`extra_input` merges last,
so any field-name drift is fixable in config without touching code).
"""
from __future__ import annotations

import os
from typing import Iterable, List
from urllib.parse import urlencode

from apify_client import ApifyClient
from tenacity import retry, stop_after_attempt, wait_exponential

from src.utils import setup_logging

log = setup_logging("scraper")


def _client() -> ApifyClient:
    return ApifyClient(os.environ["APIFY_TOKEN"])


@retry(stop=stop_after_attempt(2), wait=wait_exponential(min=5, max=60))
def _run_actor(actor_id: str, run_input: dict, max_items: int) -> List[dict]:
    client = _client()
    log.info("Running actor %s with input keys %s", actor_id, list(run_input))
    run = client.actor(actor_id).call(run_input=run_input, timeout_secs=1800)
    items = list(
        client.dataset(run["defaultDatasetId"]).iterate_items(limit=max_items)
    )
    log.info("Actor %s returned %d items", actor_id, len(items))
    return items


def _get(d: dict, *keys, default=""):
    for k in keys:
        if d.get(k):
            return d[k]
    return default


# ------------------------------------------------------------ normalizers ---
def _norm_linkedin(item: dict) -> dict:
    # crawlworks output: jobTitle, companyName, location, jobUrl,
    # jobDescription, postedDate, salary, employmentType, seniorityLevel
    return {
        "source": "linkedin",
        "external_id": str(_get(item, "jobUrl", "jobId", "id"))[-40:],
        "title": _get(item, "jobTitle", "title"),
        "company": _get(item, "companyName", "company"),
        "location_raw": _get(item, "location", "jobLocation"),
        "url": _get(item, "jobUrl", "url", "link"),
        "description": _get(item, "jobDescription", "description", "descriptionText"),
        "posted_date": _get(item, "postedDate", "postedTime", "publishedAt"),
    }


def _norm_indeed(item: dict) -> dict:
    # automation-lab output: title, company, location, salary, jobType,
    # datePosted, description, jobUrl, jobId, isRemote
    return {
        "source": "indeed",
        "external_id": str(_get(item, "jobId", "id", "jobKey")),
        "title": _get(item, "title", "positionName"),
        "company": _get(item, "company", "companyName"),
        "location_raw": _get(item, "location"),
        "url": _get(item, "jobUrl", "url", "externalApplyLink"),
        "description": _get(item, "description", "descriptionText"),
        "posted_date": _get(item, "datePosted", "postedAt", "date"),
    }


def _norm_stepstone(item: dict) -> dict:
    return {
        "source": "stepstone",
        "external_id": str(_get(item, "id", "jobId", "url"))[-40:],
        "title": _get(item, "title", "jobTitle", "name"),
        "company": _get(item, "company", "companyName", "employer"),
        "location_raw": _get(item, "location", "city", "locations"),
        "url": _get(item, "url", "jobUrl", "link"),
        "description": _get(item, "description", "descriptionText", "fullDescription",
                            "descriptionMarkdown", "text"),
        "posted_date": _get(item, "datePosted", "postedAt", "onlineDate", "date"),
    }


def _norm_arbeitsagentur(item: dict) -> dict:
    return {
        "source": "arbeitsagentur",
        "external_id": str(_get(item, "refnr", "id", "hashId", "url"))[-40:],
        "title": _get(item, "titel", "title", "beruf", "jobTitle"),
        "company": _get(item, "arbeitgeber", "employer", "company", "companyName"),
        "location_raw": _get(item, "arbeitsort", "location", "ort", "city"),
        "url": _get(item, "url", "externeUrl", "link", "jobUrl"),
        "description": _get(item, "stellenbeschreibung", "description",
                            "descriptionText", "text"),
        "posted_date": _get(item, "aktuelleVeroeffentlichungsdatum", "datePosted",
                            "publishedAt", "eintrittsdatum"),
    }


def _norm_xing(item: dict) -> dict:
    return {
        "source": "xing",
        "external_id": str(_get(item, "id", "jobId", "url"))[-40:],
        "title": _get(item, "title", "jobTitle"),
        "company": _get(item, "companyName", "company"),
        "location_raw": _get(item, "location", "city"),
        "url": _get(item, "url", "link", "jobUrl"),
        "description": _get(item, "description", "descriptionText"),
        "posted_date": _get(item, "activatedAt", "postedAt", "date"),
    }


NORMALIZERS = {
    "linkedin": _norm_linkedin,
    "indeed": _norm_indeed,
    "stepstone": _norm_stepstone,
    "arbeitsagentur": _norm_arbeitsagentur,
    "xing": _norm_xing,
}


# ---------------------------------------------------------------- inputs ----
def _build_input(platform: str, query: str, location: str, max_items: int,
                 actor_cfg: dict) -> dict:
    """Base inputs use the VERIFIED field names for linkedin/indeed; German
    boards use best-effort names. `extra_input` from config.yaml merges last,
    so you can correct any field there without touching code."""
    base: dict
    if platform == "linkedin":
        base = {
            "query": query,
            "location": location,
            "jobsToFetch": max_items,
            # seconds: 86400=24h, 259200=3d, 604800=7d, 2592000=30d
            "timePostedRange": str(actor_cfg.get("time_posted_seconds", 604800)),
            # onSite defaults true while remote/hybrid default off — set all
            # three so remote-Germany jobs are not silently excluded:
            "onSite": True, "remote": True, "hybrid": True,
        }
    elif platform == "indeed":
        base = {
            "query": query,
            "location": location,
            "country": "DE",
            "maxItems": max_items,
            "includeDescription": True,
        }
    elif platform == "stepstone":
        base = {"searchQueries": [query], "location": location,
                "maxResultsPerQuery": max_items, "maxResults": max_items,
                "includeJobDetails": True}
    elif platform == "arbeitsagentur":
        base = {"searchQuery": query, "location": location,
                "locationRadius": 50, "maxItems": max_items,
                "fetchDetails": True}
    elif platform == "xing":
        search_url = "https://www.xing.com/jobs/search?" + urlencode(
            {"keywords": query, "location": location}
        )
        base = {"searchUrls": [search_url], "maxItems": max_items}
    else:
        base = {"query": query, "location": location, "maxItems": max_items}
    base.update(actor_cfg.get("extra_input", {}))
    return base


# ------------------------------------------------------------------ main ----
def scrape_all(config: dict) -> Iterable[dict]:
    """Run every (platform x query) combo from config.yaml, yield normalized
    job dicts. One failing platform never stops the others."""
    actors = config.get("apify_actors", {})
    max_items = int(config.get("max_items_per_search", 40))

    for search in config.get("searches", []):
        query = search["query"]
        location = search.get("location", "Germany")
        platforms = search.get("platforms", list(actors.keys()))
        for platform in platforms:
            actor_cfg = actors.get(platform)
            if not actor_cfg or not actor_cfg.get("actor_id"):
                log.warning("No actor configured for %s, skipping", platform)
                continue
            try:
                items = _run_actor(
                    actor_cfg["actor_id"],
                    _build_input(platform, query, location, max_items, actor_cfg),
                    max_items,
                )
            except Exception as exc:  # noqa: BLE001
                log.error("Scrape failed %s/%r: %s", platform, query, exc)
                continue
            norm = NORMALIZERS.get(platform, _norm_indeed)
            for item in items:
                job = norm(item)
                if job["title"] and job["company"]:
                    yield job