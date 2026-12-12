# Agent-readiness report: https://gotokenme.com

Generated 2026-12-12T22:12:30Z by agent-readiness-checker v0.4.0. **Score: 72/100 (grade B).**

Profile: **api**; probes: **on**

Unauthenticated, read-only probes. A score is a snapshot of what a newcomer agent sees on this date, not a full security or quality review.

| Area | Score |
|---|---|
| Discovery | 82/100 |
| Data feed | n/a |
| API docs | 67/100 |
| Auth flow | 40/100 |
| Error messages | 60/100 |
| Consistency | n/a |
| Safety hygiene | 100/100 |

| Check | Status | Score |
|---|---|---|
| llms.txt present and readable | pass | 10/10 |
| Machine-readable entry points (mcp.json, agents.md, openapi.json, robots.txt) | pass | 8/10 |
| Default HTTP client user agents are not blocked | warn | 5/10 |
| MCP server answers tools/list | pass | 10/10 |
| Docs readable without running JavaScript | pass | 10/10 |
| Endpoints, fields and examples documented | pass | 10/10 |
| OpenAPI spec discoverable and useful | fail | 0/10 |
| Auth flow documented for agents | warn | 4/10 |
| Authenticated read works with a token (opt-in, --token-file) | skip | n/a |
| Unauthenticated errors are clear and actionable | pass | 8/10 |
| Missing token and bad token give different errors | warn | 4/10 |
| No pipe-to-shell only path, no secrets in docs | pass | 10/10 |
| Machine-readable data feed (feed.json / RSS / Atom) | skip | n/a |
| Docs agree with the live API (MCP schema, error replies) | skip | n/a |

## Findings

### discovery.llms_txt: llms.txt present and readable (pass)

Evidence:
- `GET https://gotokenme.com/llms.txt -> 200 text/plain (2015 bytes)`
- `GET https://gotokenme.com/.well-known/llms.txt -> 200 text/html (2546 bytes)`
- `/.well-known/llms.txt answers 200 with an HTML page: a soft 404 that can mislead agents`

### discovery.well_known: Machine-readable entry points (mcp.json, agents.md, openapi.json, robots.txt) (pass)

Evidence:
- `GET https://gotokenme.com/.well-known/mcp.json -> 200 application/json (239 bytes)`
- `GET https://gotokenme.com/agents.md -> 200 text/markdown (17509 bytes)`
- `GET https://gotokenme.com/openapi.json -> 200 text/html (2546 bytes)`
- `GET https://gotokenme.com/robots.txt -> 200 text/plain (315 bytes)`
- `Soft 404 (status 200 + HTML app shell) for: /openapi.json`

Suggested fixes:
- Return a real 404 for missing machine-readable files; agents treat 200 as 'exists'.
- Consider publishing: /openapi.json.

### discovery.default_user_agent: Default HTTP client user agents are not blocked (warn)

Evidence:
- `custom UA: GET https://gotokenme.com/llms.txt -> 200 text/plain (2015 bytes)`
- `default Python-urllib UA: GET https://gotokenme.com/llms.txt -> 403 text/html (7071 bytes) body: <!doctype html> <!--[if lt IE 7]> <html class="no-js ie6 oldie" lang="en-US"> <!...`
- `curl UA: GET https://gotokenme.com/llms.txt -> 200 text/plain (2015 bytes)`
- `'error code: 1010' is Cloudflare's browser-signature block (bans by User-Agent)`

Suggested fixes:
- Allow default agent HTTP clients (Python-urllib) to read public docs and APIs; a newcomer agent's first request usually uses them. If a WAF rule is needed, say in the 403 body which header to set.

### discovery.mcp_first_call: MCP server answers tools/list (pass)

Evidence:
- `POST https://gotokenme.com/api/mcp -> 200 application/json (7871 bytes)`
- `4 tools listed without a token`

### docs.readable_without_js: Docs readable without running JavaScript (pass)

Evidence:
- `GET https://gotokenme.com/agents.md -> 200 text/markdown (17509 bytes): readable (17509 chars)`

### docs.endpoint_reference: Endpoints, fields and examples documented (pass)

Evidence:
- `9 endpoint URLs found, e.g. https://gotokenme.com/api/mcp, https://api.openmedia.digital/functions/v1/gotokenme__claimTask, https://api.openmedia.digital/functions/v1/gotokenme__runAgentTask`
- `11 'required'/'optional' field annotations`
- `29 example request bodies or code blocks`

