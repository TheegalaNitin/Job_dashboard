"""JD analysis, filtering, resume tailoring, ATS scoring, docx generation.

LLM strategy: Claude (Anthropic) primary, Grok (xAI, OpenAI-compatible)
automatic fallback. All calls retried with tenacity; all outputs parsed
defensively so one bad LLM response never kills the nightly run.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from typing import Optional

import yaml
from tenacity import retry, stop_after_attempt, wait_exponential

from src import prompts
from src.utils import regex_german_block, setup_logging

log = setup_logging("processor")

CV_OUTPUT_DIR = os.getenv("CV_OUTPUT_DIR", "tailored_cvs")

ALLOWED_GERMAN = {"None", "A1", "A2", "B1"}
MAX_MIN_YEARS = 2


# ============================================================== LLM client ==
class LLMClient:
    """NVIDIA NIM / Grok / Claude, tried in the order configured per-task under
    llm.routing in config.yaml (falls back to llm.routing.default). Lazy-
    initialized so seed/dashboard code can import this module without API
    keys present."""

    def __init__(self, config: dict):
        llm_cfg = config.get("llm", {})
        self.claude_model = llm_cfg.get("claude_model", "claude-sonnet-4-6")
        self.grok_model = llm_cfg.get("grok_model", "grok-3")
        self.nvidia_model = llm_cfg.get("nvidia_model", "nvidia/llama-3.3-nemotron-super-49b-v1.5")
        self.routing = llm_cfg.get("routing", {})
        self._claude = None
        self._grok = None
        self._nvidia = None

    def _get_claude(self):
        if self._claude is None:
            import anthropic
            self._claude = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        return self._claude

    def _get_grok(self):
        if self._grok is None:
            from openai import OpenAI
            self._grok = OpenAI(
                api_key=os.environ["XAI_API_KEY"], base_url="https://api.x.ai/v1"
            )
        return self._grok

    def _get_nvidia(self):
        if self._nvidia is None:
            from openai import OpenAI
            self._nvidia = OpenAI(
                api_key=os.environ["NVIDIA_API_KEY"],
                base_url="https://integrate.api.nvidia.com/v1",
            )
        return self._nvidia

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))
    def _claude_call(self, system: str, user: str, max_tokens: int) -> str:
        resp = self._get_claude().messages.create(
            model=self.claude_model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(b.text for b in resp.content if b.type == "text")

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))
    def _grok_call(self, system: str, user: str, max_tokens: int) -> str:
        resp = self._get_grok().chat.completions.create(
            model=self.grok_model,
            max_tokens=max_tokens,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
        return resp.choices[0].message.content or ""

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))
    def _nvidia_call(self, system: str, user: str, max_tokens: int) -> str:
        resp = self._get_nvidia().chat.completions.create(
            model=self.nvidia_model,
            max_tokens=max_tokens,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
        return resp.choices[0].message.content or ""

    _PROVIDER_CALLS = {"nvidia": "_nvidia_call", "grok": "_grok_call", "claude": "_claude_call"}

    def complete(self, system: str, user: str, max_tokens: int = 2000, task: str = "default") -> str:
        chain = self.routing.get(task) or self.routing.get("default") or ["claude", "grok"]
        last_exc: Optional[Exception] = None
        for i, provider in enumerate(chain):
            call = getattr(self, self._PROVIDER_CALLS[provider])
            try:
                return call(system, user, max_tokens)
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                nxt = chain[i + 1] if i + 1 < len(chain) else None
                if nxt:
                    log.warning("%s failed (%s); falling back to %s", provider, exc, nxt)
        raise last_exc


def _extract_json(text: str) -> dict:
    """Parse JSON from an LLM response, tolerating markdown fences / preamble."""
    text = text.strip()
    text = re.sub(r"^```(json)?|```$", "", text, flags=re.MULTILINE).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


# ============================================================== filtering ===
def analyze_jd(llm: LLMClient, job: dict) -> dict:
    """Deep JD analysis. Returns the analyzer JSON dict (defensively filled)."""
    user = prompts.JD_ANALYZER_USER.format(
        title=job.get("title", ""),
        company=job.get("company", ""),
        location=job.get("location_raw", ""),
        description=(job.get("description") or "")[:15000],
    )
    raw = llm.complete(prompts.JD_ANALYZER_SYSTEM, user, max_tokens=1500, task="analyze")
    data = _extract_json(raw)

    defaults = {
        "min_years_experience": None,
        "german_level": "None",
        "other_language_required": None,
        "is_remote_germany": False,
        "parsed_location": job.get("location_raw", ""),
        "country": None,
        "is_genuine_data_role": False,
        "data_focus_area": "other",
        "data_tools_mentioned": [],
        "data_relevance_confidence": 0,
        "decision": "DROP",
        "drop_reason": None,
    }
    for k, v in defaults.items():
        data.setdefault(k, v)
    return data


def apply_filters(job: dict, analysis: dict) -> tuple[bool, Optional[str]]:
    """Deterministic re-check of the LLM decision. Belt and braces:
    the strict constraints must hold even if the LLM misjudges."""
    text = f"{job.get('title','')} {job.get('description','')}"
    if regex_german_block(text):
        return False, "German B2+/native required (regex safety net)"
    if analysis["german_level"] not in ALLOWED_GERMAN:
        return False, f"German level too high: {analysis['german_level']}"
    mye = analysis["min_years_experience"]
    if mye is not None and int(mye) > MAX_MIN_YEARS:
        return False, f"Requires >{MAX_MIN_YEARS} years experience ({mye})"
    if not analysis["is_genuine_data_role"]:
        return False, "Not a genuine data role"
    if analysis.get("decision") == "DROP" and analysis.get("drop_reason"):
        return False, analysis["drop_reason"]
    return True, None


def should_process_job(llm: LLMClient, job: dict) -> tuple[bool, dict, Optional[str]]:
    """Returns (passed, analysis_dict, drop_reason)."""
    try:
        analysis = analyze_jd(llm, job)
    except Exception as exc:  # noqa: BLE001
        log.error("JD analysis failed for %r: %s", job.get("title"), exc)
        return False, {}, f"JD analysis error: {exc}"
    passed, reason = apply_filters(job, analysis)
    return passed, analysis, reason


# ============================================================ tailoring =====
def load_master_resume(path: str = "master_resume.yaml") -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _style_block(config: dict) -> str:
    """Optional few-shot style anchors: drop sample CV texts (plain .txt) into
    the directory configured as style_samples_dir and they get injected."""
    samples_dir = config.get("style_samples_dir", "style_samples")
    if not os.path.isdir(samples_dir):
        return ""
    chunks = []
    for fn in sorted(os.listdir(samples_dir))[:3]:
        if fn.endswith(".txt"):
            with open(os.path.join(samples_dir, fn), "r", encoding="utf-8") as f:
                chunks.append(f"--- SAMPLE ({fn}) ---\n{f.read()[:6000]}")
    if not chunks:
        return ""
    return prompts.STYLE_EXAMPLES_TEMPLATE.format(samples="\n\n".join(chunks))


def tailor_resume(llm: LLMClient, master: dict, job: dict, analysis: dict,
                  config: dict) -> dict:
    """Returns {"summary": str, "job_bullets": [[...], ...], "skills": str}."""
    user = prompts.RESUME_TAILOR_USER.format(
        style_examples_block=_style_block(config),
        data_focus_area=analysis.get("data_focus_area", "data"),
        master_resume=yaml.dump(master, allow_unicode=True, sort_keys=False)[:12000],
        job_description=(job.get("description") or "")[:12000],
    )
    raw = llm.complete(prompts.RESUME_TAILOR_SYSTEM, user, max_tokens=3000, task="tailor")

    summary = _tag(raw, "summary") or master.get("profile", "")
    pitch = _tag(raw, "pitch") or master.get("pitch", "")
    subtitle = _tag(raw, "subtitle") or master["personal"].get("subtitle", "")
    primary_stack = _tag(raw, "primary_stack") or master.get("primary_stack", "")
    skills = _tag(raw, "skills") or primary_stack
    job_bullets = []
    for m in re.finditer(r"<job[^>]*>.*?<bullets>(.*?)</bullets>.*?</job>", raw, re.DOTALL):
        bullets = [b.strip("•- \t") for b in m.group(1).strip().splitlines() if b.strip()]
        job_bullets.append(bullets)
    # Fallback: keep master bullets for any missing job entries
    master_jobs = master.get("experience", [])
    while len(job_bullets) < len(master_jobs):
        job_bullets.append(master_jobs[len(job_bullets)].get("bullets", []))
    return {"summary": summary, "pitch": pitch, "subtitle": subtitle,
            "primary_stack": primary_stack, "job_bullets": job_bullets,
            "skills": skills}


def _tag(text: str, tag: str) -> Optional[str]:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", text, re.DOTALL)
    return m.group(1).strip() if m else None


# ============================================================ scoring =======
def ats_score(llm: LLMClient, job: dict, resume_text: str) -> tuple[int, str]:
    user = prompts.ATS_SCORER_USER.format(
        job_description=(job.get("description") or "")[:10000],
        tailored_resume=resume_text[:10000],
    )
    try:
        data = _extract_json(llm.complete(prompts.ATS_SCORER_SYSTEM, user, 500, task="score"))
        return int(data.get("score", 0)), str(data.get("justification", ""))
    except Exception as exc:  # noqa: BLE001
        log.error("ATS scoring failed: %s", exc)
        return 0, f"scoring error: {exc}"


def interview_probability(llm: LLMClient, job: dict, analysis: dict,
                          ats: int, priority: int, distance_km,
                          summary: str) -> tuple[int, str]:
    user = prompts.INTERVIEW_PROB_USER.format(
        ats_score=ats,
        priority=priority or "?",
        distance_km=distance_km if distance_km is not None else "n/a",
        title=job.get("title", ""),
        company=job.get("company", ""),
        data_focus_area=analysis.get("data_focus_area", ""),
        tools=", ".join(analysis.get("data_tools_mentioned", [])[:15]),
        summary=summary[:2000],
    )
    try:
        data = _extract_json(llm.complete(prompts.INTERVIEW_PROB_SYSTEM, user, 300))
        return int(data.get("probability", 0)), str(data.get("reason", ""))
    except Exception as exc:  # noqa: BLE001
        log.error("Interview prob failed: %s", exc)
        return 0, f"estimation error: {exc}"


# ============================================================ docx ==========
# Strict replica of Nitin's CV format (Simple Germany Academy template):
# Calibri; name 20pt #1A1A1A; role subtitle #2E74B5; section headings 13pt
# bold with #999999 bottom rule; blue job titles; gray italic company lines;
# hyperlink-blue links; 2-col date layout (3.75/12.5 cm); Ort-Datum/
# Unterschrift signature table; photo top-right ~3.44 cm.

INK = (0x1A, 0x1A, 0x1A)          # near-black body/headings
BLUE = (0x2E, 0x74, 0xB5)         # role subtitle + job titles
LINK = (0x05, 0x63, 0xC1)         # hyperlink blue
GRAY = (0x55, 0x55, 0x55)         # company descriptions + signature labels


def _rgb(t):
    from docx.shared import RGBColor
    return RGBColor(*t)


def _run(p, text, size=10.5, bold=False, italic=False, color=INK, underline=False):
    from docx.shared import Pt
    r = p.add_run(text)
    r.bold = bold
    r.italic = italic
    r.underline = underline
    r.font.size = Pt(size)
    r.font.color.rgb = _rgb(color)
    return r


def _bottom_rule(paragraph):
    """#999999 single bottom border under a heading, as in the template."""
    from docx.oxml.ns import qn
    pPr = paragraph._p.get_or_add_pPr()
    pBdr = pPr.makeelement(qn("w:pBdr"), {})
    bottom = pPr.makeelement(qn("w:bottom"), {
        qn("w:val"): "single", qn("w:color"): "999999",
        qn("w:sz"): "6", qn("w:space"): "2",
    })
    pBdr.append(bottom)
    pPr.append(pBdr)


