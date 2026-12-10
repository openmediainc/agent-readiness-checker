"""Command line: python -m agent_readiness_checker <base_url> [options]"""

import argparse
import os
import sys
from urllib.parse import urlparse

from . import DEFAULT_USER_AGENT, __version__
from .checks import Context, run_checks
from .http import Fetcher
from .report import build_report, to_html, to_json, to_markdown


def parse_args(argv):
    p = argparse.ArgumentParser(prog="arc", description="Audit a platform from a newcomer AI agent's point of view.")
    p.add_argument("base_url", help="site root, e.g. https://example.com")
    p.add_argument("--endpoint", action="append", default=[],
                   help="extra API endpoint URL to probe (repeatable); probed before documented ones")
    p.add_argument("--docs-url", action="append", default=[],
                   help="extra docs page to check (repeatable), e.g. docs hosted on another domain")
    p.add_argument("--no-probe", action="store_true", help="only fetch docs; send no POST requests")
    p.add_argument("--profile", choices=["auto", "api", "static-feed"], default="auto",
                   help="api = platform with an API; static-feed = static data site (skips API-only checks, "
                        "scores the feed); auto (default) picks static-feed when a feed exists and no "
                        "llms.txt/mcp.json does")
    p.add_argument("--max-probes", type=int, default=3, help="max endpoints to probe (default 3)")
    p.add_argument("--format", choices=["md", "json", "html", "both"], default="md",
                   help="stdout format (default md); html is one self-contained page; both = md + json")
    p.add_argument("--out-dir", help="write <date>-<host>.md, .json and .html into this directory")
    p.add_argument("--user-agent", default=DEFAULT_USER_AGENT, help="UA for normal requests")
    p.add_argument("--timeout", type=float, default=20.0)
    p.add_argument("--version", action="version", version="%(prog)s " + __version__)
    return p.parse_args(argv)


def main(argv=None, fetcher=None, stdout=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    stdout = stdout or sys.stdout
    base = args.base_url if "://" in args.base_url else "https://" + args.base_url
    fetcher = fetcher or Fetcher(user_agent=args.user_agent, timeout=args.timeout)
    ctx = Context(base, fetcher, endpoints=args.endpoint, probe=not args.no_probe, max_probes=args.max_probes,
                  docs=args.docs_url, profile=args.profile)
    results = run_checks(ctx)
    report = build_report(base, results, ctx.request_log, profile=ctx.profile, probes=ctx.probe)
    md, js, page = to_markdown(report), to_json(report), to_html(report)
    if args.out_dir:
        os.makedirs(args.out_dir, exist_ok=True)
        stem = "%s-%s" % (report["generated_at"][:10], urlparse(base).hostname)
        for ext, text in (("md", md), ("json", js), ("html", page)):
            with open(os.path.join(args.out_dir, stem + "." + ext), "w", encoding="utf-8") as f:
                f.write(text)
    if args.format in ("md", "both"):
        stdout.write(md)
    if args.format in ("json", "both"):
        stdout.write(js)
    if args.format == "html":
        stdout.write(page)
    return 0