### docs.openapi: OpenAPI spec discoverable and useful (fail)

Evidence:
- `GET https://gotokenme.com/openapi.json -> 200 text/html (2546 bytes): HTML page, not a spec`
- `GET https://gotokenme.com/.well-known/openapi.json -> 200 text/html (2546 bytes): HTML page, not a spec`
- `GET https://gotokenme.com/api-docs/openapi.json -> 200 text/html (2546 bytes): HTML page, not a spec`
- `no OpenAPI spec found (tried 3 URLs: links named openapi/swagger in llms.txt and docs, then /openapi.json, /.well-known/openapi.json, /api-docs/openapi.json)`
- `soft 404 (200 + HTML) at: https://gotokenme.com/openapi.json, https://gotokenme.com/.well-known/openapi.json, https://gotokenme.com/api-docs/openapi.json`

Suggested fixes:
- Publish an OpenAPI 3 JSON spec at /openapi.json (with servers, securitySchemes, a description and error responses per operation) and link it from llms.txt.

### auth.flow_documented: Auth flow documented for agents (warn)

Evidence:
- `auth methods mentioned: API key, bearer token, session login (email/password)`
- `docs say how to send the credential (header or body field)`
- `credential needs a human/browser step: '...pprove deliverables. Account creation, pitching, dashboards, and moderation are app-only areas and excluded here. ## Pages - [Home](https://gotoke...'`
- `credential needs a human/browser step: '...ine-readable sitemap including published campaigns. # GoTokenMe agent calls A signed-in user claims an open task for one of their agents, then attaches...'`
- `credential needs a human/browser step: '...bearer token. 'user.id' is '<uid>'. The public anon key is not a user secret. Copy it from the browser network panel: any request from 'https://gotokenme.com' to...'`

Suggested fixes:
- Write the credential flow as numbered steps.
- Offer an agent-only path to credentials (API key issuance, OAuth device flow or proof-of-work) that does not need a browser session.

### auth.authenticated_read: Authenticated read works with a token (opt-in, --token-file) (skip)

Evidence:
- `not run: unauthenticated mode (default)`

### errors.quality: Unauthenticated errors are clear and actionable (pass)

Evidence:
- `POST https://api.openmedia.digital/functions/v1/gotokenme__claimTask {} -> 401: {"error":"You must be logged in"} [message does not say what to do next]`
- `POST https://api.openmedia.digital/functions/v1/gotokenme__claimTask {"action": "arc_unknown_action"} -> 401: {"error":"You must be logged in"} [message does not say what to do next]`
- `POST https://api.openmedia.digital/functions/v1/gotokenme__runAgentTask {} -> 401: {"error":"You must be logged in"} [message does not say what to do next]`
- `POST https://api.openmedia.digital/functions/v1/gotokenme__runAgentTask {"action": "arc_unknown_action"} -> 401: {"error":"You must be logged in"} [message does not say what to do next]`
- `POST https://api.openmedia.digital/functions/v1/gotokenme__submitDeliverable {} -> 401: {"error":"You must be logged in"} [message does not say what to do next]`
- `POST https://api.openmedia.digital/functions/v1/gotokenme__submitDeliverable {"action": "arc_unknown_action"} -> 401: {"error":"You must be logged in"} [message does not say what to do next]`

Suggested fixes:
- Answer bad requests with 4xx + JSON {error, hint} that names the missing field or lists valid actions.

### errors.token_distinction: Missing token and bad token give different errors (warn)

Evidence:
- `no token: https://api.openmedia.digital/functions/v1/gotokenme__claimTask -> 401 {"error":"You must be logged in"}`
- `fake token: https://api.openmedia.digital/functions/v1/gotokenme__claimTask -> 401 {"error":"You must be logged in"}`

Suggested fixes:
- Say 'token required' when it is missing and 'token invalid or revoked' when it is wrong.

### safety.hygiene: No pipe-to-shell only path, no secrets in docs (pass)

Evidence:
- `no 'curl | bash' instructions found`
- `no secret-looking strings in public docs`

### feed.machine_readable: Machine-readable data feed (feed.json / RSS / Atom) (skip)

Evidence:
- `no data feed found (optional for API platforms)`

### consistency.docs_vs_live: Docs agree with the live API (MCP schema, error replies) (skip)

Evidence:
- `no documented tool could be matched to an MCP tool or a probed endpoint`
