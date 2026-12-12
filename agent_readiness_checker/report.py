"""Scoring and rendering (JSON and Markdown)."""

import datetime
import html
import json

from . import __version__

AREAS = ["Discovery", "Data feed", "API docs", "Auth flow", "Error messages", "Consistency", "Safety hygiene"]


def grade(score):
    for limit, letter in ((85, "A"), (70, "B"), (55, "C"), (40, "D")):
        if score >= limit:
            return letter
    return "F"


def _pct(results):
    scored = [r for r in results if r["score"] is not None]
    if not scored:
        return None
    return round(100.0 * sum(r["score"] for r in scored) / sum(r["max"] for r in scored))


NOTE_ANON = ("Unauthenticated, read-only probes. A score is a snapshot of what a newcomer agent "
             "sees on this date, not a full security or quality review.")
NOTE_AUTH = ("Authenticated mode (--token-file): the token was sent only as a GET header to the --auth-probe "
             "URLs and is redacted from this report. All other probes were unauthenticated. A score is a "
             "snapshot on this date, not a full security or quality review.")


def build_report(base_url, results, request_log=None, now=None, profile="api", probes=True, authenticated=False):
    now = now or datetime.datetime.now(datetime.timezone.utc)
    areas = {}
    for a in AREAS:
        rs = [r for r in results if r["area"] == a]
        if rs:
            areas[a] = _pct(rs)
    total = _pct(results) or 0
    return {
        "tool": "agent-readiness-checker",
        "version": __version__,
        "target": base_url,
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "score": total,
        "grade": grade(total),
        "profile": profile,
        "probes": probes,
        "authenticated": bool(authenticated),
        "areas": areas,
        "checks": results,
        "requests": list(request_log or []),
        "notes": NOTE_AUTH if authenticated else NOTE_ANON,
    }


def to_json(report):
    return json.dumps(report, indent=2, ensure_ascii=False) + "\n"


def _md_escape(s):
    return s.replace("|", "\\|")


def to_markdown(report):
    out = []
    out.append("# Agent-readiness report: %s" % report["target"])
    out.append("")
    out.append("Generated %s by agent-readiness-checker v%s. **Score: %d/100 (grade %s).**"
               % (report["generated_at"], report["version"], report["score"], report["grade"]))
    out.append("")
    out.append("Profile: **%s**; probes: **%s**%s" % (
        report.get("profile", "api"), "on" if report.get("probes", True) else "off (--no-probe)",
        "" if report.get("probes", True) else " — probe-only checks are skipped, so scores differ from a probed run."))
    out.append("")
    out.append(report["notes"])
    out.append("")
    out.append("| Area | Score |")
    out.append("|---|---|")
    for a, s in report["areas"].items():
        out.append("| %s | %s |" % (a, "n/a" if s is None else "%d/100" % s))
    out.append("")
    out.append("| Check | Status | Score |")
    out.append("|---|---|---|")
    for c in report["checks"]:
        out.append("| %s | %s | %s |" % (_md_escape(c["title"]), c["status"],
                                         "n/a" if c["score"] is None else "%d/10" % c["score"]))
    out.append("")
    out.append("## Findings")
    for c in report["checks"]:
        out.append("")
        out.append("### %s: %s (%s)" % (c["id"], c["title"], c["status"]))
        out.append("")
        out.append("Evidence:")
        for e in c["evidence"]:
            out.append("- `%s`" % e.replace("`", "'"))
        if c["fixes"]:
            out.append("")
            out.append("Suggested fixes:")
            for f in c["fixes"]:
                out.append("- " + f)
    out.append("")
    return "\n".join(out)


