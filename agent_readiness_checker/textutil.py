"""Pure text helpers: link extraction, HTML-to-text, redaction. No network."""

import html
import re
from urllib.parse import urljoin, urlparse

_MD_LINK = re.compile(r"\[([^\]]*)\]\((https?://[^)\s]+|/[^)\s]*)\)")
_BARE_URL = re.compile(r"https?://[^\s<>\"'`)\]]+")
_TEMPLATE = re.compile(r"(https?://[^\s<>\"'`)]+?)/?<name>")
_BOLD_NAME = re.compile(r"^\s*[-*]\s+\*\*([A-Za-z_][\w.-]*)\*\*", re.M)


def _clean(url):
    return url.rstrip(".,;:`*")


def extract_links(text, base_url):
    """Absolute URLs mentioned in a Markdown/plain-text document, in order, unique."""
    seen, out = set(), []
    for m in _MD_LINK.finditer(text):
        u = _clean(urljoin(base_url, m.group(2)))
        if u not in seen:
            seen.add(u)
            out.append(u)
    for m in _BARE_URL.finditer(text):
        u = _clean(m.group(0))
        if "<" in u or "{" in u:
            continue
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def extract_endpoints(text):
    """API endpoint URLs a newcomer could call.

    Two forms are recognised: absolute URLs whose path looks like an API
    (``/functions/``, ``/api/``, ``/v1/`` ...), and a template line such as
    ``POST JSON to https://host/functions/<name>`` followed by a bullet list of
    ``**name**`` entries.
    """
    out = []
    tmpl = _TEMPLATE.search(text)
    if tmpl:
        base = tmpl.group(1).rstrip("/")
        for name in _BOLD_NAME.findall(text[tmpl.end():]):
            out.append(base + "/" + name)
    for u in extract_links(text, "http://invalid/"):
        path = urlparse(u).path
        if re.search(r"/(functions|api|rest|graphql|rpc)(/|$)|/v\d+/", path):
            out.append(u.split("?")[0].split("#")[0])
    seen, uniq = set(), []
    for u in out:
        if u not in seen:
            seen.add(u)
            uniq.append(u)
    # Drop bare prefixes such as ".../functions/v1/" when longer endpoints extend them.
    return [u for u in uniq if not (u.endswith("/") and any(o != u and o.startswith(u) for o in uniq))]


_SCRIPT_STYLE = re.compile(r"<(script|style|noscript|template)\b.*?</\1\s*>", re.S | re.I)
_HEAD = re.compile(r"<head\b.*?</head\s*>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")


def html_visible_text(doc):
    """Text a non-JS client would see in an HTML page (head, scripts, styles removed)."""
    doc = _HEAD.sub(" ", doc)
    doc = _SCRIPT_STYLE.sub(" ", doc)
    doc = _TAG.sub(" ", doc)
    return re.sub(r"\s+", " ", html.unescape(doc)).strip()


def is_spa_shell(doc):
    """True for an HTML page that is an empty JS mount point (e.g. <div id="root">)."""
    visible = html_visible_text(doc)
    has_mount = re.search(r"<div[^>]+id=[\"'](root|app|__next)[\"']", doc, re.I) is not None
    has_script = "<script" in doc.lower()
    return len(visible) < 200 and (has_mount or has_script)


_SECRETS = [
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}"),  # JWT
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]
_LONG_HEX = re.compile(r"\b(0x)?[a-fA-F0-9]{64}\b")


def find_secret_like(text):
    """Return secret-looking substrings (JWTs, sk- keys, GitHub tokens, private keys)."""
    hits = []
    for rx in _SECRETS:
        hits.extend(m.group(0) for m in rx.finditer(text))
    return hits


def redact(text, limit=300):
    """Shorten and mask anything secret-shaped before it goes into a report."""
    if text is None:
        return ""
    for rx in _SECRETS:
        text = rx.sub("[REDACTED]", text)
    text = _LONG_HEX.sub(lambda m: m.group(0) if m.group(1) else "[REDACTED-HEX64]", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[:limit] + "..."
