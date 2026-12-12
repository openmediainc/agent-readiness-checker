"""The checks. Each check returns a dict:

    {id, area, title, score (0-10 or None when skipped), status, evidence[], fixes[]}

Probes are unauthenticated by default. The only request bodies sent are ``{}``,
an unknown action name and an obviously fake token, so no check can create,
buy or change anything on the target. With ``--token-file`` the token is sent
only as a GET header to the ``--auth-probe`` URLs the user names, and it is
scrubbed from every evidence string and log line before a report is built.
"""

import json
import re
from urllib.parse import urljoin, urlparse

from . import openapi
from .textutil import (extract_endpoints, extract_links, find_secret_like,
                       html_visible_text, is_spa_shell, redact)

PROBE_ACTION = "arc_unknown_action"
FAKE_TOKEN = "arc-invalid-token-0000"
CURL_UA = "curl/8.5.0"
# Endpoints whose names suggest money or invocation are never probed.
UNSAFE_NAME = re.compile(r"pay|buy|x402|gateway|invoke|checkout|purchase|charge|grant_type", re.I)


def _status(score):
    if score is None:
        return "skip"
    if score >= 8:
        return "pass"
    if score >= 4:
        return "warn"
    return "fail"


def result(cid, area, title, score, evidence, fixes):
    if score is not None:
        score = max(0, min(10, int(round(score))))
    return {"id": cid, "area": area, "title": title, "score": score, "max": 10,
            "status": _status(score), "evidence": evidence, "fixes": fixes if (score is None or score < 10) else []}


def describe(r):
    if r.status == 0:
        return "%s %s -> no response (%s)" % (r.method, r.url, r.error)
    return "%s %s -> %s %s (%d bytes)" % (r.method, r.url, r.status, r.content_type or "?", len(r.body))


class Context:
    def __init__(self, base_url, fetcher, endpoints=None, probe=True, max_docs=5, max_probes=3, docs=None,
                 profile="auto", token=None, auth_probes=None, token_header="Authorization",
                 token_prefix="Bearer "):
        self.token = token or None  # never logged; see scrub()
        self.auth_probes = list(auth_probes or [])
        self.token_header = token_header
        self.token_prefix = token_prefix
        self.openapi = None     # parsed OpenAPI/Swagger spec, if one was found
        self.base_url = base_url.rstrip("/") + "/"
        self.profile = profile  # "auto", "api" or "static-feed"; resolved by run_checks()
        self.feed = None        # {"url", "kind", "items"} of the data feed that was found
        self.mcp_tools = None   # tools list from MCP tools/list
        self.unknown_action_replies = []  # (url, Response) for the unknown-action probe
        self.fetcher = fetcher
        self.extra_endpoints = list(endpoints or [])
        self.extra_docs = list(docs or [])
        self.probe = probe
        self.max_docs = max_docs
        self.max_probes = max_probes
        self._cache = {}
        self.llms_text = ""     # text of the llms.txt that was found
        self.llms_url = None
        self.mcp = None         # parsed /.well-known/mcp.json
        self.doc_texts = {}     # url -> readable text of docs pages
        self.request_log = []

    def url(self, path):
        return urljoin(self.base_url, path.lstrip("/"))

    def origin_url(self, path):
        """URL at the host root (robots.txt is only read there, per RFC 9309)."""
        u = urlparse(self.base_url)
        return "%s://%s/%s" % (u.scheme, u.netloc, path.lstrip("/"))

    def github_project_site(self):
        """True for GitHub Pages project sites such as https://user.github.io/repo/."""
        u = urlparse(self.base_url)
        return (u.hostname or "").endswith(".github.io") and u.path.strip("/") != ""

    @property
    def static(self):
        return self.profile == "static-feed"

    def get(self, url, **kw):
        key = ("GET", url, kw.get("user_agent"))
        if key not in self._cache:
            r = self.fetcher.get(url, **kw)
            self._cache[key] = r
            self.request_log.append(describe(r))
        return self._cache[key]

    def post(self, url, body, **kw):
        r = self.fetcher.post(url, body, **kw)
        self.request_log.append(describe(r) + " body=" + json.dumps(body))
        return r

    def get_authenticated(self, url):
        """GET with the user's token. Not cached; the log line says only that a token was sent."""
        r = self.fetcher.get(url, headers={self.token_header: self.token_prefix + self.token})
        self.request_log.append(describe(r) + " [token from --token-file sent; redacted]")
        return r

    def scrub(self, text):
        """Remove the user's token (and its common encodings) from a string."""
        if not self.token or not isinstance(text, str):
            return text
        for form in token_forms(self.token):
            text = text.replace(form, "[REDACTED-TOKEN]")
        return text

    def all_doc_text(self):
        return "\n".join([self.llms_text] + list(self.doc_texts.values()))


def token_forms(token):
    """The token as written, plus forms it could take inside a JSON, HTML or URL-encoded report."""
    import html as _html
    from urllib.parse import quote
    forms = {token, json.dumps(token)[1:-1], _html.escape(token, quote=True), quote(token, safe="")}
    return sorted((f for f in forms if f), key=len, reverse=True)