def _heading(doc, text):
    from docx.shared import Pt
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)
    _run(p, text, size=13, bold=True)
    _bottom_rule(p)
    return p


def _no_borders(table):
    from docx.oxml.ns import qn
    tblPr = table._tbl.tblPr
    borders = tblPr.makeelement(qn("w:tblBorders"), {})
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = tblPr.makeelement(qn(f"w:{edge}"), {qn("w:val"): "none"})
        borders.append(el)
    tblPr.append(borders)


def _bullets(cell, items):
    from docx.shared import Pt
    for b in items:
        p = cell.add_paragraph(style="List Bullet")
        p.paragraph_format.space_after = Pt(3)
        _run(p, b)


def _entry_rows(doc, rows):
    """Generic two-column (dates | content) block. Each row is a callable
    that receives the content cell and fills it."""
    from docx.shared import Cm, Pt
    for dates, filler in rows:
        tbl = doc.add_table(rows=1, cols=2)
        _no_borders(tbl)
        tbl.autofit = False
        tbl.columns[0].width = Cm(3.75)
        tbl.columns[1].width = Cm(12.55)
        dcell, ccell = tbl.rows[0].cells
        dcell.width = Cm(3.75)
        ccell.width = Cm(12.55)
        _run(dcell.paragraphs[0], dates)
        filler(ccell)
        spacer = doc.add_paragraph()
        spacer.paragraph_format.space_after = Pt(2)


