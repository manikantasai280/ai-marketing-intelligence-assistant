# AI_USAGE

**Tools used.** Claude (chat) helped plan the architecture and generate code, tests, and documentation. ChatGPT helped review audit results, explain limitations, and improve documentation. AI-generated work was treated as a starting point and checked through tests and real audits.

**Examples where verification changed the work.**
- **Scaffolding:** An AI-generated brace-expansion `mkdir` command ran in a shell that did not expand braces. The next file write failed; the folders were recreated explicitly.
- **Test assumption:** An AI-authored test expected `normalize_url("")` to return `None`. It failed because an empty relative reference resolves to the base URL; it was removed because empty anchors are skipped by the link extractor. The code was not changed to satisfy the incorrect expectation.
- **Scoring on a real site:** The mocked suite passed, but a real audit gave Broken Links a score of 0 despite no broken links: faceted URLs exhausted the check budget and were penalized. Scoring was changed so tool-skipped links do not incur penalties, and plain paths are prioritized.
- **Groq model:** A real request using `llama-3.3-70b-versatile` returned HTTP 404. The configured model was updated to `openai/gpt-oss-120b`; a later real run generated recommendations.
- **Cloudflare links:** A real Cal.com run counted 26 `/cdn-cgi/l/email-protection` links as broken. The pattern was identified as Cloudflare email protection and excluded; a later run reported one actual broken link.

**With one more day.** Calibrate scores on more sites; pin outbound connections to validated IPs; add background jobs and progress; use a robots parser with wildcard support; consider JavaScript rendering; validate JSON-LD against schemas; evaluate recommendation quality; add API authentication and rate limiting.