def _real_text(r, want_json=False):
    """A 200 response that is the requested resource, not an SPA fallback page."""
    if not r.ok:
        return False
    if want_json:
        return r.json() is not None
    return not r.looks_html()


# ---------------------------------------------------------------- discovery

def check_llms_txt(ctx):
    ev, fixes = [], []
    main = ctx.get(ctx.url("/llms.txt"))
    wk = ctx.get(ctx.url("/.well-known/llms.txt"))
    ev += [describe(main), describe(wk)]
    score = 0
    if _real_text(main):
        ctx.llms_text, ctx.llms_url = main.body, main.url
        score = 10
        if not main.body.lstrip().startswith("#"):
            score -= 2
            ev.append("llms.txt does not start with a Markdown '# Title' line")
            fixes.append("Start llms.txt with '# <Site name>' and a '> summary' line (llmstxt.org format).")
        if not extract_links(main.body, main.url):
            score -= 3
            ev.append("llms.txt contains no links")
            fixes.append("Link the API docs, auth guide and MCP endpoint from llms.txt.")
    elif _real_text(wk):
        ctx.llms_text, ctx.llms_url = wk.body, wk.url
        score = 7
        fixes.append("Also serve llms.txt at the site root (/llms.txt); most agents look there first.")
    else:
        if main.ok and main.looks_html():
            ev.append("/llms.txt returns HTML with status 200 (single-page-app fallback, not a real file)")
        fixes.append("Publish /llms.txt (plain text Markdown) describing the API, auth and docs links.")
        if ctx.static:
            ev.append("static-feed profile: llms.txt is optional for a site with no API (not scored)")
            return result("discovery.llms_txt", "Discovery", "llms.txt present and readable", None, ev,
                          ["Optional: a short /llms.txt that links the feed URL and its schema helps agents find it."])
    if wk.ok and wk.looks_html():
        ev.append("/.well-known/llms.txt answers 200 with an HTML page: a soft 404 that can mislead agents")
        fixes.append("Return 404 for files that do not exist instead of the app shell with status 200.")
    return result("discovery.llms_txt", "Discovery", "llms.txt present and readable", score, ev, fixes)


def check_well_known(ctx):
    ev, fixes = [], []
    if ctx.static:
        # A static data site has no API to describe; mcp.json/openapi.json are not expected.
        targets = [("/agents.md", False, 3), ("/sitemap.xml", False, 3)]
    else:
        targets = [("/.well-known/mcp.json", True, 3), ("/agents.md", False, 3), ("/openapi.json", True, 2)]
    score, avail = 0, sum(t[2] for t in targets)
    soft, found = [], []
    for path, want_json, pts in targets:
        r = ctx.get(ctx.url(path))
        ev.append(describe(r))
        if _real_text(r, want_json) or (path.endswith(".xml") and r.ok and "<urlset" in r.body):
            score += pts
            found.append(path)
            if path.endswith("mcp.json"):
                ctx.mcp = r.json()
        elif r.ok and r.looks_html():
            soft.append(path)
    robots_pts = 4 if ctx.static else 2
    robots = ctx.get(ctx.origin_url("/robots.txt"))
    ev.append(describe(robots))
    if _real_text(robots):
        avail += robots_pts
        if re.search(r"(?im)^user-agent:\s*\*\s*$(?:\n(?!user-agent).*)*?^disallow:\s*/\s*$", robots.body):
            ev.append("robots.txt disallows everything for all user agents")
            fixes.append("If agents are welcome, allow at least /llms.txt and the docs in robots.txt.")
        else:
            score += robots_pts
    elif ctx.github_project_site():
        # Not scored: the project owner cannot put a file at the host root.
        host = urlparse(ctx.base_url).hostname
        ev.append("GitHub Pages project site: robots.txt is only read at https://%s/robots.txt, "
                  "which this repository cannot serve (not scored)" % host)
        fixes.append("robots.txt (optional here): crawlers only read it at the host root, and a GitHub Pages "
                     "project site cannot publish files there. Add it to the %s user/org-site repository, "
                     "move the site to a custom domain, or skip it; a missing robots.txt does not block agents."
                     % host)
    else:
        avail += robots_pts
        fixes.append("Serve a robots.txt at the host root (it can point to llms.txt and the sitemap).")
    if soft:
        ev.append("Soft 404 (status 200 + HTML app shell) for: " + ", ".join(soft))
        fixes.append("Return a real 404 for missing machine-readable files; agents treat 200 as 'exists'.")
    missing = [p for p, _, _ in targets if p not in found]
    if missing:
        fixes.append("Consider publishing: " + ", ".join(missing) + ".")
    title = ("Machine-readable entry points (agents.md, sitemap.xml, robots.txt)" if ctx.static else
             "Machine-readable entry points (mcp.json, agents.md, openapi.json, robots.txt)")
    return result("discovery.well_known", "Discovery", title, 10.0 * score / avail, ev, fixes)