def _job_filler(exp, bullets):
    def fill(cell):
        p = cell.paragraphs[0]
        _run(p, exp["title"], size=11, bold=True, color=BLUE)
        if exp.get("company"):
            p2 = cell.add_paragraph()
            _run(p2, exp["company"], bold=True)
            if exp.get("company_url"):
                _run(p2, " – ")
                _run(p2, exp["company_url"], color=LINK, underline=True)
            if exp.get("location"):
                _run(p2, f"  |  {exp['location']}")
        if exp.get("company_desc"):
            p3 = cell.add_paragraph()
            _run(p3, exp["company_desc"], italic=True, color=GRAY)
        if exp.get("tech_stack"):
            p4 = cell.add_paragraph()
            _run(p4, "Tech stack: ", bold=True)
            _run(p4, exp["tech_stack"])
        _bullets(cell, bullets)
    return fill


def build_cv_docx(master: dict, tailored: dict, job: dict, config: dict) -> str:
    """Build the tailored CV in Nitin's exact locked-in format."""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt

    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = _rgb(INK)
    for s in doc.sections:
        s.top_margin = Cm(1.76); s.bottom_margin = Cm(1.76)
        s.left_margin = Cm(1.94); s.right_margin = Cm(1.94)

    P = master["personal"]

    # ---- Header: name+subtitle+contact (left) | photo (right) ----
    header = doc.add_table(rows=1, cols=2)
    _no_borders(header)
    header.autofit = False
    header.columns[0].width = Cm(12.2)
    header.columns[1].width = Cm(4.1)
    left, right = header.rows[0].cells
    left.width = Cm(12.2); right.width = Cm(4.1)

    _run(left.paragraphs[0], P["name"], size=20, bold=True)
    sub = left.add_paragraph()
    sub.paragraph_format.space_after = Pt(8)
    _run(sub, tailored.get("subtitle") or P["subtitle"], size=11, color=BLUE)

    contact = left.add_table(rows=1, cols=2)
    _no_borders(contact)
    c1, c2 = contact.rows[0].cells
    def kv(cell, label, value, link=False):
        p = cell.add_paragraph() if cell.paragraphs[0].runs else cell.paragraphs[0]
        _run(p, f"{label}: ", bold=True)
        _run(p, value, color=LINK if link else INK, underline=link)
    kv(c1, "Address", P["address"])
    kv(c1, "Email", P["email"], link=True)
    kv(c1, "Nationality", P["nationality"])
    kv(c2, "Phone", P["phone"])
    kv(c2, "LinkedIn", P["linkedin"], link=True)
    kv(c2, "GitHub", P["github"], link=True)

    photo = config.get("photo_path")
    if photo and os.path.exists(photo):
        pr = right.paragraphs[0]
        pr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        try:
            pr.add_run().add_picture(photo, width=Cm(3.44))
        except Exception as exc:  # noqa: BLE001
            log.warning("Photo embed failed: %s", exc)

    # ---- Professional Profile ----
    _heading(doc, "Professional Profile")
    prof = doc.add_paragraph()
    _run(prof, tailored["summary"])
    if tailored.get("pitch"):
        pitch = doc.add_paragraph()
        _run(pitch, tailored["pitch"])
    stack = doc.add_paragraph()
    _run(stack, "Primary stack: ", bold=True)
    _run(stack, tailored.get("primary_stack") or master.get("primary_stack", ""))

    # ---- Work History ----
    _heading(doc, "Work History")
    rows = []
    for i, exp in enumerate(master.get("experience", [])):
        bl = (tailored["job_bullets"][i]
              if i < len(tailored.get("job_bullets", [])) and tailored["job_bullets"][i]
              else exp.get("bullets", []))
        rows.append((exp["dates"], _job_filler(exp, bl)))
    _entry_rows(doc, rows)

    # ---- Master Thesis ----
    if master.get("thesis"):
        t = master["thesis"]
        _heading(doc, "Master Thesis")
        _entry_rows(doc, [(t["dates"], _job_filler({
            "title": t["title"], "company": t.get("org"),
            "location": t.get("org_detail"), "tech_stack": t.get("tech_stack"),
        }, t.get("bullets", [])))])

    # ---- Projects ----
    if master.get("projects"):
        _heading(doc, "Projects")
        rows = [(pj["dates"], _job_filler({
            "title": pj["name"], "company": pj.get("org"),
            "location": pj.get("org_detail"), "tech_stack": pj.get("tech_stack"),
        }, pj.get("bullets", []))) for pj in master["projects"]]
        _entry_rows(doc, rows)

    # ---- Education ----
    if master.get("education"):
        _heading(doc, "Education")
        rows = [(e["dates"], _job_filler({
            "title": e["degree"], "company": e.get("institution"),
            "location": e.get("location"),
        }, e.get("bullets", []))) for e in master["education"]]
        _entry_rows(doc, rows)

    # ---- Certifications ----
    if master.get("certifications"):
        _heading(doc, "Certifications")
        rows = [(c["dates"], _job_filler({"title": c["title"]},
                 c.get("bullets", []))) for c in master["certifications"]]
        _entry_rows(doc, rows)

    # ---- Technical Skills ----
    if master.get("technical_skills"):
        _heading(doc, "Technical Skills")
        for cat, items in master["technical_skills"].items():
            p = doc.add_paragraph(style="List Bullet")
            p.paragraph_format.space_after = Pt(3)
            _run(p, f"{cat}: ", bold=True)
            _run(p, items)

    # ---- Languages ----
    if master.get("languages"):
        _heading(doc, "Languages")
        p = doc.add_paragraph(style="List Bullet")
        _run(p, master["languages"])

    # ---- Interests ----
    if master.get("interests"):
        _heading(doc, "Interests")
        for it in master["interests"]:
            p = doc.add_paragraph(style="List Bullet")
            p.paragraph_format.space_after = Pt(3)
            _run(p, it)

    # ---- Signature (Ort, Datum / Unterschrift) ----
    from docx.shared import Cm as _Cm
    doc.add_paragraph()
    sig = doc.add_table(rows=2, cols=2)
    _no_borders(sig)
    sig.autofit = False
    for col, w in zip(sig.columns, (_Cm(7.0), _Cm(9.3))):
        col.width = w
    _run(sig.rows[0].cells[0].paragraphs[0], "Bremen, ____________________")
    _run(sig.rows[0].cells[1].paragraphs[0], "______________________________")
    _run(sig.rows[1].cells[0].paragraphs[0], "Ort, Datum", color=GRAY)
    _run(sig.rows[1].cells[1].paragraphs[0],
         f"Unterschrift ({P['name']})", color=GRAY)

    os.makedirs(CV_OUTPUT_DIR, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_",
                  f"{job.get('company','x')}_{job.get('title','x')}")[:70]
    path = os.path.join(CV_OUTPUT_DIR,
                        f"{datetime.now(timezone.utc):%Y%m%d}_{safe}.docx")
    doc.save(path)
    return path


