"""Telegram notifications for new P1/P2 opportunities.

Setup (one-time):
1. Message @BotFather on Telegram -> /newbot -> copy the token
2. Message your new bot once (any text), then open
   https://api.telegram.org/bot<TOKEN>/getUpdates and copy your chat id
3. Put both in .env as TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID
"""
from __future__ import annotations

import os
from typing import List

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from src.utils import setup_logging

log = setup_logging("notifier")


def _enabled() -> bool:
    return bool(os.getenv("TELEGRAM_BOT_TOKEN") and os.getenv("TELEGRAM_CHAT_ID"))


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=20))
def _send(text: str) -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    resp = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={
            "chat_id": os.environ["TELEGRAM_CHAT_ID"],
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        },
        timeout=20,
    )
    resp.raise_for_status()


def notify_new_jobs(jobs: List[dict], stats: dict) -> None:
    """Send a summary after the nightly run. `jobs` = new P1/P2 passes,
    each: {company,title,priority,distance_km,ats_score,interview_prob,url}."""
    if not _enabled():
        log.info("Telegram not configured, skipping notification")
        return
    try:
        lines = [
            "🎯 <b>Nightly job run finished</b>",
            f"Scraped {stats.get('scraped',0)} · passed {stats.get('passed',0)} "
            f"· dropped {stats.get('dropped',0)} · dupes {stats.get('duplicates',0)}",
        ]
        if jobs:
            lines.append(f"\n<b>New P1/P2 opportunities ({len(jobs)}):</b>")
            for j in jobs[:15]:
                dist = f"{j['distance_km']:.0f} km" if j.get("distance_km") is not None else "?"
                lines.append(
                    f"• P{j['priority']} <b>{j['company']}</b> — {j['title']}\n"
                    f"  {dist} · ATS {j.get('ats_score','?')} · "
                    f"prob {j.get('interview_prob','?')}%\n"
                    f"  {j.get('url','')}"
                )
            if len(jobs) > 15:
                lines.append(f"…and {len(jobs) - 15} more on the dashboard.")
        else:
            lines.append("\nNo new P1/P2 jobs tonight.")
        _send("\n".join(lines))
        log.info("Telegram notification sent (%d P1/P2 jobs)", len(jobs))
    except Exception as exc:  # noqa: BLE001 — notification failure must not fail the run
        log.error("Telegram notification failed: %s", exc)
