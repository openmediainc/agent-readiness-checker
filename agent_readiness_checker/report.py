"""Scoring and rendering (JSON and Markdown)."""

import datetime
import json

from . import __version__

AREAS = ["Discovery", "API docs", "Auth flow", "Error messages", "Safety hygiene"]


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


def build_report(base_url, results, request_log=None, now=None):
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
        "areas": areas,
        "checks": results,
        "requests": list(request_log or []),
        "notes": "Unauthenticated, read-only probes. A score is a snapshot of what a newcomer agent "
                 "sees on this date, not a full security or quality review.",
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