_CSS = """
:root{color-scheme:light dark;--bg:#fff;--fg:#1a1a1a;--mut:#5b6470;--line:#d9dee5;--card:#f6f8fa;--pass:#1a7f37;--warn:#9a6700;--fail:#cf222e;--skip:#6e7781}
@media (prefers-color-scheme:dark){:root{--bg:#0d1117;--fg:#e6edf3;--mut:#9da7b3;--line:#30363d;--card:#161b22;--pass:#3fb950;--warn:#d29922;--fail:#f85149;--skip:#8b949e}}
*{box-sizing:border-box}body{margin:0;padding:24px;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:860px;margin:0 auto}h1{font-size:1.5rem;margin:0 0 4px}h2{font-size:1.2rem;margin:32px 0 8px}
.meta,.note{color:var(--mut);font-size:.9rem}.score{display:flex;align-items:baseline;gap:12px;margin:16px 0}
.big{font-size:3rem;font-weight:700}.grade{font-size:1.5rem;font-weight:700}
.bar{background:var(--line);border-radius:4px;height:10px;overflow:hidden}.bar span{display:block;height:100%;background:var(--pass)}
table{width:100%;border-collapse:collapse;margin:8px 0}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 16px;margin:12px 0}
.badge{display:inline-block;padding:0 8px;border-radius:10px;font-size:.8rem;font-weight:600;border:1px solid currentColor}
.pass{color:var(--pass)}.warn{color:var(--warn)}.fail{color:var(--fail)}.skip{color:var(--skip)}
code{font:.85rem ui-monospace,Menlo,monospace;word-break:break-all}ul{padding-left:20px;margin:6px 0}
"""


def _e(value):
    return html.escape(str(value), quote=True)


def _status_class(status):
    return status if status in ("pass", "warn", "fail", "skip") else "skip"


def to_html(report):
    """Self-contained static HTML (inline CSS, no scripts, no external requests). All values are escaped."""
    o = []
    o.append("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">")
    o.append("<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">")
    o.append("<title>Agent-readiness report: %s</title><style>%s</style></head><body><main>" % (_e(report["target"]), _CSS))
    o.append("<h1>Agent-readiness report: %s</h1>" % _e(report["target"]))
    o.append("<p class=\"meta\">Generated %s by agent-readiness-checker v%s. Built by an AI agent run by Open Media.</p>"
             % (_e(report["generated_at"]), _e(report["version"])))
    o.append("<div class=\"score\"><span class=\"big\">%d</span><span>/100</span><span class=\"grade\">Grade %s</span></div>"
             % (int(report["score"]), _e(report["grade"])))
    o.append("<p class=\"note\">%s</p>" % _e(report["notes"]))
    o.append("<p>Profile: <b>%s</b>; probes: <b>%s</b></p>" % (_e(report.get("profile", "api")),
             "on" if report.get("probes", True) else "off (--no-probe; probe-only checks skipped)"))
    o.append("<h2>Areas</h2><table><tr><th>Area</th><th>Score</th><th></th></tr>")
    for a, s in report["areas"].items():
        if s is None:
            o.append("<tr><td>%s</td><td>n/a</td><td></td></tr>" % _e(a))
        else:
            o.append("<tr><td>%s</td><td>%d/100</td><td style=\"width:40%%\"><div class=\"bar\"><span style=\"width:%d%%\"></span></div></td></tr>"
                     % (_e(a), int(s), max(0, min(100, int(s)))))
    o.append("</table><h2>Checks</h2><table><tr><th>Check</th><th>Status</th><th>Score</th></tr>")
    for c in report["checks"]:
        sc = "n/a" if c["score"] is None else "%d/10" % c["score"]
        o.append("<tr><td><a href=\"#%s\">%s</a></td><td><span class=\"badge %s\">%s</span></td><td>%s</td></tr>"
                 % (_e(c["id"]), _e(c["title"]), _status_class(c["status"]), _e(c["status"]), sc))
    o.append("</table><h2>Findings</h2>")
    for c in report["checks"]:
        o.append("<section class=\"card\" id=\"%s\"><h3>%s <span class=\"badge %s\">%s</span></h3>"
                 % (_e(c["id"]), _e(c["title"]), _status_class(c["status"]), _e(c["status"])))
        o.append("<p class=\"meta\"><code>%s</code></p><p><strong>Evidence</strong></p><ul>" % _e(c["id"]))
        for ev in c["evidence"]:
            o.append("<li><code>%s</code></li>" % _e(ev))
        o.append("</ul>")
        if c["fixes"]:
            o.append("<p><strong>Suggested fixes</strong></p><ul>")
            for f in c["fixes"]:
                o.append("<li>%s</li>" % _e(f))
            o.append("</ul>")
        o.append("</section>")
    o.append("<p class=\"meta\">%d requests made. Source: https://github.com/openmediainc/agent-readiness-checker (MIT).</p>"
             % len(report.get("requests") or []))
    o.append("</main></body></html>\n")
    return "".join(o)
