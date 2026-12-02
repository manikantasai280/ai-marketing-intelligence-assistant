# AI Marketing Intelligence Assistant

Enter a product website URL. The app crawls it, measures **five SEO metrics** and an **overall SEO score** with deterministic Python code, and then (optionally) asks an LLM to turn the findings into a prioritised action list.

> **Hard rule:** metric values and the overall score are calculated only by Python code. The LLM never calculates, invents or modifies them. It only writes recommendations from the evidence it is given, and its output is validated.

## Features
- Breadth-first crawler: max 30 pages, depth 3, same hostname only, bounded concurrency (5), 10 s timeout, robots.txt respected, URL normalization and de-duplication.
- SSRF protection on the start URL **and every redirect hop** (see *Security*).
- Five metrics: Title & meta description, Broken internal links (mandatory) + Heading structure, Structured data (JSON-LD), AI search readiness. Definitions, formulas and good/bad thresholds: [`docs/METRICS.md`](docs/METRICS.md).
- Weighted overall score (20 / 25 / 15 / 20 / 20) in a separate scoring module.
- LLM recommendations via Groq (modular provider). **Works without an API key**: everything except the recommendations still runs.
- FastAPI JSON API + Streamlit dashboard + JSON export + JSON file history.
- 133 automated tests, all offline (mocked HTTP and DNS).

## Tech stack
Python 3.11+, FastAPI, Pydantic v2, HTTPX, BeautifulSoup4, Streamlit, Groq (via plain HTTPX), pytest + pytest-asyncio. No LangChain/LangGraph, no database.

## Architecture
A plain sequential pipeline (why not an agent framework: see `DECISIONS.md`):

```
POST /api/audits
  -> validate URL (SSRF checks)            core/security.py
  -> crawl, BFS, robots.txt                crawler/
  -> check internal links (HTTP status)    crawler/link_checker.py
  -> parse HTML, 5 metric analyzers        analyzers/
  -> deterministic weighted score          scoring/scorer.py
  -> LLM recommendations (optional)        ai/
  -> validated JSON response (+ saved)     services/audit_service.py
```

```
backend/app/
  main.py            FastAPI app, error handlers (one error shape for everything)
  api/routes.py      GET /health, POST /api/audits, GET /api/audits/{id}
  core/              config (env vars), errors, security (SSRF)
  crawler/           url_utils, fetcher (safe HTTP), robots, crawler (BFS), link_checker
  analyzers/         title_meta, broken_links, headings, structured_data, ai_readiness
  scoring/scorer.py  weights + overall score (pure math)
  ai/                base (provider interface), groq_provider, evidence, recommendations
  models/schemas.py  Pydantic request/response models
  services/          audit_service (the workflow), audit_store (JSON files)
backend/tests/       offline tests
frontend/app.py      Streamlit dashboard (calls the API; contains no SEO logic)
docs/METRICS.md      metric definitions
scripts/generate_results.py   runs a real audit and writes RESULTS.md
```

## Installation
```bash
python -m venv .venv
```

Activate the virtual environment, install dependencies, and copy the environment template:

**Windows PowerShell**
```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

**macOS/Linux**
```bash
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```
Optional: put a free key from https://console.groq.com in `.env` as `GROQ_API_KEY=...`. Without it the dashboard shows "AI recommendations unavailable" and everything else works. **Never commit `.env`** (it is git-ignored).

## Run
Activate the virtual environment in **each** terminal before starting its service.

**Windows PowerShell — terminal 1, from the project root (backend):**
```powershell
.\.venv\Scripts\Activate.ps1
Set-Location backend
uvicorn app.main:app --reload --port 8000
```

**Windows PowerShell — terminal 2, from the project root (dashboard):**
```powershell
.\.venv\Scripts\Activate.ps1
streamlit run frontend\app.py
```

**macOS/Linux — terminal 1 (backend):**
```bash
source .venv/bin/activate
cd backend
uvicorn app.main:app --reload --port 8000
```

**macOS/Linux — terminal 2, from the project root (dashboard):**
```bash
source .venv/bin/activate
streamlit run frontend/app.py
```
Generate `RESULTS.md` from a **real** audit (needs internet):
```bash
python scripts/generate_results.py https://www.your-chosen-site.com --why "why I chose it"
```

## Tests
```bash
pytest            # from the project root; no internet or API key needed
```

## API
`GET /health` -> `{"status": "ok", "llm_configured": false}` when no Groq key is configured; `llm_configured` is `true` when a key is configured.

`POST /api/audits` body `{"url": "https://example.com"}` (a bare `example.com` is accepted and becomes `https://example.com`).

