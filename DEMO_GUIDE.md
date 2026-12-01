# Demo guide (2-5 minutes)

You record the video yourself. Target ≈ 4 minutes. Before recording: backend and dashboard running (see README), `GROQ_API_KEY` set, and one real audit already done once so you know it works. Replace `<SITE>` with your chosen website.

| Time | Do | Say (adapt in your own words) |
|---|---|---|
| 0:00 | Show the dashboard title | "This is an AI Marketing Intelligence Assistant. A marketer enters a product website; it crawls it, measures five SEO metrics with Python, and uses an LLM only to write the action list." |
| 0:20 | Type `<SITE>`, click **Analyze Website** | "I chose `<SITE>` because **[your reason]**. The backend crawls up to 30 pages, depth 3, same hostname only, respecting robots.txt." |
| 0:40 | While the spinner runs, open the "Crawl & limitations" tab afterwards | "It uses breadth-first search so the most important, shallowest pages are covered first when the page budget runs out." |
| 1:00 | Point at the overall score and the five cards | "Overall score is a weighted average: broken links 25%, title/meta 20%, structured data 20%, AI readiness 20%, headings 15%. It's calculated in a separate scoring module; the LLM never touches it." |
| 1:30 | Page SEO tab → Broken links tab | "Mandatory metrics: titles must be 30-60 characters, descriptions 70-160; broken links are 4xx/5xx internal links with the page they were found on. Timeouts are 'unverified', not broken." |
| 2:00 | Headings, Structured data, AI readiness tabs | "My three choices: heading structure, JSON-LD structured data, and AI-search readiness: a transparent heuristic of content signals. It does **not** predict ChatGPT/Perplexity citations." |
| 2:45 | Recommendations tab | "The LLM receives only the audit evidence, returns validated JSON, and any URL it invents is removed. Each item has priority, evidence, action, benefit and effort." |
| 3:15 | **Error handling:** enter `http://localhost` (blocked), then `ftp://x.com` (unsupported scheme) | "The URL is user input and the server fetches it, so SSRF protection rejects private addresses, and re-checks every redirect." |
| 3:35 | Optional: stop the API key / show the sidebar note, or open `/docs` | "Without an API key everything still works; only the recommendations are marked unavailable." |
| 3:50 | Show `DECISIONS.md` / run `pytest` | "126 offline tests. I didn't use LangGraph because the workflow is fixed and sequential. Known limits: no JavaScript rendering, DNS-rebinding not fully mitigated. Thanks!" |

Tips: keep the browser zoom at ~110%; don't scroll fast; mention one real finding from your site (e.g. a specific broken link or missing title) so it's clear the results are real.
