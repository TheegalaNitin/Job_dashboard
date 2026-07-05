"""Geo, priority, dedup and logging helpers."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
from logging.handlers import RotatingFileHandler
from typing import Optional, Tuple

from geopy.distance import geodesic
from geopy.geocoders import Nominatim
from tenacity import retry, stop_after_attempt, wait_exponential

# Bremen Lehe reference point (fixed per spec)
BREMEN_LEHE = (53.168, 8.692)

GEOCODE_CACHE_PATH = os.getenv("GEOCODE_CACHE_PATH", "data/geocode_cache.json")
LOG_DIR = os.getenv("LOG_DIR", "logs")

_cache_lock = threading.Lock()
_geolocator = Nominatim(user_agent="bremen_data_job_pipeline")
_last_nominatim_call = 0.0


# ---------------------------------------------------------------- logging ---
def setup_logging(name: str = "pipeline") -> logging.Logger:
    os.makedirs(LOG_DIR, exist_ok=True)
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")

    fh = RotatingFileHandler(
        os.path.join(LOG_DIR, f"{name}.log"), maxBytes=5_000_000, backupCount=5
    )
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


log = setup_logging("utils")


# ------------------------------------------------------------------ dedup ---
def _norm(s: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def dedup_hash(company: str, title: str, location: str) -> str:
    """Stable hash so the same job scraped from two portals collapses to one row."""
    key = f"{_norm(company)}|{_norm(title)}|{_norm(location)}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


# -------------------------------------------------------------- geocoding ---
def _load_cache() -> dict:
    if os.path.exists(GEOCODE_CACHE_PATH):
        try:
            with open(GEOCODE_CACHE_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            log.warning("Geocode cache corrupt, starting fresh")
    return {}


def _save_cache(cache: dict) -> None:
    os.makedirs(os.path.dirname(GEOCODE_CACHE_PATH) or ".", exist_ok=True)
    tmp = GEOCODE_CACHE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=1)
    os.replace(tmp, GEOCODE_CACHE_PATH)


REMOTE_PATTERNS = re.compile(
    r"\b(remote|home\s*office|homeoffice|100\s*%\s*remote|fully\s+remote|deutschlandweit)\b",
    re.IGNORECASE,
)
GERMANY_HINTS = re.compile(r"\b(germany|deutschland|de)\b", re.IGNORECASE)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=15))
def _nominatim_geocode(query: str):
    # Respect Nominatim's 1 req/sec policy
    global _last_nominatim_call
    delta = time.time() - _last_nominatim_call
    if delta < 1.1:
        time.sleep(1.1 - delta)
    _last_nominatim_call = time.time()
    return _geolocator.geocode(query, timeout=10)


def geocode(location: str) -> Optional[Tuple[float, float]]:
    """Geocode with persistent local cache. Returns (lat, lon) or None."""
    key = _norm(location)
    if not key or REMOTE_PATTERNS.search(key):
        return None
    with _cache_lock:
        cache = _load_cache()
        if key in cache:
            val = cache[key]
            return tuple(val) if val else None
    try:
        result = _nominatim_geocode(location)
    except Exception as exc:  # noqa: BLE001 - never let geocoding kill the run
        log.warning("Geocode failed for %r: %s", location, exc)
        result = None
    coords = (result.latitude, result.longitude) if result else None
    with _cache_lock:
        cache = _load_cache()
        cache[key] = list(coords) if coords else None
        _save_cache(cache)
    return coords


def distance_from_bremen(coords: Optional[Tuple[float, float]]) -> Optional[float]:
    if coords is None:
        return None
    return round(geodesic(BREMEN_LEHE, coords).km, 1)


# ---------------------------------------------------------------- priority ---
def calculate_priority(
    location_raw: str,
    distance_km: Optional[float],
    is_remote_germany: bool,
    german_level: Optional[str],
    country_hint: Optional[str] = None,
) -> Optional[int]:
    """
    Priority 1: <= 50 km from Bremen Lehe
    Priority 2: <= 100 km
    Priority 3: rest of Germany, incl. remote/hybrid Germany
    Priority 4: international, ONLY if no local-language requirement
                (for non-German international roles, german_level must be
                 None-like; a role in e.g. France requiring French would be
                 dropped upstream by the JD analyzer's language check).
    Returns None if the job cannot be assigned (caller should drop it).
    """
    loc = (location_raw or "").lower()
    in_germany = bool(GERMANY_HINTS.search(loc)) or is_remote_germany or (
        country_hint and country_hint.lower() in ("germany", "deutschland", "de")
    )

    if distance_km is not None and in_germany:
        if distance_km <= 50:
            return 1
        if distance_km <= 100:
            return 2
        return 3
    if in_germany:
        return 3  # remote-Germany or ungecodable German location
    # International: only acceptable if no local language requirement.
    if german_level in (None, "", "None"):
        return 4
    return None


PRIORITY_LABELS = {1: "P1 ≤50km", 2: "P2 ≤100km", 3: "P3 Germany", 4: "P4 International"}


# --------------------------------------------------- regex safety net -------
GERMAN_HARD_BLOCK = re.compile(
    r"\b(muttersprache|native\s+(german\s+)?speaker|german\s*[:\-]?\s*(b2|c1|c2)|"
    r"deutsch\s*[:\-]?\s*(b2|c1|c2)|fließend(es)?\s+deutsch|verhandlungssicher)\b",
    re.IGNORECASE,
)


def regex_german_block(text: str) -> bool:
    """Cheap pre-LLM safety net: obvious B2+/native requirements."""
    return bool(GERMAN_HARD_BLOCK.search(text or ""))