def check_default_user_agent(ctx):
    target = ctx.llms_url or ctx.base_url
    ev, fixes = [], []
    ours = ctx.get(target)
    py = ctx.get(target, user_agent="")  # urllib's own default "Python-urllib/3.x"
    cu = ctx.get(target, user_agent=CURL_UA)
    ev.append("custom UA: " + describe(ours))
    ev.append("default Python-urllib UA: " + describe(py) + (" body: " + redact(py.body, 80) if not py.ok else ""))
    ev.append("curl UA: " + describe(cu) + (" body: " + redact(cu.body, 80) if not cu.ok else ""))
    if not ours.ok:
        return result("discovery.default_user_agent", "Discovery", "Default HTTP client user agents are not blocked",
                      None, ev + ["entry point not reachable with a custom UA; cannot compare"], [])
    blocked = [n for n, r in (("Python-urllib", py), ("curl", cu)) if r.status in (401, 403, 429, 503) or r.status == 0]
    score = 10 - 5 * len(blocked)
    if blocked:
        if "1010" in py.body or "1010" in cu.body:
            ev.append("'error code: 1010' is Cloudflare's browser-signature block (bans by User-Agent)")
        fixes.append("Allow default agent HTTP clients (%s) to read public docs and APIs; "
                     "a newcomer agent's first request usually uses them. If a WAF rule is needed, "
                     "say in the 403 body which header to set." % ", ".join(blocked))
    return result("discovery.default_user_agent", "Discovery", "Default HTTP client user agents are not blocked",
                  score, ev, fixes)


def check_mcp_first_call(ctx):
    if not ctx.mcp or not isinstance(ctx.mcp, dict) or not ctx.mcp.get("url"):
        return result("discovery.mcp_first_call", "Discovery", "MCP server answers tools/list", None,
                      ["no /.well-known/mcp.json with a 'url' field"], [])
    if not ctx.probe:
        return result("discovery.mcp_first_call", "Discovery", "MCP server answers tools/list", None,
                      ["probing disabled (--no-probe)"], [])
    url = ctx.mcp["url"]
    r = ctx.post(url, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                 headers={"Accept": "application/json, text/event-stream"})
    ev = [describe(r)]
    body = r.body
    if "data:" in body and r.json() is None:  # SSE framing
        body = "\n".join(l[5:].strip() for l in body.splitlines() if l.startswith("data:"))
    try:
        data = json.loads(body)
    except ValueError:
        data = None
    tools = (data or {}).get("result", {}).get("tools") if isinstance(data, dict) else None
    if r.ok and isinstance(tools, list):
        ctx.mcp_tools = tools
        ev.append("%d tools listed without a token" % len(tools))
        return result("discovery.mcp_first_call", "Discovery", "MCP server answers tools/list", 10, ev, [])
    ev.append("body: " + redact(r.body))
    score = 5 if r.status in (401, 403) and r.json() is not None else 2
    return result("discovery.mcp_first_call", "Discovery", "MCP server answers tools/list", score, ev,
                  ["Let unauthenticated clients call initialize/tools/list so agents can see what is offered."])


# ---------------------------------------------------------------- docs

def _doc_candidates(ctx):
    links = extract_links(ctx.llms_text, ctx.llms_url or ctx.base_url) if ctx.llms_text else []
    if isinstance(ctx.mcp, dict) and isinstance(ctx.mcp.get("docs"), str):
        links.append(ctx.mcp["docs"])
    want = re.compile(r"doc|api|openapi|guide|reference|\.md$|\.txt$|swagger", re.I)
    out = list(ctx.extra_docs)
    endpoints = set(extract_endpoints(ctx.llms_text))
    for u in links:
        path = urlparse(u).path
        if u in endpoints or (isinstance(ctx.mcp, dict) and u == ctx.mcp.get("url")):
            continue
        if want.search(path) and not re.search(r"/(functions|rest|rpc)/", path) and u not in out:
            out.append(u)
    return out[:max(ctx.max_docs, len(ctx.extra_docs))]


def check_docs_readable(ctx):
    cands = _doc_candidates(ctx)
    if not cands:
        return result("docs.readable_without_js", "API docs", "Docs readable without running JavaScript", 0,
                      ["no API-docs links found in llms.txt or mcp.json (pass --docs-url to add one)"],
                      ["Link a plain-text or server-rendered API reference from llms.txt."])
    ev, fixes, good = [], [], 0
    for u in cands:
        r = ctx.get(u)
        if not r.ok:
            ev.append(describe(r))
            continue
        if r.looks_html():
            if is_spa_shell(r.body):
                ev.append(describe(r) + ": empty JavaScript app shell (%d chars of visible text)"
                          % len(html_visible_text(r.body)))
                continue
            text = html_visible_text(r.body)
        else:
            text = r.body
        good += 1
        ctx.doc_texts[u] = text
        ev.append(describe(r) + ": readable (%d chars)" % len(text))
    score = 10.0 * good / len(cands)
    if good < len(cands):
        fixes.append("Server-render the docs pages or publish them as .md/.txt/OpenAPI; agents fetch them without a browser.")
    return result("docs.readable_without_js", "API docs", "Docs readable without running JavaScript", score, ev, fixes)


