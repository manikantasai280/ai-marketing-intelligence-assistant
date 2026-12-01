"""Streamlit dashboard. It only DISPLAYS what the FastAPI backend returns: no SEO logic here.
Run:  streamlit run frontend/app.py   (backend must be running)"""
from __future__ import annotations

import json
import os

import httpx
import pandas as pd
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8000")
PASS_ICON = {True: "✅ Good", False: "❌ Needs work", None: "⚠️ Unverified"}
STATUS_ICON = {"within_range": "✅ OK", "too_short": "⚠️ Too short", "too_long": "⚠️ Too long", "missing": "❌ Missing"}

st.set_page_config(page_title="AI Marketing Intelligence Assistant", page_icon="📈", layout="wide")
st.markdown("""<style>
.block-container {padding-top: 2rem; max-width: 1250px;}
h1 {letter-spacing: -0.5px;}
.score-box {border-radius: 14px; padding: 1.2rem 1.4rem; background: linear-gradient(135deg,#1e3a8a,#4f46e5); color: white;}
.score-box .big {font-size: 3.4rem; font-weight: 700; line-height: 1;}
.score-box .grade {font-size: 1.1rem; opacity: .9;}
div[data-testid="stMetric"] {background: rgba(128,128,128,.08); padding: .8rem 1rem; border-radius: 10px;}
</style>""", unsafe_allow_html=True)


def call_api(api_url: str, url: str) -> tuple[dict | None, str | None]:
    """POST /api/audits. Returns (audit, None) or (None, human-readable error)."""
    try:
        response = httpx.post(f"{api_url}/api/audits", json={"url": url}, timeout=300)
    except httpx.ConnectError:
        return None, f"Cannot reach the backend at {api_url}. Start it with: cd backend && uvicorn app.main:app --port 8000"
    except httpx.TimeoutException:
        return None, "The audit took too long and timed out."
    except httpx.HTTPError as exc:
        return None, f"Network error talking to the backend: {type(exc).__name__}"
    if response.status_code == 200:
        return response.json(), None
    try:
        err = response.json()["error"]
        return None, f"{err['message']}  (code: {err['code']})"
    except (ValueError, KeyError, TypeError):
        return None, f"Unexpected backend response (HTTP {response.status_code})."


def metric_of(audit: dict, key: str) -> dict:
    return next(m for m in audit["metrics"] if m["key"] == key)


def short(url: str, base: str) -> str:
    return url.replace(base.rstrip("/"), "", 1) or "/"


def render_score(audit: dict) -> None:
    score = audit["score"]
    left, right = st.columns([1, 3])
    value = "n/a" if score["score"] is None else f"{score['score']:.1f}"
    left.markdown(f"<div class='score-box'><div>Overall SEO score</div><div class='big'>{value}</div>"
                  f"<div class='grade'>Grade {score['grade']} · out of 100</div></div>", unsafe_allow_html=True)
    with right:
        if not score["complete"]:
            st.warning("Incomplete score: " + " ".join(score["notes"]))
        crawl = audit["crawl"]
        st.caption(f"{crawl['pages_analyzed']} pages analyzed · {crawl['duration_seconds']}s · audit id {audit['audit_id']}")
        st.dataframe(pd.DataFrame([{"Metric": c["name"], "Weight": f"{c['weight']:.0%}",
                                    "Score": c["score"], "Points": c["points"]} for c in score["contributions"]]),
                     hide_index=True, width="stretch")


def render_cards(audit: dict) -> None:
    for col, metric in zip(st.columns(5), audit["metrics"]):
        with col:
            st.metric(metric["name"], "n/a" if metric["score"] is None else f"{metric['score']:.0f} / 100")
            st.write(PASS_ICON[metric["passed"]])
            st.caption(metric["summary"])


def render_issues(metric: dict) -> None:
    for issue in metric["issues"]:
        with st.expander(f"{issue['description']} — {issue['count']}"):
            for url in issue["urls"]:
                st.write(f"- {url}")


