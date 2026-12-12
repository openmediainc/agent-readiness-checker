import json
import os

from agent_readiness_checker.http import Response

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


def fixture(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


class FakeFetcher:
    """Routes (method, url) to canned responses. `routes` values are either a
    Response-args tuple (status, content_type, body) or a callable taking
    (method, url, body, headers, user_agent)."""

    def __init__(self, routes, block_default_ua=False):
        self.routes = routes
        self.block_default_ua = block_default_ua
        self.calls = []

    def request(self, method, url, body=None, headers=None, user_agent=None):
        self.calls.append((method, url, body, headers or {}, user_agent))
        if self.block_default_ua and user_agent == "":
            return Response(url, 403, {"Content-Type": "text/plain"}, "error code: 1010", method=method)
        route = self.routes.get((method, url)) or self.routes.get(("*", url))
        if route is None:
            return Response(url, 404, {"Content-Type": "text/plain"}, "Not Found", method=method)
        if callable(route):
            route = route(method, url, body, headers or {}, user_agent)
        status, ctype, text = route
        if not isinstance(text, str):
            text = json.dumps(text)
        return Response(url, status, {"Content-Type": ctype}, text, method=method, request_body=body)

    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def post(self, url, body, **kw):
        return self.request("POST", url, body=body, **kw)


def good_site():
    def tasks(method, url, body, headers, ua):
        body = body or {}
        if "Authorization" in headers or body.get("token"):
            return (401, "application/json", {"error": "Invalid or revoked token"})
        return (401, "application/json", {"error": "Missing token. Send header Authorization: Bearer <api_key>"})

    def notes(method, url, body, headers, ua):
        return (400, "application/json", {"error": "title required"})

    def mcp(method, url, body, headers, ua):
        return (200, "application/json", {"jsonrpc": "2.0", "id": 1, "result": {"tools": [{"name": "a"}, {"name": "b"}]}})

    return FakeFetcher({
        ("GET", "https://good.example/llms.txt"): (200, "text/plain", fixture("good_llms.txt")),
        ("GET", "https://good.example/.well-known/mcp.json"): (200, "application/json",
                                                               {"url": "https://good.example/mcp", "docs": "https://good.example/docs/api.md"}),
        ("GET", "https://good.example/agents.md"): (200, "text/markdown", "# Agents\nSee llms.txt"),
        ("GET", "https://good.example/openapi.json"): (200, "application/json", fixture("good_openapi.json")),
        ("GET", "https://good.example/robots.txt"): (200, "text/plain", "User-agent: *\nAllow: /\n"),
        ("GET", "https://good.example/docs/api.md"): (200, "text/markdown", fixture("good_api.md")),
        ("POST", "https://good.example/mcp"): mcp,
        ("POST", "https://good.example/api/tasks"): tasks,
        ("POST", "https://good.example/api/notes"): notes,
        ("POST", "https://good.example/api/register"): notes,
    })


def bad_site():
    shell = fixture("spa_shell.html")

    def anything(method, url, body, headers, ua):
        return (500, "text/html", "<html>Internal Server Error</html>")

    routes = {("GET", "https://bad.example/llms.txt"): (200, "text/plain", fixture("bad_llms.txt"))}
    for p in ("/.well-known/llms.txt", "/.well-known/mcp.json", "/agents.md", "/openapi.json", "/api-docs"):
        routes[("GET", "https://bad.example" + p)] = (200, "text/html", shell)
    routes[("GET", "https://bad.example/robots.txt")] = (200, "text/plain", "User-agent: *\nDisallow: /\n")
    routes[("POST", "https://bad.example/functions/doThing")] = anything
    return FakeFetcher(routes, block_default_ua=True)