def tailored_resume_as_text(master: dict, tailored: dict) -> str:
    """Plain-text rendering used for ATS scoring."""
    parts = [tailored["summary"]]
    if tailored.get("pitch"):
        parts.append(tailored["pitch"])
    parts.append("Primary stack: " + (tailored.get("primary_stack")
                                      or master.get("primary_stack", "")))
    parts.append("")
    for i, exp in enumerate(master.get("experience", [])):
        parts.append(f"{exp['title']} — {exp.get('company','')} ({exp['dates']})")
        bl = (tailored["job_bullets"][i]
              if i < len(tailored.get("job_bullets", [])) and tailored["job_bullets"][i]
              else exp.get("bullets", []))
        parts += [f"- {b}" for b in bl]
        parts.append("")
    if master.get("thesis"):
        parts.append(f"Master Thesis: {master['thesis']['title']}")
        parts += [f"- {b}" for b in master["thesis"].get("bullets", [])]
    for cat, items in (master.get("technical_skills") or {}).items():
        parts.append(f"{cat}: {items}")
    return "\n".join(parts)


def tailor_and_score_job(llm: LLMClient, master: dict, job: dict,
                         analysis: dict, priority: int, distance_km,
                         config: dict) -> dict:
    """Full tailoring + scoring flow. Returns dict of fields for DB row."""
    tailored = tailor_resume(llm, master, job, analysis, config)
    resume_text = tailored_resume_as_text(master, tailored)
    score, justification = ats_score(llm, job, resume_text)
    prob, reason = interview_probability(
        llm, job, analysis, score, priority, distance_km, tailored["summary"]
    )
    cv_path = build_cv_docx(master, tailored, job, config)
    return {
        "ats_score": score,
        "ats_justification": justification,
        "interview_prob": prob,
        "interview_reason": reason,
        "tailored_cv_path": cv_path,
    }
