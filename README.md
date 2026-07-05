# 🎯 Bremen Data Job Automation

Fully automated nightly job search for data roles (Analyst / Engineer / BI /
Science / Analytics / ML / DataOps): scrape → deep JD analysis → strict
filters → tailored human-sounding CV (.docx) → ATS score → realistic interview
probability → Streamlit command center.

## Hard rules baked in

- Drops any job requiring **German B2/C1/native** (LLM check + regex safety net for "Muttersprache", "verhandlungssicher", etc.)
- Drops any job with **minimum experience > 2 years** (ranges use the minimum: "2–4 years" passes)
- Location priorities from **Bremen Lehe (53.168, 8.692)**: P1 ≤50 km · P2 ≤100 km · P3 rest of Germany incl. remote/hybrid DE · P4 international only if no local-language requirement
- Only **genuine data roles** proceed — the JD analyzer classifies by content (tools, responsibilities, outcomes), never by title alone
- Dashboard status dropdown is exactly: `None` (default), `Applied`, `In progress`, `Rejected`, `Interview call`, `HR round`

## Setup

```bash
git clone <this-repo> && cd job_automation
cp .env.example .env                       # fill in APIFY_TOKEN, ANTHROPIC_API_KEY, XAI_API_KEY
cp master_resume.example.yaml master_resume.yaml   # fill with your real content
docker compose build
```

### 1. Test offline first (no API keys needed)

```bash
docker compose run --rm pipeline python scripts/seed_sample_data.py
docker compose up -d dashboard
# open http://localhost:8501
```

### 2. Real run

```bash
docker compose run --rm pipeline
```

### 3. Nightly cron (host crontab, 02:30 every night)

```cron
30 2 * * * cd /path/to/job_automation && /usr/bin/docker compose run --rm pipeline >> logs/cron.log 2>&1
```

## Adding your master resume & style samples

1. **`master_resume.yaml`** — your full truthful content. The tailor only
   rewrites the summary and bullets; it never invents employers, dates, or numbers.
2. **`style_samples/*.txt`** — paste the text of CVs whose tone/structure you
   want matched (e.g. your German-style Lebenslauf bullets). Up to 3 files are
   injected as few-shot style anchors into the tailor prompt automatically.

## Expanding searches

Edit `config.yaml → searches`. Each entry is a query × location × platform
list. Actor IDs live under `apify_actors`; swap them freely and pass
actor-specific options via `extra_input` (check the actor's input schema on
Apify — field names vary between actors, and `src/scraper.py`'s normalizers
already tolerate the common key variants).

## Comet browser

Comet is not part of the automated pipeline (it's interactive). Use it for:
applying to jobs from the dashboard's "Open ↗" links, filling forms with the
tailored CV downloaded from the dashboard, and spot-checking JDs the analyzer
flagged with low confidence.

## Monitoring

- `logs/pipeline.log` — per-job PASS/DROP with reasons, run summary line at the end
- Dashboard → **🗑 Dropped (audit)** tab — every filtered job with its drop reason
- Dashboard → **📊 Statistics** — funnel, focus-area mix, priority mix, ATS distribution
- Geocode cache: `data/geocode_cache.json` (Nominatim, rate-limited to 1 req/s)

## Architecture

```
cron ─▶ nightly_pipeline.py
          ├─ scraper.py        Apify: LinkedIn / Indeed / Xing
          ├─ utils.py          dedup · geocode(cache) · distance · priority
          ├─ processor.py      Claude→Grok fallback:
          │                      jd_analyzer → filters → resume_tailor
          │                      → ats_scorer → interview_prob → .docx
          └─ database.py       SQLite (jobs table, full audit trail)
dashboard.py (Streamlit :8501)  filters · live status editor · CV downloads · stats
```

## Notes on 16 GB RAM

Everything here is I/O-bound (APIs + SQLite); RAM headroom stays large. If you
later route prompts to your local Hermes model, add a third branch in
`processor.LLMClient` pointing at your local OpenAI-compatible endpoint —
the rest of the pipeline is model-agnostic.

## ⚠️ Scraping etiquette

Apify actors handle the platform access, but keep `max_items_per_search`
modest and run once nightly. Review each platform's ToS; use scraped data for
your personal job search only.