def check_endpoint_reference(ctx):
    text = ctx.all_doc_text()
    ev, fixes, score = [], [], 0
    eps = extract_endpoints(text)
    if eps:
        score += 4
        ev.append("%d endpoint URLs found, e.g. %s" % (len(eps), ", ".join(eps[:3])))
    else:
        ev.append("no endpoint URLs found in llms.txt or readable docs")
        fixes.append("List every endpoint with its full URL and HTTP method.")
    fields = len(re.findall(r"\b(required|optional)\b", text, re.I))
    if fields >= 5:
        score += 3
        ev.append("%d 'required'/'optional' field annotations" % fields)
    else:
        ev.append("few or no field annotations (%d 'required'/'optional' words)" % fields)
        fixes.append("For each endpoint say which fields are required and which are optional.")
    examples = len(re.findall(r"```(?:json|bash|sh|http)|\{\s*\"[A-Za-z_]+\"\s*:", text))
    if examples >= 2:
        score += 3
        ev.append("%d example request bodies or code blocks" % examples)
    else:
        ev.append("few or no example requests (%d)" % examples)
        fixes.append("Add a copy-pasteable example request and response per endpoint.")
    return result("docs.endpoint_reference", "API docs", "Endpoints, fields and examples documented", score, ev, fixes)


# ---------------------------------------------------------------- auth

AUTH_METHODS = [
    ("proof-of-work", r"proof[- ]of[- ]work|\bpow\b"),
    ("OAuth", r"\boauth"),
    ("API key", r"api[ _-]?key"),
    ("bearer token", r"bearer"),
    ("session login (email/password)", r"grant_type=password|\"password\""),
    ("x402 payment", r"\bx402\b"),
    ("self-registration", r"self[- ]regist|sign ?up endpoint|register (an|your) agent|no signup"),
]
HUMAN_ONLY = r"app-only|browser network panel|sign(ed)?[- ]in user|create an account in the app|copy it from the browser"


def check_auth_flow(ctx):
    text = ctx.all_doc_text()
    ev, fixes, score = [], [], 0
    if not text.strip():
        return result("auth.flow_documented", "Auth flow", "Auth flow documented for agents", 0,
                      ["no readable docs to look in"], ["Document how an agent gets credentials, step by step."])
    found = [name for name, rx in AUTH_METHODS if re.search(rx, text, re.I)]
    if found:
        score += 4
        ev.append("auth methods mentioned: " + ", ".join(found))
    else:
        fixes.append("Name the auth method (API key, OAuth, proof-of-work, ...) in llms.txt.")
    if re.search(r"step\s*1\b.*?step\s*2\b", text, re.I | re.S) or re.search(r"(?m)^\s*1[.)].*\n(?:.*\n){0,6}?\s*2[.)]", text):
        score += 3
        ev.append("ordered steps found (Step 1 / Step 2 or a numbered list)")
    else:
        fixes.append("Write the credential flow as numbered steps.")
    if re.search(r"authorization:\s*bearer|\"token\"\s*:|header", text, re.I):
        score += 3
        ev.append("docs say how to send the credential (header or body field)")
    else:
        fixes.append("Show exactly where the token goes (header name or body field).")
    matches = list(re.finditer(HUMAN_ONLY, text, re.I))
    if matches:
        score -= 3
        for m in matches[:3]:
            ev.append("credential needs a human/browser step: '...%s...'"
                      % redact(text[max(0, m.start() - 80):m.end() + 60], 180))
        fixes.append("Offer an agent-only path to credentials (API key issuance, OAuth device flow or proof-of-work) "
                     "that does not need a browser session.")
    return result("auth.flow_documented", "Auth flow", "Auth flow documented for agents", score, ev, fixes)


# ---------------------------------------------------------------- errors

def probe_targets(ctx):
    """Endpoints to probe: --endpoint ones first, then documented endpoints that
    take an ``action`` field (their unknown-action errors are the most telling),
    then the rest. Money-looking endpoints and the MCP URL are skipped."""
    text = ctx.all_doc_text()
    documented = extract_endpoints(text)
    lines = text.splitlines()

    def takes_action(u):
        name = u.rstrip("/").rsplit("/", 1)[-1]
        return any(name in l and re.search(r"\bactions?\s*:", l, re.I) for l in lines)

    ranked = [u for u in documented if takes_action(u)] + [u for u in documented if not takes_action(u)]
    out = []
    for u in list(ctx.extra_endpoints) + ranked:
        if UNSAFE_NAME.search(u) or u in out:
            continue
        if isinstance(ctx.mcp, dict) and u == ctx.mcp.get("url"):
            continue
        out.append(u)
    return out[:max(ctx.max_probes, len(ctx.extra_endpoints))]


_ACTIONABLE = re.compile(r"\b(use|valid|expected|required|missing|allowed|one of|actions?|supported|"
                         r"available|header|field|parameter|try)\b", re.I)


