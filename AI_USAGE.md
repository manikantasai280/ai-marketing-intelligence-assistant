# AI_USAGE

> ✏️ **This file must reflect YOUR real experience.** Items marked **[YOU]** are placeholders. Don't submit them unedited, and delete anything you can't truthfully claim. The two examples below really happened while this project was built, but replace or extend them with ones you personally noticed.

**AI tools used.** Claude (chat, as senior-engineer/mentor, via the master prompt) to plan the architecture, write the code, tests and docs. **[YOU: add any other tool, e.g. ChatGPT/Copilot, and what you used it for.]**

**What the AI helped build.** Crawler, SSRF checks, five analyzers, scoring module, Groq provider, API, Streamlit dashboard, tests and documentation drafts. **[YOU: say which parts you read line by line.]**

**Case 1: wrong scaffolding command (caught by the tool output).** The AI created the folder tree with `mkdir -p backend/app/{api,crawler,...}` in a shell (`sh`) that does not expand braces, which made a single literal directory named `{api,crawler,...}`. It was noticed because the next file write failed with "Directory nonexistent". Fix: recreate the folders with an explicit loop. Lesson: check that generated shell commands did what they claim.

**Case 2: a wrong test, not wrong code (caught by running the suite).** The AI wrote a test asserting that an empty `href=""` is "not crawlable" (`normalize_url("")` should return `None`). The test failed because resolving an empty reference against a base URL correctly returns the base page itself. The AI's expectation was wrong; the code was fine (empty hrefs are skipped in the link extractor). I removed the bad case instead of bending the code. After the suite passed I also deliberately broke 7 behaviours (SSRF IP check, redirect validation, weights, length boundary, page limit, URL filter, unverified status) to prove the tests really fail when the code is wrong. All 7 were caught.
**Case 3: a design flaw only a real site revealed.** All 126 mocked tests passed, but the first real run on a large server-rendered site gave Broken Links a score of 0 with *zero* broken links: faceted `?filter=` URLs flooded the crawl and 787 links hit my own 100-link check limit, each costing 3 points. The AI's scoring design punished the site for the tool's limits. Fixed (skipped links no longer cost points but cap the score; plain paths are prioritised) and covered with two new tests. Lesson: mocks prove code does what you wrote, not that what you wrote is sensible.
**[YOU: add a case you found yourself, e.g. an LLM answer that invented a URL/score, or a design you rejected.]**

**One part I wrote or checked without AI, and why.** **[YOU: e.g. "I hand-traced `normalize_url` and the SSRF `is_public_ip` function with 10 inputs because SSRF is security-critical" or "I re-computed one page's title/meta score by hand".  Only write what you actually did.]**

**With one more day.** Run audits on 10-20 real sites to calibrate score weights; connect-to-validated-IP transport for DNS-rebinding protection; background jobs with real crawl progress; a robots parser with wildcard support; Playwright fallback for JavaScript sites; schema-aware JSON-LD validation; a small evaluation set to measure recommendation quality; API authentication and rate limiting.