def tab_page_seo(audit: dict) -> None:
    metric = metric_of(audit, "title_meta")
    rows = metric["details"].get("pages", [])
    if not rows:
        st.info(metric["summary"])
        return
    st.write(metric["summary"])
    df = pd.DataFrame(rows)
    out = pd.DataFrame({
        "Page": df["url"].map(lambda u: short(u, audit["starting_url"])),
        "Title": df["title"].fillna("—"), "Title chars": df["title_length"], "Title status": df["title_status"].map(STATUS_ICON),
        "Description chars": df["meta_description_length"], "Description status": df["meta_description_status"].map(STATUS_ICON),
        "Page score": df["page_score"],
    })
    st.dataframe(out, hide_index=True, width="stretch")


def tab_links(audit: dict) -> None:
    metric = metric_of(audit, "broken_links")
    st.write(metric["summary"])
    if audit["broken_links"]:
        st.subheader("Broken (HTTP 4xx/5xx)")
        st.dataframe(pd.DataFrame(audit["broken_links"])[["source_page", "destination_url", "http_status", "error"]],
                     hide_index=True, width="stretch")
    elif metric["status"] == "evaluated":
        st.success("No broken internal links found.")
    if audit["unverified_links"]:
        st.subheader("Unverified (could not be checked — not counted as broken or healthy)")
        st.dataframe(pd.DataFrame(audit["unverified_links"])[["source_page", "destination_url", "error"]],
                     hide_index=True, width="stretch")


def tab_headings(audit: dict) -> None:
    metric = metric_of(audit, "headings")
    rows = metric["details"].get("pages", [])
    st.write(metric["summary"])
    if rows:
        df = pd.DataFrame(rows)
        df["url"] = df["url"].map(lambda u: short(u, audit["starting_url"]))
        df["problems"] = df["problems"].map(lambda p: ", ".join(p) or "none")
        st.dataframe(df[["url", "h1_count", "h2_count", "empty_headings", "problems", "page_score"]], hide_index=True, width="stretch")


def tab_structured(audit: dict) -> None:
    metric = metric_of(audit, "structured_data")
    details = metric["details"]
    st.write(metric["summary"])
    if not details:
        return
    st.caption(details["note"])
    st.write("**Score parts:** " + ", ".join(f"{k}: {v}" for k, v in details["score_parts"].items()))
    st.write("**Missing key types:** " + (", ".join(details["key_types_missing"]) or "none"))
    df = pd.DataFrame(details["pages"])
    df["url"] = df["url"].map(lambda u: short(u, audit["starting_url"]))
    df["types"] = df["types"].map(lambda t: ", ".join(t) or "—")
    df["errors"] = df["errors"].map(lambda e: " | ".join(e) or "")
    st.dataframe(df[["url", "blocks_total", "blocks_valid", "blocks_malformed", "types", "errors"]], hide_index=True, width="stretch")


def tab_ai_readiness(audit: dict) -> None:
    metric = metric_of(audit, "ai_readiness")
    details = metric["details"]
    st.write(metric["summary"])
    if not details:
        return
    st.warning(details["note"])
    avg = pd.DataFrame({"avg points": details["subcheck_averages"], "max points": details["max_points"]})
    st.bar_chart(avg["avg points"] / avg["max points"] * 100)
    st.caption("Each bar = average % of the available points for that sub-check across all pages.")
    access = details["ai_crawler_access_informational"]
    if access:
        st.write("**robots.txt access for AI crawlers (informational, not scored):** " +
                 ", ".join(f"{a}: {'allowed' if ok else 'BLOCKED'}" for a, ok in access.items()))
    df = pd.DataFrame(details["pages"])
    df["url"] = df["url"].map(lambda u: short(u, audit["starting_url"]))
    st.dataframe(pd.concat([df[["url", "word_count", "page_score"]], pd.DataFrame(list(df["checks"]))], axis=1), hide_index=True, width="stretch")