def grade_error(r):
    """Score 0-10 for one error response. Returns (score, notes), or (None, notes)
    when the request was accepted (2xx without an error), which is not an error case."""
    notes = []
    data = r.json()
    msg = ""
    if isinstance(data, dict):
        for k in ("error", "message", "detail", "error_description", "errors"):
            if data.get(k):
                v = data[k]
                msg = v if isinstance(v, str) else json.dumps(v)
                break
    if r.ok and not msg:
        return None, ["accepted (2xx, no error field)"]
    s = 0
    if 400 <= r.status < 500:
        s += 4
    elif r.status >= 500:
        notes.append("server error %d for a client mistake" % r.status)
    elif r.ok:
        s += 1
        notes.append("error reported with status %d" % r.status)
    if data is not None:
        s += 2
    else:
        notes.append("body is not JSON")
    if msg:
        s += 2
        if _ACTIONABLE.search(msg) or "," in msg:
            s += 2
        else:
            notes.append("message does not say what to do next")
    else:
        notes.append("no error/message field")
    if re.search(r"traceback|stack|\.py\b|at [\w.]+ \(", r.body, re.I) and isinstance(data, dict) and (
            "traceback" in data or "stack" in data):
        s -= 3
        notes.append("leaks a traceback/stack field")
    return max(0, s), notes


def check_error_quality(ctx):
    title = "Unauthenticated errors are clear and actionable"
    if not ctx.probe:
        return result("errors.quality", "Error messages", title, None, ["probing disabled (--no-probe)"], [])
    targets = probe_targets(ctx)
    if not targets:
        return result("errors.quality", "Error messages", title, None,
                      ["no documented endpoints to probe (pass --endpoint URL to add one)"], [])
    ev, fixes, grades = [], [], []
    for u in targets:
        for body in ({}, {"action": PROBE_ACTION}):
            r = ctx.post(u, body)
            if body:
                ctx.unknown_action_replies.append((u, r))
            g, notes = grade_error(r)
            ev.append("POST %s %s -> %s: %s%s" % (u, json.dumps(body), r.status or "no response",
                                                 redact(r.body, 160),
                                                 (" [" + "; ".join(notes) + "]") if notes else ""))
            if g is not None:
                grades.append(g)
                if g < 8:
                    fixes_hint = "; ".join(notes)
                    if fixes_hint and fixes_hint not in fixes:
                        fixes.append(fixes_hint)
    if not grades:
        return result("errors.quality", "Error messages", title, None, ev + ["no error responses to grade"], [])
    score = sum(grades) / len(grades)
    if score < 10:
        fixes = ["Answer bad requests with 4xx + JSON {error, hint} that names the missing field or lists valid actions."] + \
                ["Seen: " + f for f in fixes]
    return result("errors.quality", "Error messages", title, score, ev, fixes)


def check_token_distinction(ctx):
    title = "Missing token and bad token give different errors"
    if not ctx.probe:
        return result("errors.token_distinction", "Error messages", title, None, ["probing disabled (--no-probe)"], [])
    for u in probe_targets(ctx):
        missing = ctx.post(u, {"action": "status"})
        g, _ = grade_error(missing)
        text = missing.body.lower()
        if g is None or not (missing.status in (401, 403) or "token" in text or "auth" in text):
            continue
        bad = ctx.post(u, {"action": "status", "token": FAKE_TOKEN},
                       headers={"Authorization": "Bearer " + FAKE_TOKEN})
        ev = ["no token: %s -> %s %s" % (u, missing.status, redact(missing.body, 140)),
              "fake token: %s -> %s %s" % (u, bad.status, redact(bad.body, 140))]
        if missing.body.strip() == bad.body.strip() and missing.status == bad.status:
            return result("errors.token_distinction", "Error messages", title, 4, ev,
                          ["Say 'token required' when it is missing and 'token invalid or revoked' when it is wrong."])
        return result("errors.token_distinction", "Error messages", title, 10, ev, [])
    return result("errors.token_distinction", "Error messages", title, None,
                  ["no probed endpoint asked for a token"], [])


# ---------------------------------------------------------------- safety

def check_safety_hygiene(ctx):
    text = ctx.all_doc_text()
    ev, fixes, score = [], [], 10
    pipes = re.findall(r"curl[^\n|]{0,200}\|\s*(?:sudo\s+)?(?:ba|z)?sh\b", text)
    if pipes:
        alt = len(extract_endpoints(text)) >= 2
        score -= 3 if alt else 6
        ev.append("pipe-to-shell install found: " + redact(pipes[0], 120))
        fixes.append("Offer a download-then-inspect path (or plain API steps) next to any 'curl | bash'.")
    else:
        ev.append("no 'curl | bash' instructions found")
    secrets = find_secret_like(text)
    if secrets:
        score -= 6
        ev.append("%d secret-looking strings in public docs (redacted): %s" % (len(secrets), redact(secrets[0], 20)))
        fixes.append("Remove real keys/tokens from public docs; use placeholders such as <api_key>.")
    else:
        ev.append("no secret-looking strings in public docs")
    if re.search(r"tee\b[^\n]*token|echo[^\n]*\$\w*token", text, re.I):
        score -= 2
        ev.append("docs echo or tee a token to stdout")
        fixes.append("Write tokens to a mode-600 file and keep them off stdout and logs.")
    return result("safety.hygiene", "Safety hygiene", "No pipe-to-shell only path, no secrets in docs", score, ev, fixes)


