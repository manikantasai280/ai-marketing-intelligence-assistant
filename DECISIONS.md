# DECISIONS

**Stack.** FastAPI + Pydantic (typed, validated JSON, free OpenAPI docs), HTTPX (async, mockable), BeautifulSoup (server-rendered HTML only: no Playwright because nothing in the brief needs it), Streamlit (fast dashboard that only calls the API), Groq (free tier, plain HTTPX behind a small provider interface).

**Crawl policy.** *30 pages / depth 3*: enough to cover homepage, navigation and key product pages while keeping an audit to about a minute and being polite to the site. *BFS*: with a page/depth budget it covers the most important (shallowest) pages first; DFS would burn the budget on one deep branch. *Same hostname*: keeps the scope to "this site" and avoids crawling third parties; subdomains are excluded and documented. *robots.txt respected*: ethical and expected of a crawler; excluded URLs are reported as skipped, not as audited. A 4xx robots response means unavailable and allows crawling; a 5xx or network failure means unreachable and requires complete disallow under RFC 9309.

**Assumptions I made.**
- A bare `example.com` means `https://example.com`.
- `/about` and `/about/` are the same page; tracking params (`utm_*`, `gclid`, ...) are removed, other query params kept.
- If the start URL redirects to another host (apex to `www`), that host is the audited site.
- "Internal" = exactly the same hostname.
- Pages that fail to load do not count as analyzed, but they consume crawl budget.
- Unreachable links are *unverified*, never healthy or broken; timeouts cost 3 points; links skipped by robots.txt or my check limit cost nothing but cap the score at 90. Within a crawl level, plain paths go before `?query` URLs so faceted pages don't eat the budget.
- A metric that can't be evaluated gets 0 points and the score is flagged incomplete; a site with zero fetched pages gets an error, not a score.

**Unclear in the brief, and how I resolved it.**
- *"Top 5 metrics"* vs "three are your choice": 2 mandatory + 3 custom (headings, structured data, AI readiness).
- *The overall score formula is not given*: weighted average (20/25/15/20/20), documented in `docs/METRICS.md`.
- *"Pass rule" per page or per site?* Per-page classification, site metric = mean of page scores (broken links: site-level).
- *Are boundaries inclusive?* Yes: 30 and 60, 70 and 160 pass.
- *"Short" action list*: 3-8 recommendations.
- *Expected effort 4-6 h vs large scope*: I built a broad version; the brief allows partial work, so limitations are stated openly.

**Scoring is separate from AI.** Scores must be reproducible and auditable; an LLM can hallucinate or drift. The LLM only gets finished evidence, returns JSON that is schema-validated, and invented URLs are stripped.

**Why not LangGraph.** The workflow is fixed and sequential (validate → crawl → analyze → score → recommend); an agent/graph would add state and complexity without benefit. It would make sense for multi-stage competitor or keyword research, multiple specialised agents, conditional retries, human approval, or long-running jobs.

**Three choices I would revisit.**
1. *Scoring weights and penalties* are judgement calls with no benchmark; I'd calibrate them on many real sites.
2. *SSRF hardening*: pin the connection to the validated IP (DNS rebinding) and run in an isolated network.
3. *Synchronous audits and stdlib robots parser*: move to background jobs with real progress, and a robots parser with wildcard support; consider Playwright for JavaScript sites.
