# 🪟 Windows 11 Setup Guide

Your configuration: **native Python venv** (no Docker/WSL2 needed), PC on 24/7,
nightly run at **02:30**, data on the **2 TB HDD**, **both CV formats** with
photo, **Telegram** alerts, dashboard on the **home network**, weekly
**robocopy backup** to the SSD.

## 1. Install Python 3.12

Download from python.org → tick **"Add python.exe to PATH"** during install.
Verify in a new Command Prompt: `py -3.12 --version`

## 2. Project setup

Unzip this project anywhere on the **SSD** (e.g. `C:\job_automation` — code and
venv on SSD keeps runs fast; only data goes to the HDD). Then double-click
**`setup.bat`**. It creates the venv, installs dependencies, creates
`D:\JobData\` folders, and copies the config templates.

> **HDD drive letter:** the scripts and `.env.example` assume the 2 TB HDD is
> `D:`. Check in File Explorer — if it's `E:` or other, replace the letter in
> `.env`, `setup.bat`, and `backup.bat`.

## 3. Fill in your content

| File | What goes in it |
|---|---|
| `.env` | API keys (Apify, Anthropic, xAI), Telegram token/chat-id, HDD paths |
| `master_resume.yaml` | Your full truthful CV content (pre-structured for you) |
| `style_samples\*.txt` | Text of your two existing CVs (master + Strategic Data Analyst) — export from your Node.js docx pipeline as plain text |
| `assets\photo.png` | Your circular-crop photo (the blue-circle composite PNG) |

## 4. Apify account (you don't have one yet)

1. Sign up at apify.com — the free plan includes **$5/month platform credit**
2. Console → Settings → **Integrations** → copy your API token into `.env`
3. Verify each actor before the first run — open its Store page, check the
   **Input** tab, and align field names via `extra_input` in `config.yaml`:
   - LinkedIn: `bebity/linkedin-jobs-scraper`
   - Indeed: `curious_coder/indeed-scraper`
   - Xing: `easyapi/xing-jobs-scraper`

**⚠️ Budget reality check (€20/month total):** $5 free Apify credit supports
roughly 4–8 searches/night depending on the actors' pricing — start with the
Bremen + Hamburg searches only and expand once you see actual credit burn in
the Apify console. You chose "LLM analyzes everything": the **first night** is
the expensive one (every scraped job gets analyzed, potentially 100–300 jobs
≈ €1–3). After that, dedup means only genuinely new postings get LLM calls
(~20–50/night ≈ €0.20–0.60), which fits €20/month. If the first-night spike
worries you, temporarily set `max_items_per_search: 15` in `config.yaml` for
run one, then raise it.

## 5. Telegram bot (one-time, 3 minutes)

1. In Telegram, message **@BotFather** → `/newbot` → pick a name → copy the token into `.env`
2. Open a chat with your new bot and send it any message
3. Visit `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` in a browser and
   copy the `"chat":{"id": ...}` number into `TELEGRAM_CHAT_ID`

After each nightly run you'll get a summary with every new P1/P2 job (company,
distance, ATS score, probability, link).

## 6. Test offline (no API keys needed)

```bat
venv\Scripts\python scripts\seed_sample_data.py
run_dashboard.bat
```

Open http://localhost:8501 — you should see 5 opportunities and 4 audited drops.

## 7. Dashboard from your phone/laptop

1. Right-click **`firewall_rule.bat`** → Run as administrator (opens port 8501
   for *private* networks only)
2. Find the PC's IP: `ipconfig` → IPv4 Address (e.g. `192.168.1.50`)
3. On your phone: `http://192.168.1.50:8501`
4. Optional: give the PC a static IP in your router so the address never changes

The dashboard has no login — it's fine on your home Wi-Fi, but don't port-forward
it to the internet.

## 8. Schedule the nightly run at 02:30

Right-click **`register_task.bat`** → Run as administrator. That's it.

Manage it later in **Task Scheduler** (search the Start menu) under
"JobAutomation Nightly". Since the PC is on 24/7 no wake-timer settings are
needed. First real run: just double-click `run_pipeline.bat` and watch
`D:\JobData\logs\pipeline.log`.

## 9. Weekly backup to the SSD

Your data lives on the HDD; `backup.bat` mirrors `D:\JobData` →
`C:\JobDataBackup` with robocopy. Schedule it (as admin):

```bat
schtasks /Create /F /TN "JobAutomation Backup" /TR "\"C:\job_automation\backup.bat\"" /SC WEEKLY /D SUN /ST 03:30
```

## 10. CV format

Every passing job produces one .docx in `D:\JobData\tailored_cvs`, built as a
strict replica of your locked-in CV format (Simple Germany Academy template):
Calibri, blue role subtitle and job titles (#2E74B5), section headings with
gray bottom rule, photo top-right, two-column date layout, Tech-stack lines,
and the "Ort, Datum / Unterschrift" signature block. `master_resume.yaml`
ships pre-filled with your real Master CV content, `assets/photo.png` is your
actual photo, and `style_samples/` contains both your CVs as few-shot tone
anchors. The tailor only rewrites: subtitle, the two profile paragraphs
(including the "Eager to bring…" pitch), the Primary stack line, and the
per-role bullets — everything else renders verbatim.

## Notes for this machine

- **GTX 1060 3 GB:** not enough VRAM for a useful local LLM — Hermes stays out
  of scope; the pipeline uses Claude with Grok fallback.
- **16 GB RAM:** the pipeline is I/O-bound; native venv leaves ~14 GB free.
- **Antivirus:** if Defender flags the venv's `python.exe` making outbound
  calls at 02:30, add an allow rule for the project folder.
- The old Docker files (`Dockerfile`, `docker-compose.yml`) are still included
  if you ever move back to a Linux box — ignore them on Windows.
