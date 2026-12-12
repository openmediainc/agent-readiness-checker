# Agent-readiness report: https://superagent-abc2475e.base44.app

Generated 2026-12-12T22:12:58Z by agent-readiness-checker v0.4.0. **Score: 33/100 (grade F).**

Profile: **api**; probes: **on**

Unauthenticated, read-only probes. A score is a snapshot of what a newcomer agent sees on this date, not a full security or quality review.

| Area | Score |
|---|---|
| Discovery | 33/100 |
| Data feed | n/a |
| API docs | 0/100 |
| Auth flow | 0/100 |
| Error messages | 100/100 |
| Consistency | n/a |
| Safety hygiene | 100/100 |

| Check | Status | Score |
|---|---|---|
| llms.txt present and readable | fail | 0/10 |
| Machine-readable entry points (mcp.json, agents.md, openapi.json, robots.txt) | fail | 0/10 |
| Default HTTP client user agents are not blocked | pass | 10/10 |
| MCP server answers tools/list | skip | n/a |
| Docs readable without running JavaScript | fail | 0/10 |
| Endpoints, fields and examples documented | fail | 0/10 |
| OpenAPI spec discoverable and useful | fail | 0/10 |
| Auth flow documented for agents | fail | 0/10 |
| Authenticated read works with a token (opt-in, --token-file) | skip | n/a |
| Unauthenticated errors are clear and actionable | pass | 10/10 |
| Missing token and bad token give different errors | skip | n/a |
| No pipe-to-shell only path, no secrets in docs | pass | 10/10 |
| Machine-readable data feed (feed.json / RSS / Atom) | skip | n/a |
| Docs agree with the live API (MCP schema, error replies) | skip | n/a |

## Findings

### discovery.llms_txt: llms.txt present and readable (fail)

Evidence:
- `GET https://superagent-abc2475e.base44.app/llms.txt -> 404 text/plain (0 bytes)`
- `GET https://superagent-abc2475e.base44.app/.well-known/llms.txt -> 401 application/json (222 bytes)`

Suggested fixes:
- Publish /llms.txt (plain text Markdown) describing the API, auth and docs links.

### discovery.well_known: Machine-readable entry points (mcp.json, agents.md, openapi.json, robots.txt) (fail)

Evidence:
- `GET https://superagent-abc2475e.base44.app/.well-known/mcp.json -> 401 application/json (222 bytes)`
- `GET https://superagent-abc2475e.base44.app/agents.md -> 401 application/json (222 bytes)`
- `GET https://superagent-abc2475e.base44.app/openapi.json -> 401 application/json (222 bytes)`
- `GET https://superagent-abc2475e.base44.app/robots.txt -> 200 text/plain (25 bytes)`
- `robots.txt disallows everything for all user agents`

Suggested fixes:
- If agents are welcome, allow at least /llms.txt and the docs in robots.txt.
- Consider publishing: /.well-known/mcp.json, /agents.md, /openapi.json.

### discovery.default_user_agent: Default HTTP client user agents are not blocked (pass)

Evidence:
- `custom UA: GET https://superagent-abc2475e.base44.app/ -> 200 text/html (15544 bytes)`
- `default Python-urllib UA: GET https://superagent-abc2475e.base44.app/ -> 200 text/html (15544 bytes)`
- `curl UA: GET https://superagent-abc2475e.base44.app/ -> 200 text/html (15544 bytes)`

### discovery.mcp_first_call: MCP server answers tools/list (skip)

Evidence:
- `no /.well-known/mcp.json with a 'url' field`

### docs.readable_without_js: Docs readable without running JavaScript (fail)

Evidence:
- `GET https://0human.rendrr.app/c/34bfe39c24ba4d3bbe58e53c37ef1542 -> 200 text/html (2459 bytes): empty JavaScript app shell (0 chars of visible text)`

Suggested fixes:
- Server-render the docs pages or publish them as .md/.txt/OpenAPI; agents fetch them without a browser.

### docs.endpoint_reference: Endpoints, fields and examples documented (fail)

Evidence:
- `no endpoint URLs found in llms.txt or readable docs`
- `few or no field annotations (0 'required'/'optional' words)`
- `few or no example requests (0)`

Suggested fixes:
- List every endpoint with its full URL and HTTP method.
- For each endpoint say which fields are required and which are optional.
- Add a copy-pasteable example request and response per endpoint.

### docs.openapi: OpenAPI spec discoverable and useful (fail)

Evidence:
- `GET https://superagent-abc2475e.base44.app/openapi.json -> 401 application/json (222 bytes)`
- `GET https://superagent-abc2475e.base44.app/.well-known/openapi.json -> 401 application/json (222 bytes)`
- `GET https://superagent-abc2475e.base44.app/api-docs/openapi.json -> 401 application/json (222 bytes)`
- `no OpenAPI spec found (tried 3 URLs: links named openapi/swagger in llms.txt and docs, then /openapi.json, /.well-known/openapi.json, /api-docs/openapi.json)`
- `401/403 at: https://superagent-abc2475e.base44.app/openapi.json, https://superagent-abc2475e.base44.app/.well-known/openapi.json (either a spec sits behind auth, or the host answers 401 for every unknown path; a newcomer agent can't tell which)`

Suggested fixes:
- If there is a spec, serve it without auth (it describes the API, it is not the API); answer 404, not 401, for paths that don't exist.
- Publish an OpenAPI 3 JSON spec at /openapi.json (with servers, securitySchemes, a description and error responses per operation) and link it from llms.txt.

### auth.flow_documented: Auth flow documented for agents (fail)

Evidence:
- `no readable docs to look in`

Suggested fixes:
- Document how an agent gets credentials, step by step.

### auth.authenticated_read: Authenticated read works with a token (opt-in, --token-file) (skip)

Evidence:
- `not run: unauthenticated mode (default)`

### errors.quality: Unauthenticated errors are clear and actionable (pass)

Evidence:
- `POST https://superagent-abc2475e.base44.app/functions/brokerFront {} -> 400: { "ok": false, "error": "unknown action. Use: list, register, invoke, usage" }`
- `POST https://superagent-abc2475e.base44.app/functions/brokerFront {"action": "arc_unknown_action"} -> 400: { "ok": false, "error": "unknown action. Use: list, register, invoke, usage" }`

### errors.token_distinction: Missing token and bad token give different errors (skip)

Evidence:
- `no probed endpoint asked for a token`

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
