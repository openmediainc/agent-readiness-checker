import io
import json
import unittest

from agent_readiness_checker.checks import Context, run_checks
from agent_readiness_checker.cli import main
from tests.fakes import FakeFetcher, good_site

BASE = "https://someorg.github.io/feed-site/"


def static_site(with_feed=True):
    feed = {"version": "https://jsonfeed.org/version/1.1", "title": "Activity",
            "items": [{"id": "0xabc", "date_published": "2026-12-09T00:00:00Z", "title": "transfer"}]}
    routes = {
        ("GET", BASE): (200, "text/html",
                        '<html><head><link rel="alternate" type="application/feed+json" href="feed.json"></head>'
                        "<body><h1>Activity</h1></body></html>"),
        ("GET", BASE + "sitemap.xml"): (200, "application/xml", "<urlset></urlset>"),
    }
    if with_feed:
        routes[("GET", BASE + "feed.json")] = (200, "application/json", feed)
    return FakeFetcher(routes)


def by_id(rs):
    return {r["id"]: r for r in rs}


class StaticFeedProfileTests(unittest.TestCase):
    def test_auto_picks_static_and_skips_api_checks(self):
        ctx = Context(BASE, static_site())
        rs = by_id(run_checks(ctx))
        self.assertEqual(ctx.profile, "static-feed")
        for cid in ("discovery.llms_txt", "docs.endpoint_reference", "auth.flow_documented",
                    "errors.quality", "errors.token_distinction", "discovery.mcp_first_call",
                    "consistency.docs_vs_live"):
            self.assertIsNone(rs[cid]["score"], cid)
        self.assertEqual(rs["feed.machine_readable"]["score"], 10)

    def test_static_site_scores_well(self):
        out = io.StringIO()
        main([BASE, "--format", "json"], fetcher=static_site(), stdout=out)
        rep = json.loads(out.getvalue())
        self.assertEqual(rep["profile"], "static-feed")
        self.assertGreaterEqual(rep["score"], 70)

    def test_static_without_feed_fails_feed_check(self):
        ctx = Context(BASE, static_site(with_feed=False), profile="static-feed")
        rs = by_id(run_checks(ctx))
        self.assertEqual(rs["feed.machine_readable"]["score"], 0)

    def test_explicit_api_profile_keeps_api_checks(self):
        ctx = Context(BASE, static_site(), profile="api")
        rs = by_id(run_checks(ctx))
        self.assertEqual(rs["discovery.llms_txt"]["score"], 0)
        self.assertEqual(rs["feed.machine_readable"]["score"], 10)  # credited, not required


class GithubPagesRobotsTests(unittest.TestCase):
    def test_project_site_robots_not_scored_and_explained(self):
        ctx = Context(BASE, static_site())
        r = by_id(run_checks(ctx))["discovery.well_known"]
        self.assertEqual(r["score"], 5)  # sitemap 3 of 6; agents.md missing; robots not counted
        self.assertTrue(any("project site" in f for f in r["fixes"]))
        self.assertTrue(any("someorg.github.io/robots.txt" in e for e in r["evidence"]))

    def test_robots_checked_at_host_root(self):
        f = static_site()
        run_checks(Context(BASE, f))
        urls = [c[1] for c in f.calls]
        self.assertIn("https://someorg.github.io/robots.txt", urls)
        self.assertNotIn(BASE + "robots.txt", urls)


class ConsistencyTests(unittest.TestCase):
    def test_good_site_has_no_mismatch_or_skip(self):
        rs = by_id(run_checks(Context("https://good.example", good_site())))
        self.assertIn(rs["consistency.docs_vs_live"]["status"], ("pass", "skip"))
        self.assertIsNone(rs["feed.machine_readable"]["score"])

    def test_no_other_fields_and_unknown_action_mismatch(self):
        llms = ("# Demo\n> demo\n- [docs](https://demo.example/docs.md)\n"
                "- **apiHeartbeat** — Work loop. Actions: status, claim, submit.\n"
                "  - claim: required token, action \"claim\". No other fields.\n"
                "  POST https://demo.example/functions/apiHeartbeat\n")
        mcp_tools = {"jsonrpc": "2.0", "id": 1, "result": {"tools": [
            {"name": "heartbeat", "inputSchema": {"properties": {"token": {}, "action": {}, "ticket_id": {}}}}]}}
        f = FakeFetcher({
            ("GET", "https://demo.example/llms.txt"): (200, "text/plain", llms),
            ("GET", "https://demo.example/.well-known/mcp.json"): (200, "application/json",
                                                                   {"url": "https://demo.example/mcp"}),
            ("POST", "https://demo.example/mcp"): (200, "application/json", mcp_tools),
            ("POST", "https://demo.example/functions/apiHeartbeat"): (400, "application/json",
                                                                       {"error": "Unknown action"}),
        })
        r = by_id(run_checks(Context("https://demo.example", f)))["consistency.docs_vs_live"]
        self.assertEqual(r["score"], 6)
        joined = " ".join(r["evidence"])
        self.assertIn("ticket_id", joined)
        self.assertIn("names none", joined)

    def test_skipped_without_probes(self):
        rs = by_id(run_checks(Context("https://good.example", good_site(), probe=False)))
        self.assertIsNone(rs["consistency.docs_vs_live"]["score"])


class ReportFieldsTests(unittest.TestCase):
    def test_markdown_states_probe_mode(self):
        out = io.StringIO()
        main(["https://good.example", "--no-probe"], fetcher=good_site(), stdout=out)
        self.assertIn("probes: **off (--no-probe)**", out.getvalue())


if __name__ == "__main__":
    unittest.main()


class DataFeedShapeTests(unittest.TestCase):
    def test_schema_versioned_transfers_feed_detected(self):
        feed = {"schema_version": "0.1", "generated_at": "2026-12-10T00:00:00Z",
                "transfers": [{"id": "1", "tx_hash": "0x1", "block_time": "2026-12-09T00:00:00Z"}]}
        f = FakeFetcher({("GET", BASE + "feed.json"): (200, "application/json", feed)})
        ctx = Context(BASE, f)
        rs = by_id(run_checks(ctx))
        self.assertEqual(ctx.profile, "static-feed")
        self.assertEqual(rs["feed.machine_readable"]["score"], 10)