```bash
curl -X POST localhost:8000/api/audits -H 'content-type: application/json' -d '{"url":"https://example.com"}'
```
Response (structure only, values elided): `audit_id`, `created_at`, `starting_url`, `crawl` (pages attempted/analyzed/failed/skipped, limits, limit-reached flags, robots note, duration), `pages`, `skipped_pages`, `limitations`, `metrics` (5 × `{key, name, status, score, passed, summary, issues, details}`), `score` (`score`, `grade`, `complete`, `contributions`, `notes`), `broken_links`, `unverified_links`, `ai_status` (`available | not_configured | rate_limited | failed`), `ai_recommendations` (`priority, problem, evidence, affected_urls, recommended_action, expected_business_benefit, estimated_effort`).

`GET /api/audits/{audit_id}` returns a stored audit (JSON files in `data/audits/`).

Errors always look like `{"error": {"code": "...", "message": "..."}}`:

| HTTP | code | when |
|---|---|---|
| 422 | `invalid_request` | missing/invalid body |
| 422 | `invalid_url` / `unsupported_scheme` | malformed URL / not http(s) |
| 400 | `url_blocked` | localhost, private/loopback/link-local/reserved IP, credentials, redirect to such an address |
| 422 | `host_not_found` | DNS lookup failed |
| 502 | `site_unreachable` | no HTML page could be fetched (down, 404, blocked, timeout) |
| 404 | `not_found` | unknown audit id |
| 500 | `internal_error` | unexpected error (details only in server log) |

## Security (SSRF)
Implemented and tested: http/https allowlist; credentials, `localhost` and `.local/.internal` names rejected; the hostname is resolved and **all** answers must be public (private, loopback, link-local incl. `169.254.169.254`, reserved, CGNAT, multicast and IPv4-mapped IPv6 are rejected); redirects are followed manually and each hop is validated before it is requested.
**Not claimed:** complete protection. Residual risk: *DNS rebinding* (the name is resolved again by HTTPX at connect time) and HTTP proxy environment variables (`HTTP_PROXY`) would move name resolution to the proxy. Production hardening: connect to the validated IP via a custom transport and run the crawler in a network-isolated sandbox. The API also has no authentication or rate limiting.

## Known limitations
- Only server-rendered HTML is analyzed; JavaScript-rendered content/links are invisible (no browser automation).
- Same hostname only (`example.com` and `www.example.com` are different; if the start URL redirects to another host, that host is audited). Subdomains are not crawled.
- A robots.txt 4xx response is treated as unavailable and allows crawling; a 5xx response or network failure is treated as unreachable and blocks crawling, following RFC 9309. Python's robots parser does not support `*` / `$` wildcards in paths.
- Extra link checks beyond pages already crawled are capped by `MAX_LINK_CHECKS` (default: 100). `RESULTS.md` records an audit run with the non-default `MAX_LINK_CHECKS=300` override, which allowed 300 extra HTTP checks; set that environment variable to reproduce its check budget.
- JSON-LD check is basic detection, not full Schema.org validation. AI readiness is a heuristic and does **not** predict AI citations. Product-term matching is English-only.
- Score penalties and thresholds are judgement calls (documented in `docs/METRICS.md`).
- The audit runs synchronously inside one request (up to ~4 minutes max); the dashboard shows a spinner, not real progress.
- LLM text (e.g. numbers quoted in "evidence") cannot be fully verified; only URLs are checked against the evidence.
#   a i - m a r k e t i n g - i n t e l l i g e n c e - a s s i s t a n t  
 