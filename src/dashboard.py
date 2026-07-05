"""Streamlit command center for the data job hunt.

Run: streamlit run src/dashboard.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from src import database as db  # noqa: E402
from src.utils import PRIORITY_LABELS  # noqa: E402

st.set_page_config(page_title="Data Job Command Center", layout="wide", page_icon="🎯")

PRIORITY_COLORS = {1: "🟢", 2: "🔵", 3: "🟡", 4: "⚪"}


@st.cache_data(ttl=60)
def load_jobs() -> pd.DataFrame:
    session = db.get_session()
    try:
        rows = session.query(db.Job).all()
        data = [{
            "ID": j.id,
            "Company": j.company,
            "Title": j.title,
            "Location": j.parsed_location or j.location_raw,
            "Distance (km)": j.distance_km,
            "Priority": j.priority,
            "Focus": j.data_focus_area,
            "Data Relevance": j.data_relevance_confidence,
            "ATS Score": j.ats_score,
            "Interview Prob": j.interview_prob,
            "German": j.german_level,
            "Min Exp": j.min_years_experience,
            "Tools": ", ".join(json.loads(j.data_tools_mentioned or "[]")[:8]),
            "Apply Link": j.url,
            "CV Path": j.tailored_cv_path,
            "Status": j.status or "None",
            "Passed": j.passed_filters,
            "Drop Reason": j.drop_reason,
            "Source": j.source,
            "Scraped": j.created_at,
        } for j in rows]
    finally:
        session.close()
    return pd.DataFrame(data)


def priority_badge(p):
    if pd.isna(p):
        return "—"
    p = int(p)
    return f"{PRIORITY_COLORS.get(p,'')} {PRIORITY_LABELS.get(p, p)}"


def main() -> None:
    st.title("🎯 Data Job Command Center — Bremen")

    df = load_jobs()
    if df.empty:
        st.info("No jobs yet. Run the nightly pipeline or `scripts/seed_sample_data.py`.")
        return

    passed = df[df["Passed"] == True].copy()  # noqa: E712

    # ------------------------------------------------------------ sidebar --
    with st.sidebar:
        st.header("Filters")
        prios = st.multiselect("Priority", [1, 2, 3, 4], default=[1, 2, 3, 4],
                               format_func=lambda p: PRIORITY_LABELS[p])
        statuses = st.multiselect("Status", db.STATUS_OPTIONS, default=db.STATUS_OPTIONS)
        focus_opts = sorted(passed["Focus"].dropna().unique().tolist())
        focus = st.multiselect("Data focus area", focus_opts, default=focus_opts)
        min_ats = st.slider("Min ATS score", 0, 100, 0)
        min_prob = st.slider("Min interview probability", 0, 100, 0)
        query = st.text_input("Search company / title")

    view = passed[
        passed["Priority"].isin(prios)
        & passed["Status"].isin(statuses)
        & passed["Focus"].isin(focus)
        & (passed["ATS Score"].fillna(0) >= min_ats)
        & (passed["Interview Prob"].fillna(0) >= min_prob)
    ]
    if query:
        mask = (view["Company"].str.contains(query, case=False, na=False)
                | view["Title"].str.contains(query, case=False, na=False))
        view = view[mask]

    # -------------------------------------------------------------- KPIs ---
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Opportunities", len(passed))
    c2.metric("Applied", int((passed["Status"] != "None").sum()))
    c3.metric("Interviews", int(passed["Status"].isin(["Interview call", "HR round"]).sum()))
    c4.metric("Avg ATS", f"{passed['ATS Score'].mean():.0f}" if passed["ATS Score"].notna().any() else "—")
    c5.metric("Avg Prob", f"{passed['Interview Prob'].mean():.0f}%" if passed["Interview Prob"].notna().any() else "—")

    tab_new, tab_pipe, tab_stats, tab_dropped = st.tabs(
        ["🆕 New Opportunities", "📋 My Pipeline", "📊 Statistics", "🗑 Dropped (audit)"]
    )

    # ------------------------------------------------------ opportunities --
    with tab_new:
        table = view.copy()
        table["Priority"] = table["Priority"].map(priority_badge)
        table["Prob"] = table["Interview Prob"]

        edited = st.data_editor(
            table[["ID", "Company", "Title", "Location", "Distance (km)", "Priority",
                   "Data Relevance", "ATS Score", "Prob", "Tools", "Apply Link",
                   "Status"]],
            column_config={
                "ID": st.column_config.NumberColumn(disabled=True, width="small"),
                "Apply Link": st.column_config.LinkColumn("Apply", display_text="Open ↗"),
                "Prob": st.column_config.ProgressColumn(
                    "Interview Prob", min_value=0, max_value=100, format="%d%%"),
                "Data Relevance": st.column_config.ProgressColumn(
                    "Data Relevance", min_value=0, max_value=100, format="%d"),
                "Status": st.column_config.SelectboxColumn(
                    "Status", options=db.STATUS_OPTIONS, default="None", required=True),
            },
            disabled=["Company", "Title", "Location", "Distance (km)", "Priority",
                      "Data Relevance", "ATS Score", "Prob", "Tools"],
            hide_index=True,
            use_container_width=True,
            key="jobs_editor",
        )

        if st.button("💾 Save Changes", type="primary"):
            session = db.get_session()
            try:
                changed = 0
                for _, r in edited.iterrows():
                    orig = df.loc[df["ID"] == r["ID"], "Status"].iloc[0]
                    if r["Status"] != orig:
                        db.update_status(session, int(r["ID"]), r["Status"])
                        changed += 1
                st.success(f"Saved {changed} status change(s).")
                load_jobs.clear()
                st.rerun()
            finally:
                session.close()

        st.subheader("⬇️ Tailored CV downloads")
        DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        for _, r in view.iterrows():
            path = r["CV Path"]
            if path and os.path.exists(path):
                with open(path, "rb") as f:
                    st.download_button(f"📄 {r['Company']} — {r['Title'][:55]}",
                                       f.read(), file_name=os.path.basename(path),
                                       mime=DOCX_MIME, key=f"dl_{r['ID']}")

    # ------------------------------------------------------------ pipeline --
    with tab_pipe:
        pipe = passed[passed["Status"] != "None"]
        if pipe.empty:
            st.info("Nothing in the pipeline yet — set a status in New Opportunities.")
        else:
            for status in db.STATUS_OPTIONS[1:]:
                subset = pipe[pipe["Status"] == status]
                if not subset.empty:
                    st.markdown(f"### {status} ({len(subset)})")
                    st.dataframe(
                        subset[["Company", "Title", "Location", "ATS Score",
                                "Interview Prob", "Apply Link"]],
                        hide_index=True, use_container_width=True,
                    )

    # ------------------------------------------------------------- stats ----
    with tab_stats:
        col1, col2 = st.columns(2)
        with col1:
            funnel_counts = [
                ("Scraped", len(df)),
                ("Passed filters", len(passed)),
                ("Applied+", int((passed["Status"] != "None").sum())),
                ("Interview call", int((passed["Status"] == "Interview call").sum())),
                ("HR round", int((passed["Status"] == "HR round").sum())),
            ]
            fig = px.funnel(pd.DataFrame(funnel_counts, columns=["Stage", "Count"]),
                            x="Count", y="Stage", title="Application funnel")
            st.plotly_chart(fig, use_container_width=True)
        with col2:
            by_focus = passed.groupby("Focus").size().reset_index(name="Jobs")
            st.plotly_chart(px.pie(by_focus, names="Focus", values="Jobs",
                                   title="Opportunities by data focus area"),
                            use_container_width=True)
        col3, col4 = st.columns(2)
        with col3:
            by_prio = passed.groupby("Priority").size().reset_index(name="Jobs")
            by_prio["Priority"] = by_prio["Priority"].map(PRIORITY_LABELS)
            st.plotly_chart(px.bar(by_prio, x="Priority", y="Jobs",
                                   title="Jobs by location priority"),
                            use_container_width=True)
        with col4:
            if passed["ATS Score"].notna().any():
                st.plotly_chart(px.histogram(passed, x="ATS Score", nbins=20,
                                             title="ATS score distribution"),
                                use_container_width=True)

    # ------------------------------------------------------------ dropped ---
    with tab_dropped:
        dropped = df[df["Passed"] != True]  # noqa: E712
        st.caption("Audit trail: everything filtered out and why.")
        st.dataframe(
            dropped[["Company", "Title", "Location", "German", "Min Exp",
                     "Focus", "Drop Reason", "Source"]],
            hide_index=True, use_container_width=True,
        )


if __name__ == "__main__":
    main()
