"""Tiny HTTP layer (stdlib only). Every check goes through a Fetcher so tests can
replace the network with fixtures."""

import json
import socket
import urllib.error
import urllib.request

from . import DEFAULT_USER_AGENT

MAX_BODY = 512 * 1024


class Response:
    def __init__(self, url, status, headers=None, body="", error=None, method="GET",
                 request_body=None):
        self.url = url
        self.status = status  # 0 means no HTTP response (DNS, timeout, TLS...)
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}
        self.body = body or ""
        self.error = error
        self.method = method
        self.request_body = request_body

    @property
    def content_type(self):
        return self.headers.get("content-type", "").split(";")[0].strip().lower()

    @property
    def ok(self):
        return 200 <= self.status < 300

    def json(self):
        try:
            return json.loads(self.body)
        except (ValueError, TypeError):
            return None

    def looks_html(self):
        head = self.body.lstrip()[:200].lower()
        return self.content_type == "text/html" or head.startswith("<!doctype html") or head.startswith("<html")


class Fetcher:
    """Real network fetcher. Read-only by intent: the checker only sends GETs and
    POSTs with empty or deliberately invalid bodies."""

    def __init__(self, user_agent=DEFAULT_USER_AGENT, timeout=20):
        self.user_agent = user_agent
        self.timeout = timeout

    def request(self, method, url, body=None, headers=None, user_agent=None):
        hdrs = {"Accept": "*/*"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            hdrs["Content-Type"] = "application/json"
        hdrs.update(headers or {})
        ua = self.user_agent if user_agent is None else user_agent
        if ua != "":  # "" means: let urllib send its own default UA
            hdrs["User-Agent"] = ua
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                text = r.read(MAX_BODY).decode("utf-8", "replace")
                return Response(url, r.status, dict(r.headers), text, method=method, request_body=body)
        except urllib.error.HTTPError as e:
            try:
                text = e.read(MAX_BODY).decode("utf-8", "replace")
            except Exception:  # pragma: no cover
                text = ""
            return Response(url, e.code, dict(e.headers or {}), text, method=method, request_body=body)
        except (urllib.error.URLError, socket.timeout, ConnectionError, OSError) as e:
            return Response(url, 0, {}, "", error=str(getattr(e, "reason", e)), method=method,
                            request_body=body)

    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def post(self, url, body, **kw):
        return self.request("POST", url, body=body, **kw)
