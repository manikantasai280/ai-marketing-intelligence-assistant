# Metric definitions

Every metric score is 0-100 and is computed by deterministic Python (`backend/app/analyzers/`). The LLM never sees or changes them. A page is only analyzed if it was fetched successfully as HTML (HTTP 2xx/3xx-followed, same hostname).

Overall score = Title×0.20 + Broken links×0.25 + Headings×0.15 + Structured data×0.20 + AI readiness×0.20
(`backend/app/scoring/scorer.py`). A metric that cannot be evaluated contributes **0 points** (never full marks) and the result is flagged `complete: false`. If nothing can be evaluated the overall score is `null`.

---
## 1. Title & meta description (mandatory)
- **Why it matters:** the title and description are what people read in Google's results; they drive click-through rate and tell search engines what the page is about.
- **How measured:** per page, whitespace-collapsed character count of `<title>` and `<meta name="description">`. Each element is classified *missing / too short / within range / too long* (title 30-60, description 70-160, both inclusive).
- **Page score:** per element: within range = 50, too short or too long = 25, missing = 0 (max 100). **Metric score** = mean of page scores.
- **Good / bad:** *good* = every page has both elements within range. Missing elements are the worst result.

## 2. Broken internal links (mandatory)
- **Why it matters:** broken links frustrate visitors, waste crawl budget and leak ranking value; on a product site they can mean lost sales.
- **How measured:** every unique internal destination (same hostname) linked from a crawled page is checked. Pages already fetched by the crawler reuse that result; other destinations get a `HEAD` request, confirmed with `GET` if it fails. HTTP 4xx/5xx = **broken**. Timeouts, network errors, robots.txt-excluded or over-limit links = **unverified** (not healthy, not broken). External links are ignored.
- **Score:** `100 - 10 × broken destinations - 3 × unverified destinations`, floor 0. "Unverified" here means we tried and got a timeout/network error. Links that *we* chose not to check (disallowed by robots.txt, or beyond the 100-link check limit) cost no points, because that would punish the site for our limits, but they cap the score at 90 and prevent a "pass". Plain paths are checked before `?query` variants.
- **Good / bad:** *pass* = zero broken links (and zero unverified, otherwise the result is "cannot confirm"). Each broken destination is reported with the page(s) it was found on.

## 3. Heading structure (custom)
- **Why it matters:** headings show search engines and screen-reader users how a page is organised; a clear single H1 states the page topic. (This checks structure only, not content quality.)
- **How measured:** per page: number of H1 and H2, empty heading tags, and skipped levels (e.g. H2 followed by H4).
- **Page score:** start at 100, subtract: no H1 -40, more than one H1 -20, no H2 -10, any empty heading -15, any skipped level -15 (floor 0). **Metric score** = mean.
- **Good / bad:** *good* = score ≥ 80 (exactly one H1, at least one H2, no empty or skipped headings).

## 4. Structured data / JSON-LD (custom)
- **Why it matters:** Schema.org markup lets search engines and AI assistants understand products, the organisation and page types, enabling rich results.
- **How measured:** all `<script type="application/ld+json">` blocks are parsed. Detected: block count, JSON validity, `@type` values (also inside `@graph`/nested objects). Key types: Organization, WebSite, Product, Article, BreadcrumbList.
- **Score (site level):** `60 × (pages with ≥1 valid block / pages) + 6 × (key types found, max 5) + 10 × (valid blocks / all blocks)`.
- **Good / bad:** *good* = score ≥ 80. Malformed JSON-LD is listed explicitly. **Limit:** this is basic detection, not full Schema.org or Google rich-result validation.

## 5. AI search readiness (custom, heuristic)
- **Why it matters:** AI answer engines (ChatGPT search, Perplexity, Google AI Overviews) quote pages that are easy to read, clearly structured and clearly about something.
- **How measured (per page, 100 points):**

| Sub-check | Points | Rule |
|---|---|---|
| Extractable text | 25 | 25 × min(words in main content / 300, 1) |
| Main content | 10 | `<main>`, `<article>` or `role="main"` exists |
| Descriptive headings | 15 | 15 × share of headings with ≥2 words and not generic ("Home", "Welcome"...) |
| Product/service info | 10 | Product-like JSON-LD type or ≥2 product terms (pricing, features, demo...) = 10; one term = 5 |
| Brand info | 10 | Organization/WebSite JSON-LD or `og:site_name` |
| Readable structure | 15 | ≥3 paragraphs = 8 (1-2 = 4); list/table or ≥2 H2 = 7 |
| Useful metadata | 15 | meta description 5 + canonical link 5 + `og:title`/`og:description` 5 |

- **Metric score** = mean of page scores. *Good* = ≥ 80.
- **Also reported (not scored):** whether robots.txt allows GPTBot, PerplexityBot, Google-Extended, ClaudeBot.
- **Limit:** observable signals only. It does **not** predict whether any AI system will cite or rank the site. Product terms are English-only.
