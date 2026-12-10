# Agent-readiness report: https://openmediainc.github.io/0human-onchain-activity-feed/

Generated 2026-12-10T14:17:28Z by agent-readiness-checker v0.3.0. **Score: 75/100 (grade B).**

Profile: **static-feed**; probes: **on**

Unauthenticated, read-only probes. A score is a snapshot of what a newcomer agent sees on this date, not a full security or quality review.

| Area | Score |
|---|---|
| Discovery | 50/100 |
| Data feed | 100/100 |
| API docs | n/a |
| Auth flow | n/a |
| Error messages | n/a |
| Consistency | n/a |
| Safety hygiene | 100/100 |

| Check | Status | Score |
|---|---|---|
| llms.txt present and readable | skip | n/a |
| Machine-readable entry points (agents.md, sitemap.xml, robots.txt) | fail | 0/10 |
| Default HTTP client user agents are not blocked | pass | 10/10 |
| MCP server answers tools/list | skip | n/a |
| Docs readable without running JavaScript | skip | n/a |
| Endpoints, fields and examples documented | skip | n/a |
| Auth flow documented for agents | skip | n/a |
| Unauthenticated errors are clear and actionable | skip | n/a |
| Missing token and bad token give different errors | skip | n/a |
| No pipe-to-shell only path, no secrets in docs | pass | 10/10 |
| Machine-readable data feed (feed.json / RSS / Atom) | pass | 10/10 |
| Docs agree with the live API (MCP schema, error replies) | skip | n/a |

## Findings

### discovery.llms_txt: llms.txt present and readable (skip)

Evidence:
- `GET https://openmediainc.github.io/0human-onchain-activity-feed/llms.txt -> 404 text/html (9379 bytes)`
- `GET https://openmediainc.github.io/0human-onchain-activity-feed/.well-known/llms.txt -> 404 text/html (9379 bytes)`
- `static-feed profile: llms.txt is optional for a site with no API (not scored)`

Suggested fixes:
- Optional: a short /llms.txt that links the feed URL and its schema helps agents find it.

### discovery.well_known: Machine-readable entry points (agents.md, sitemap.xml, robots.txt) (fail)

Evidence:
- `GET https://openmediainc.github.io/0human-onchain-activity-feed/agents.md -> 404 text/html (9379 bytes)`
- `GET https://openmediainc.github.io/0human-onchain-activity-feed/sitemap.xml -> 404 text/html (9379 bytes)`
- `GET https://openmediainc.github.io/robots.txt -> 404 text/html (9115 bytes)`
- `GitHub Pages project site: robots.txt is only read at https://openmediainc.github.io/robots.txt, which this repository cannot serve (not scored)`

Suggested fixes:
- robots.txt (optional here): crawlers only read it at the host root, and a GitHub Pages project site cannot publish files there. Add it to the openmediainc.github.io user/org-site repository, move the site to a custom domain, or skip it; a missing robots.txt does not block agents.
- Consider publishing: /agents.md, /sitemap.xml.

### discovery.default_user_agent: Default HTTP client user agents are not blocked (pass)

Evidence:
- `custom UA: GET https://openmediainc.github.io/0human-onchain-activity-feed/ -> 200 text/html (2736 bytes)`
- `default Python-urllib UA: GET https://openmediainc.github.io/0human-onchain-activity-feed/ -> 200 text/html (2736 bytes)`
- `curl UA: GET https://openmediainc.github.io/0human-onchain-activity-feed/ -> 200 text/html (2736 bytes)`

### discovery.mcp_first_call: MCP server answers tools/list (skip)

Evidence:
- `static-feed profile: no API on this site, check not scored`
- `no /.well-known/mcp.json with a 'url' field`

### docs.readable_without_js: Docs readable without running JavaScript (skip)

Evidence:
- `static-feed profile: no API on this site, check not scored`
- `no API-docs links found in llms.txt or mcp.json (pass --docs-url to add one)`

### docs.endpoint_reference: Endpoints, fields and examples documented (skip)

Evidence:
- `static-feed profile: no API on this site, check not scored`
- `no endpoint URLs found in llms.txt or readable docs`
- `few or no field annotations (0 'required'/'optional' words)`

### auth.flow_documented: Auth flow documented for agents (skip)

Evidence:
- `static-feed profile: no API on this site, check not scored`
- `no readable docs to look in`

### errors.quality: Unauthenticated errors are clear and actionable (skip)

Evidence:
- `static-feed profile: no API on this site, check not scored`
- `no documented endpoints to probe (pass --endpoint URL to add one)`

### errors.token_distinction: Missing token and bad token give different errors (skip)

Evidence:
- `static-feed profile: no API on this site, check not scored`
- `no probed endpoint asked for a token`

### safety.hygiene: No pipe-to-shell only path, no secrets in docs (pass)

Evidence:
- `no 'curl | bash' instructions found`
- `no secret-looking strings in public docs`

### feed.machine_readable: Machine-readable data feed (feed.json / RSS / Atom) (pass)

Evidence:
- `GET https://openmediainc.github.io/0human-onchain-activity-feed/feed.json -> 200 application/json (2197 bytes)`
- `JSON data feed ('transfers' list, schema_version 0.1) with 1 items`
- `items carry an id and a timestamp (amount_raw, amount_usdc, block_number, block_time, direction_for_registered, explorer_url, from, from_agent)`

### consistency.docs_vs_live: Docs agree with the live API (MCP schema, error replies) (skip)

Evidence:
- `needs probes and an API (skipped for --no-probe and the static-feed profile)`