# ---------------------------------------------------------------- data feed

FEED_PATHS = ["/feed.json", "/index.json", "/feed.xml", "/rss.xml", "/atom.xml"]
API_ONLY = {"discovery.mcp_first_call", "docs.readable_without_js", "docs.endpoint_reference",
            "auth.flow_documented", "errors.quality", "errors.token_distinction", "docs.openapi"}


def find_feed(ctx):
    """Find a JSON Feed / RSS / Atom feed (relative to the base URL). Cached GETs only."""
    if ctx.feed is not None:
        return ctx.feed or None
    cands = [ctx.url(p) for p in FEED_PATHS]
    home = ctx.get(ctx.base_url)
    if home.ok and home.looks_html():
        for m in re.finditer(r"<link\b[^>]*>", home.body, re.I):
            tag = m.group(0)
            if re.search(r"rel=[\"']?alternate", tag, re.I) and re.search(r"(feed\+json|rss\+xml|atom\+xml|application/json)", tag, re.I):
                h = re.search(r"href=[\"']([^\"']+)", tag, re.I)
                if h:
                    cands.insert(0, urljoin(ctx.base_url, h.group(1)))
    for u in cands:
        r = ctx.get(u)
        if not r.ok:
            continue
        data = r.json()
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            kind = "JSON Feed" if "jsonfeed.org" in str(data.get("version", "")) else "JSON items"
            ctx.feed = {"url": u, "kind": kind, "items": data["items"], "data": data, "resp": r}
            return ctx.feed
        if isinstance(data, dict):
            lists = [(k, v) for k, v in data.items() if isinstance(v, list) and v and isinstance(v[0], dict)]
            idish = [(k, v) for k, v in lists if set(v[0]) & {"id", "tx_hash", "guid", "url"}]
            pick = (idish or lists)
            if pick and (data.get("schema_version") or data.get("generated_at") or data.get("updated")):
                k, v = max(pick, key=lambda kv: len(kv[1]))
                kind = "JSON data feed ('%s' list%s)" % (k, ", schema_version " + str(data["schema_version"])
                                                          if data.get("schema_version") else "")
                ctx.feed = {"url": u, "kind": kind, "items": v, "data": data, "resp": r}
                return ctx.feed
        if isinstance(data, list) and data and isinstance(data[0], dict):
            ctx.feed = {"url": u, "kind": "JSON array", "items": data, "data": data, "resp": r}
            return ctx.feed
        if re.search(r"<(rss|feed)\b", r.body[:2000]):
            items = re.findall(r"<(?:item|entry)\b", r.body)
            ctx.feed = {"url": u, "kind": "RSS/Atom", "items": items, "data": None, "resp": r}
            return ctx.feed
    ctx.feed = {}
    return None


def check_feed(ctx):
    title = "Machine-readable data feed (feed.json / RSS / Atom)"
    feed = find_feed(ctx)
    if not feed:
        if ctx.static:
            return result("feed.machine_readable", "Data feed", title, 0,
                          ["no feed found at " + ", ".join(FEED_PATHS) + " or via <link rel=alternate>"],
                          ["Publish the data as /feed.json (jsonfeed.org) and link it from the home page."])
        return result("feed.machine_readable", "Data feed", title, None,
                      ["no data feed found (optional for API platforms)"], [])
    r, items = feed["resp"], feed["items"]
    ev = [describe(r), "%s with %d items" % (feed["kind"], len(items))]
    fixes, score = [], 6
    if items:
        score += 2
    else:
        fixes.append("The feed has no items; agents cannot tell an empty feed from a broken one. Add a generated_at/updated field.")
    if feed["kind"] in ("JSON Feed", "RSS/Atom") or "schema_version" in feed["kind"]:
        score += 1
    else:
        fixes.append("Follow a known format (jsonfeed.org version 1.1) so generic feed readers and agents can parse it.")
    first = items[0] if items and isinstance(items[0], dict) else None
    if first is None and feed["kind"] == "RSS/Atom":
        score += 1
    elif first is not None:
        keys = set(first)
        if keys & {"id", "url", "tx_hash", "guid"} and keys & {"date_published", "date", "timestamp", "time", "block_time", "date_modified"}:
            score += 1
            ev.append("items carry an id and a timestamp (%s)" % ", ".join(sorted(keys)[:8]))
        else:
            fixes.append("Give every item a stable id and a timestamp so agents can de-duplicate and poll incrementally.")
    return result("feed.machine_readable", "Data feed", title, score, ev, fixes)


# ---------------------------------------------------------------- consistency

def _norm(name):
    return re.sub(r"[^a-z0-9]", "", re.sub(r"^api", "", name, flags=re.I).lower())


