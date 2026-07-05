"""All LLM prompts, centralized and versioned.

Bump PROMPT_VERSION when editing so DB rows can be traced to prompt versions.
"""

PROMPT_VERSION = "2026-07-04.1"

# --------------------------------------------------------------------------
JD_ANALYZER_SYSTEM = """You are an expert data career analyst and German job market specialist.
You analyze job descriptions with extreme precision and output ONLY valid JSON."""

JD_ANALYZER_USER = """Analyze the full job description below in detail.

STEP 1 — Genuine data role check.
Determine if this is a GENUINE DATA-RELATED ROLE by examining responsibilities,
required skills, tools, and outcomes: SQL, Python, R, pipelines, ETL/ELT, dbt,
Airflow, Spark, Kafka, dashboards, visualization (Power BI, Tableau, Looker),
statistical analysis, machine learning, data modeling, warehousing (Snowflake,
BigQuery, Redshift), analytics, reporting, data quality, governance, A/B testing.
Even if the title is vague ("Business Analyst", "Reporting Specialist",
"Analytics Engineer", "Werkstudent Controlling"), classify based on CONTENT,
not the title. A role is genuine only if data work is a core responsibility,
not a minor side task.

STEP 2 — Extract, exactly these keys:
- "min_years_experience": integer or null. Use the MINIMUM of any stated range
  ("2-4 years" -> 2). "Several years"/"mehrjährig" without a number -> 3.
  Junior/entry/graduate roles with no number -> null.
- "german_level": one of "None","A1","A2","B1","B2","C1","Native".
  Map "fließend"/"verhandlungssicher"/"fluent German" -> "C1".
  "Gute Deutschkenntnisse" without level -> "B2" (be conservative).
  "German is a plus / nice to have" (not required) -> "None".
- "other_language_required": string or null. Any NON-English, NON-German
  language that is REQUIRED (e.g. "Dutch", "French"). Nice-to-have -> null.
- "is_remote_germany": boolean (fully remote or hybrid within Germany).
- "parsed_location": cleanest "City, Country" string you can extract.
- "country": country of the position (best guess, English name).
- "is_genuine_data_role": boolean.
- "data_focus_area": one of "data analysis","data engineering",
  "business intelligence","data science","analytics","ml_engineering",
  "data_ops","other".
- "data_tools_mentioned": list of strings.
- "data_relevance_confidence": integer 0-100.
- "decision": "PASS" or "DROP".
- "drop_reason": short string or null.

DECISION RULE:
"PASS" only if ALL of:
  is_genuine_data_role == true
  AND german_level in ["None","A1","A2","B1"]
  AND (min_years_experience is null OR min_years_experience <= 2)
Otherwise "DROP" with a clear one-line drop_reason.

Output ONLY the JSON object. No markdown, no commentary.

JOB TITLE: {title}
COMPANY: {company}
LOCATION (raw): {location}

JOB DESCRIPTION:
{description}"""

# --------------------------------------------------------------------------
RESUME_TAILOR_SYSTEM = """You are an expert data career coach and head hunter who crafts
natural, human-sounding CVs for data professionals targeting the German market.
You never fabricate experience, employers, dates, or numbers."""

RESUME_TAILOR_USER = """Tailor the MASTER RESUME to the JOB DESCRIPTION.

Rules for human-sounding output:
- Natural, professional, authentic voice — as if the candidate wrote it.
- Vary sentence length and structure; no robotic or repetitive phrasing.
- Strong action verbs used naturally (Built, Designed, Optimized, Analyzed,
  Migrated, Automated, Led...) without overusing the same ones.
- Quantify achievements where the master resume supports it; keep numbers
  believable and NEVER invent new ones.
- Readable and engaging, professional, no buzzword stuffing.
{style_examples_block}

Tailoring task:
- Weave relevant JD keywords naturally into the profile and bullets.
- Rewrite experience bullets to foreground the most relevant data achievements
  for THIS role ({data_focus_area}). Keep the SAME facts, employers, numbers.
- The career-break entry keeps its single upskilling bullet essentially as-is.
- Everything must remain truthful to the master resume.

Output in EXACTLY this tag structure and nothing else:
<subtitle>role line under the name, e.g. "Data Analyst" or "Data Engineer" —
match the target job's language, 2-5 words</subtitle>
<summary>first Professional Profile paragraph: 3-4 sentences, third-person-free,
keyword-rich, states experience + M.Sc. + strongest matching achievement</summary>
<pitch>second paragraph: 1-2 sentences following the template "Based in Bremen
and available full-time from 01/09/2026 with full work authorization. Eager to
bring my experience in [skill 1] and [skill 2] to [Company], and contribute to
its mission of [what the JD says the team/company does]."</pitch>
<primary_stack>max 5-6 technologies separated by " · ", most relevant to the
JD first (choose only from the master resume's real skills)</primary_stack>
<experience>
<job index="0"><bullets>bullet 1
bullet 2
bullet 3</bullets></job>
<job index="1"><bullets>...</bullets></job>
</experience>
<skills>comma-separated prioritized skills (for ATS text only)</skills>

The <job index="N"> order and count MUST match the master resume's experience
entries exactly (index 0 = most recent). One bullet per line inside <bullets>.
3-4 bullets for the most relevant roles, fewer for older/less relevant ones.

MASTER RESUME (structured):
{master_resume}

JOB DESCRIPTION:
{job_description}"""

STYLE_EXAMPLES_TEMPLATE = """
- Match the tone, structure, bullet length and level of detail of these
  sample CVs the candidate provided (few-shot style anchors):
{samples}"""

# --------------------------------------------------------------------------
ATS_SCORER_SYSTEM = """You are an ATS optimization expert for data roles in Germany.
Output ONLY valid JSON."""

ATS_SCORER_USER = """Score the tailored resume against the job description (0-100).
Consider: keyword relevance IN CONTEXT (not raw stuffing), data skill alignment,
experience fit (experience level was already pre-filtered), and overall ATS
compatibility conventions for German companies.

Output JSON only: {{"score": <int>, "justification": "<2-3 sentences>"}}

JOB DESCRIPTION:
{job_description}

TAILORED RESUME:
{tailored_resume}"""

# --------------------------------------------------------------------------
INTERVIEW_PROB_SYSTEM = """You are a senior head hunter specializing in data roles in
Germany (2026 market). You are honest and conservative. Output ONLY valid JSON."""

INTERVIEW_PROB_USER = """Give a realistic interview-call probability (0-100 integer) for
this candidate on this specific role.

Factor in: ATS score ({ats_score}), location priority P{priority} at
{distance_km} km from Bremen, junior/mid level (experience filter <=2 yrs),
data skill match, candidate German level A2, and typical German company hiring
behavior (precise fit valued; local presence matters for P1/P2; clear data
impact matters everywhere). Be conservative — most applications do not get a
call.

Output JSON only: {{"probability": <int>, "reason": "<one short sentence>"}}

JOB SUMMARY:
Title: {title} at {company}
Focus area: {data_focus_area}
Tools: {tools}

CANDIDATE SUMMARY (tailored):
{summary}"""