def tab_recommendations(audit: dict) -> None:
    status = audit["ai_status"]
    if status["status"] != "available":
        st.info(f"**AI recommendations unavailable ({status['status']}).** {status['message']}")
        return
    st.caption("Written by an LLM from the audit evidence only. It cannot change metrics or the score.")
    for rec in audit["ai_recommendations"]:
        icon = {"High": "🔴", "Medium": "🟠", "Low": "🟢"}[rec["priority"]]
        with st.expander(f"{icon} {rec['priority']} — {rec['problem']}", expanded=rec["priority"] == "High"):
            st.write(f"**Evidence:** {rec['evidence']}")
            st.write(f"**Action:** {rec['recommended_action']}")
            st.write(f"**Business benefit:** {rec['expected_business_benefit']}")
            st.write(f"**Effort:** {rec['estimated_effort']}")
            if rec["affected_urls"]:
                st.write("**Affected URLs:**")
                for url in rec["affected_urls"]:
                    st.write(f"- {url}")


def tab_crawl(audit: dict) -> None:
    c = audit["crawl"]
    cols = st.columns(4)
    cols[0].metric("Pages analyzed", f"{c['pages_analyzed']} / {c['max_pages']}")
    cols[1].metric("Pages skipped", c["pages_skipped"])
    cols[2].metric("Pages failed", c["pages_failed"])
    cols[3].metric("Internal link targets", c["unique_internal_links"])
    st.write(f"**Page limit reached:** {c['page_limit_reached']} · **Depth limit ({c['max_depth']}) reached:** {c['depth_limit_reached']}")
    st.write(f"**robots.txt:** {c['robots_txt']}")
    st.subheader("Limitations")
    for item in audit["limitations"]:
        st.write(f"- {item}")
    st.subheader("Crawled pages")
    st.dataframe(pd.DataFrame(audit["pages"]), hide_index=True, width="stretch")
    if audit["skipped_pages"]:
        st.subheader("Skipped pages")
        st.dataframe(pd.DataFrame(audit["skipped_pages"]), hide_index=True, width="stretch")


def render_dashboard(audit: dict) -> None:
    render_score(audit)
    st.subheader("Five metrics")
    render_cards(audit)
    tabs = st.tabs(["Page SEO", "Broken links", "Headings", "Structured data", "AI readiness", "Recommendations", "Crawl & limitations"])
    for tab, fn in zip(tabs, (tab_page_seo, tab_links, tab_headings, tab_structured, tab_ai_readiness, tab_recommendations, tab_crawl)):
        with tab:
            fn(audit)
    st.download_button("⬇️ Download audit JSON", json.dumps(audit, indent=2), file_name=f"audit-{audit['audit_id']}.json", mime="application/json")


def main() -> None:
    st.title("📈 AI Marketing Intelligence Assistant")
    st.write("Crawl a product website, measure five SEO metrics with deterministic code, and get an AI-written action list.")
    api_url = st.sidebar.text_input("Backend API URL", API_URL)
    st.sidebar.caption("Metrics and score come from Python code. The LLM only writes recommendations.")

    with st.form("audit_form"):
        url = st.text_input("Website URL", placeholder="https://www.example.com", key="website_url")
        submitted = st.form_submit_button("Analyze Website", type="primary")

    if submitted:
        if not url.strip():
            st.session_state["error"], st.session_state["audit"] = "Please enter a website URL.", None
        else:
            with st.status("Crawling pages, checking links and calculating metrics… (can take a minute)", expanded=True) as status:
                audit, error = call_api(api_url, url.strip())
                status.update(label="Audit complete" if audit else "Audit failed", state="complete" if audit else "error")
            st.session_state["audit"], st.session_state["error"] = audit, error

    if st.session_state.get("error"):
        st.error(st.session_state["error"])
    if st.session_state.get("audit"):
        render_dashboard(st.session_state["audit"])


main()