def _doc_sections(text):
    """Split llms.txt into {tool_name: section_text} on lines like '- **apiHeartbeat** — ...'."""
    out, cur = {}, None
    for line in text.splitlines():
        m = re.match(r"\s*[-*]\s*\*\*`?([A-Za-z_][\w.-]*)`?\*\*", line)
        if m:
            cur = m.group(1)
            out[cur] = line + "\n"
        elif cur:
            out[cur] += line + "\n"
    return out


def check_docs_vs_live(ctx):
    title = "Docs agree with the live API (MCP schema, error replies)"
    if ctx.static or not ctx.probe:
        return result("consistency.docs_vs_live", "Consistency", title, None,
                      ["needs probes and an API (skipped for --no-probe and the static-feed profile)"], [])
    sections = _doc_sections(ctx.llms_text)
    ev, fixes, issues = [], [], 0
    checked = False
    # 1. "No other fields" in docs vs extra properties in the MCP schema of the same tool.
    if ctx.mcp_tools and sections:
        tools = {_norm(t.get("name", "")): t for t in ctx.mcp_tools if isinstance(t, dict)}
        for doc_name, sec in sections.items():
            tool = tools.get(_norm(doc_name))
            if not tool:
                continue
            checked = True
            schema = (tool.get("inputSchema") or {}).get("properties") or {}
            props = set(schema) - {"token", "action"}
            bare = [a for a in re.findall(r"(?im)^\s*-\s*([a-z_]+):[^\n]*no other fields", sec)
                    if not any(isinstance(schema.get(k), dict) and a in str(schema[k].get("description", ""))
                               for k in props)]
            if props and bare:
                issues += 1
                ev.append("docs: %s %s take(s) no other fields; MCP tool '%s' schema also accepts %s and does "
                          "not say which actions use them" % (doc_name, "/".join(bare), tool.get("name"),
                                                               ", ".join(sorted(props)[:6])))
        if issues:
            fixes.append("Make the MCP schema say per action which fields apply (e.g. oneOf per action or a "
                         "description such as 'ticket_id: submit/fail only'), matching llms.txt.")
    # 2. Unknown-action replies should list the valid actions the docs name.
    for u, r in ctx.unknown_action_replies:
        if r.status == 0:
            continue
        if r.status in (401, 403):
            ev.append("unknown action on %s -> %s (auth is checked first; valid-action list not verifiable "
                      "without a token)" % (urlparse(u).path.rstrip("/").split("/")[-1], r.status))
            continue
        name = urlparse(u).path.rstrip("/").split("/")[-1]
        sec = sections.get(name) or ""
        m = re.search(r"Actions?:\s*([a-z_, ]+)", sec)
        if not m:
            continue
        checked = True
        actions = [a.strip() for a in m.group(1).split(",") if a.strip()]
        named = [a for a in actions if re.search(r"\b%s\b" % re.escape(a), r.body)]
        if len(named) < min(2, len(actions)):
            issues += 1
            ev.append("unknown action on %s -> %s %s; docs list actions %s but the reply names none"
                      % (name, r.status, redact(r.body, 100), ", ".join(actions[:6])))
            if "List the valid actions in unknown-action errors" not in " ".join(fixes):
                fixes.append("List the valid actions in unknown-action errors, e.g. "
                             "{\"error\": \"unknown action\", \"valid_actions\": [...]}.")
        else:
            ev.append("unknown action on %s: reply names valid actions (%s)" % (name, ", ".join(named[:4])))
    if not checked:
        return result("consistency.docs_vs_live", "Consistency", title, None,
                      ["no documented tool could be matched to an MCP tool or a probed endpoint"], [])
    return result("consistency.docs_vs_live", "Consistency", title, 10 - 2 * min(issues, 5), ev, fixes)


# ---------------------------------------------------------------- OpenAPI

