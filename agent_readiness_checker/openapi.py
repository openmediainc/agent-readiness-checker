"""OpenAPI discovery and parsing (stdlib only).

JSON specs are parsed and scored. A YAML spec is detected by its first keys and
reported as "yaml spec found, not parsed" (no YAML parser in the stdlib); only a
plain text scan for ``servers:`` and ``securitySchemes:`` is done on it.
"""

import json
import re
from urllib.parse import urlparse

from .textutil import extract_links

COMMON_PATHS = ["/openapi.json", "/.well-known/openapi.json", "/api-docs/openapi.json"]
METHODS = ("get", "put", "post", "delete", "patch", "options", "head", "trace")
_SPEC_LINK = re.compile(r"openapi|swagger", re.I)
_SPEC_EXT = re.compile(r"\.(json|ya?ml)$", re.I)
_YAML_HEAD = re.compile(r"(?m)^\s*[\"']?(openapi|swagger)[\"']?\s*:\s*[\"']?[23]\.")


def candidate_urls(llms_text, llms_url, doc_texts, mcp, base_url_fn):
    """Spec URLs to try: links named like a spec in llms.txt, docs and mcp.json, then common paths."""
    out = []
    texts = [(llms_text, llms_url)] + [(t, u) for u, t in (doc_texts or {}).items()]
    for text, where in texts:
        if not text:
            continue
        for u in extract_links(text, where or ""):
            path = urlparse(u).path
            if _SPEC_LINK.search(path) and (_SPEC_EXT.search(path) or "openapi" in path.lower()):
                if u not in out:
                    out.append(u)
    if isinstance(mcp, dict):
        for v in mcp.values():
            if isinstance(v, str) and v.startswith("http") and _SPEC_LINK.search(urlparse(v).path) and v not in out:
                out.append(v)
    for p in COMMON_PATHS:
        u = base_url_fn(p)
        if u not in out:
            out.append(u)
    return out


def looks_yaml_spec(text):
    head = (text or "").lstrip()[:2000]
    return not head.startswith(("{", "<")) and _YAML_HEAD.search(head) is not None


def parse_json_spec(text):
    """Return (spec_dict, error). spec_dict is None when the text is not an OpenAPI/Swagger JSON object."""
    try:
        data = json.loads(text)
    except (ValueError, TypeError) as e:
        return None, "not valid JSON (%s)" % str(e)[:80]
    if not isinstance(data, dict):
        return None, "JSON but not an object"
    if "openapi" not in data and "swagger" not in data:
        return None, "JSON but no 'openapi' or 'swagger' version field"
    return data, None


def operations(spec):
    """(path, method, operation) for every operation in the spec."""
    out = []
    paths = spec.get("paths")
    if not isinstance(paths, dict):
        return out
    for path, item in paths.items():
        if not isinstance(item, dict):
            continue
        for m in METHODS:
            op = item.get(m)
            if isinstance(op, dict):
                out.append((path, m, op))
    return out


def _has_error_response(op):
    resp = op.get("responses")
    if not isinstance(resp, dict):
        return False
    return any(str(k).lower() == "default" or str(k)[:1] in ("4", "5") for k in resp)


def score_spec(spec):
    """Score a parsed spec out of 8 (the other 2 points are for being present and parsing).

    servers 2, securitySchemes 2, operations with a description/summary 2, operations
    with a 4xx/5xx/default response 2. Returns (points, evidence, fixes)."""
    ev, fixes, pts = [], [], 0
    version = spec.get("openapi") or spec.get("swagger")
    ev.append("version: %s %s" % ("openapi" if "openapi" in spec else "swagger", str(version)[:20]))
    servers = spec.get("servers")
    server_urls = [s.get("url") for s in servers if isinstance(s, dict) and s.get("url")] if isinstance(servers, list) else []
    if server_urls or spec.get("host"):
        pts += 2
        ev.append("servers: " + ", ".join((server_urls or [str(spec.get("host"))])[:3]))
    else:
        ev.append("no servers (OpenAPI 3) or host (Swagger 2) field")
        fixes.append("Add a 'servers' list with the absolute API base URL so agents know where to send calls.")
    comps = spec.get("components") if isinstance(spec.get("components"), dict) else {}
    schemes = comps.get("securitySchemes") or spec.get("securityDefinitions")
    if isinstance(schemes, dict) and schemes:
        pts += 2
        kinds = ["%s (%s)" % (k, (v or {}).get("type", "?") if isinstance(v, dict) else "?") for k, v in schemes.items()]
        ev.append("securitySchemes: " + ", ".join(kinds[:4]))
    else:
        ev.append("no securitySchemes / securityDefinitions")
        fixes.append("Declare the auth method in components.securitySchemes (e.g. bearer) and reference it "
                     "with 'security', so agents learn where the token goes.")
    ops = operations(spec)
    if not ops:
        ev.append("no operations under 'paths'")
        fixes.append("List the API operations under 'paths'.")
        return pts, ev, fixes
    described = [o for o in ops if (o[2].get("description") or o[2].get("summary"))]
    with_err = [o for o in ops if _has_error_response(o[2])]
    pts += 2.0 * len(described) / len(ops) + 2.0 * len(with_err) / len(ops)
    ev.append("%d operations; %d with a description or summary; %d document an error response (4xx/5xx/default)"
              % (len(ops), len(described), len(with_err)))
    missing_desc = ["%s %s" % (m.upper(), p) for p, m, o in ops if o not in [d[2] for d in described]]
    if missing_desc:
        ev.append("no description: " + ", ".join(missing_desc[:5]) + (" ..." if len(missing_desc) > 5 else ""))
        fixes.append("Give every operation a summary or description saying what it does and when to use it.")
    if len(with_err) < len(ops):
        fixes.append("Document error responses (401, 400/422, 404, 429 or 'default') with an error schema, so "
                     "agents can recover without guessing.")
    return pts, ev, fixes


def yaml_text_scan(text):
    """Cheap, honest signals from an unparsed YAML spec. Returns (points out of 4, evidence)."""
    ev = ["yaml spec found, not parsed (stdlib has no YAML parser); text scan only"]
    pts = 2
    if re.search(r"(?m)^servers\s*:|^host\s*:", text):
        pts += 1
        ev.append("text scan: a top-level 'servers:'/'host:' key is present")
    if re.search(r"(?m)^\s+securitySchemes\s*:|^securityDefinitions\s*:", text):
        pts += 1
        ev.append("text scan: 'securitySchemes'/'securityDefinitions' is present")
    return pts, ev


def documented_paths_not_in_spec(spec, endpoint_urls):
    """Documented endpoint URLs whose path does not appear in the spec's paths (light consistency check)."""
    paths = spec.get("paths") if isinstance(spec.get("paths"), dict) else {}
    prefix = ""
    servers = spec.get("servers")
    if isinstance(servers, list) and servers and isinstance(servers[0], dict):
        prefix = urlparse(str(servers[0].get("url", ""))).path.rstrip("/")
    pats = []
    for sp in paths:
        for full in (sp, prefix + sp):
            rx = re.escape(full.rstrip("/"))
            rx = re.sub(r"\\\{[^/]*?\\\}", "[^/]+", rx)  # {id} -> one path segment
            pats.append(re.compile("^" + rx + "$"))
    out = []
    for u in endpoint_urls:
        p = urlparse(u).path.rstrip("/")
        if p and not any(rx.match(p) for rx in pats):
            out.append(u)
    return out