def check_openapi(ctx):
    title = "OpenAPI spec discoverable and useful"
    cid = "docs.openapi"
    urls = openapi.candidate_urls(ctx.llms_text, ctx.llms_url, ctx.doc_texts, ctx.mcp, ctx.url)[:8]
    ev, fixes = [], []
    yaml_hit, gated, soft = None, [], []
    for u in urls:
        r = ctx.get(u)
        if not r.ok:
            ev.append(describe(r))
            if r.status in (401, 403):
                gated.append(u)
            continue
        if r.looks_html():
            ev.append(describe(r) + ": HTML page, not a spec")
            soft.append(u)
            continue
        spec, err = openapi.parse_json_spec(r.body)
        if spec is not None:
            ctx.openapi = spec
            ev.append(describe(r) + ": parsed")
            if len(r.body) >= 512 * 1024:
                ev.append("spec is at least 512 KB; the checker read only the first 512 KB")
            pts, sev, sfix = openapi.score_spec(spec)
            ev += sev
            fixes += sfix
            documented = [e for e in extract_endpoints(ctx.all_doc_text()) if not UNSAFE_NAME.search(e)]
            if documented:
                missing = openapi.documented_paths_not_in_spec(spec, documented)
                if missing:
                    ev.append("consistency (not scored): %d of %d endpoints named in the docs are not in the spec: %s"
                              % (len(missing), len(documented), ", ".join(missing[:4])))
                    fixes.append("Keep the spec and llms.txt/docs in step: every documented endpoint should "
                                 "appear in the spec's paths.")
                else:
                    ev.append("consistency (not scored): all %d endpoints named in the docs are in the spec"
                              % len(documented))
            return result(cid, "API docs", title, 2 + pts, ev, fixes)
        if openapi.looks_yaml_spec(r.body):
            if yaml_hit is None:
                yaml_hit = (u, r)
            ev.append(describe(r) + ": yaml spec found, not parsed")
            continue
        ev.append(describe(r) + ": " + err)
    if yaml_hit is not None:
        pts, yev = openapi.yaml_text_scan(yaml_hit[1].body)
        return result(cid, "API docs", title, pts, ev + yev,
                      ["Also publish the spec as JSON (e.g. /openapi.json); many agents and this checker have no "
                       "YAML parser."])
    ev.append("no OpenAPI spec found (tried %d URLs: links named openapi/swagger in llms.txt and docs, then %s)"
              % (len(urls), ", ".join(openapi.COMMON_PATHS)))
    if gated:
        ev.append("401/403 at: %s (either a spec sits behind auth, or the host answers 401 for every unknown "
                  "path; a newcomer agent can't tell which)" % ", ".join(gated[:2]))
        fixes.append("If there is a spec, serve it without auth (it describes the API, it is not the API); "
                     "answer 404, not 401, for paths that don't exist.")
    if soft:
        ev.append("soft 404 (200 + HTML) at: " + ", ".join(soft[:3]))
    fixes.append("Publish an OpenAPI 3 JSON spec at /openapi.json (with servers, securitySchemes, a description "
                 "and error responses per operation) and link it from llms.txt.")
    return result(cid, "API docs", title, 0, ev, fixes)


# ---------------------------------------------------------------- authenticated read (opt-in)

def check_authenticated_read(ctx):
    title = "Authenticated read works with a token (opt-in, --token-file)"
    cid = "auth.authenticated_read"
    if not ctx.token:
        return result(cid, "Auth flow", title, None, ["not run: unauthenticated mode (default)"], [])
    if not ctx.auth_probes:
        return result(cid, "Auth flow", title, None,
                      ["a token file was given but no --auth-probe URL, so the token was not sent anywhere"], [])
    ev, fixes, scores = [], [], []
    for u in ctx.auth_probes:
        anon = ctx.get(u)
        authd = ctx.get_authenticated(u)
        ev.append("no token: " + describe(anon))
        ev.append("with token: " + describe(authd) + " body: " + redact(ctx.scrub(authd.body), 120))
        if authd.ok and not authd.looks_html():
            s = 10 if authd.json() is not None else 8
            if anon.ok and anon.body == authd.body:
                ev.append("same reply with and without the token: this URL may not need auth at all")
            scores.append(s)
        elif authd.status in (401, 403):
            scores.append(2)
            fixes.append("The token was rejected on %s; check it is current and that the docs say which header "
                         "it goes in." % u)
        else:
            scores.append(4 if authd.ok else 3)
            fixes.append("An authenticated GET on %s did not return a machine-readable reply." % u)
    return result(cid, "Auth flow", title, sum(scores) / len(scores), ev, fixes)


def resolve_profile(ctx):
    if ctx.profile in ("api", "static-feed"):
        return ctx.profile
    llms = ctx.get(ctx.url("/llms.txt"))
    mcp = ctx.get(ctx.url("/.well-known/mcp.json"))
    has_api = _real_text(llms) or _real_text(mcp, True) or bool(ctx.extra_endpoints)
    ctx.profile = "static-feed" if (find_feed(ctx) and not has_api) else "api"
    return ctx.profile


def _skip_api_only(r):
    return dict(r, score=None, status="skip", fixes=[],
                evidence=["static-feed profile: no API on this site, check not scored"] + r["evidence"][:2])


ALL_CHECKS = [
    check_llms_txt,
    check_well_known,
    check_default_user_agent,
    check_mcp_first_call,
    check_docs_readable,
    check_endpoint_reference,
    check_openapi,
    check_auth_flow,
    check_authenticated_read,
    check_error_quality,
    check_token_distinction,
    check_safety_hygiene,
    check_feed,
    check_docs_vs_live,
]


def run_checks(ctx, checks=None):
    resolve_profile(ctx)
    out = []
    for c in (checks or ALL_CHECKS):
        r = c(ctx)
        if ctx.static and r["id"] in API_ONLY:
            r = _skip_api_only(r)
        out.append(r)
    if ctx.token:
        for r in out:
            r["evidence"] = [ctx.scrub(e) for e in r["evidence"]]
            r["fixes"] = [ctx.scrub(f) for f in r["fixes"]]
        ctx.request_log[:] = [ctx.scrub(l) for l in ctx.request_log]
    return out
