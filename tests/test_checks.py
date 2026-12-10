import io
import json
import os
import tempfile
import unittest

from agent_readiness_checker import checks
from agent_readiness_checker.checks import Context, grade_error, run_checks
from agent_readiness_checker.cli import main
from agent_readiness_checker.http import Response
from agent_readiness_checker.report import build_report, grade, to_json, to_markdown
from tests.fakes import bad_site, good_site


def by_id(results):
    return {r["id"]: r for r in results}


class GoodSiteTests(unittest.TestCase):
    def setUp(self):
        self.fetcher = good_site()
        self.ctx = Context("https://good.example", self.fetcher)
        self.results = by_id(run_checks(self.ctx))

    def test_discovery_passes(self):
        self.assertEqual(self.results["discovery.llms_txt"]["score"], 10)
        self.assertEqual(self.results["discovery.well_known"]["score"], 10)
        self.assertEqual(self.results["discovery.default_user_agent"]["score"], 10)
        self.assertEqual(self.results["discovery.mcp_first_call"]["score"], 10)

    def test_docs_and_auth(self):
        self.assertEqual(self.results["docs.readable_without_js"]["score"], 10)
        self.assertEqual(self.results["docs.endpoint_reference"]["score"], 10)
        self.assertEqual(self.results["auth.flow_documented"]["score"], 10)

    def test_errors_graded_and_tokens_distinguished(self):
        self.assertGreaterEqual(self.results["errors.quality"]["score"], 8)
        self.assertEqual(self.results["errors.token_distinction"]["score"], 10)

    def test_money_endpoints_never_probed(self):
        posted = [c[1] for c in self.fetcher.calls if c[0] == "POST"]
        self.assertTrue(posted)
        self.assertNotIn("https://good.example/api/pay", posted)

    def test_probe_bodies_are_harmless(self):
        for method, url, body, headers, ua in self.fetcher.calls:
            if method != "POST" or url.endswith("/mcp"):
                continue
            self.assertLessEqual(set(body), {"action", "token"})
            self.assertIn(body.get("action", checks.PROBE_ACTION), (checks.PROBE_ACTION, "status"))
            if "token" in body:
                self.assertEqual(body["token"], checks.FAKE_TOKEN)

    def test_report_score_and_rendering(self):
        report = build_report("https://good.example", list(self.results.values()), self.ctx.request_log)
        self.assertGreaterEqual(report["score"], 90)
        self.assertEqual(report["grade"], "A")
        md = to_markdown(report)
        self.assertIn("Score: %d/100" % report["score"], md)
        self.assertEqual(json.loads(to_json(report))["target"], "https://good.example")


class BadSiteTests(unittest.TestCase):
    def setUp(self):
        self.ctx = Context("https://bad.example", bad_site())
        self.results = by_id(run_checks(self.ctx))

    def test_soft_404_and_robots(self):
        r = self.results["discovery.well_known"]
        self.assertEqual(r["score"], 0)
        self.assertTrue(any("Soft 404" in e for e in r["evidence"]))
        self.assertTrue(any("disallows everything" in e for e in r["evidence"]))

    def test_default_ua_block_detected(self):
        r = self.results["discovery.default_user_agent"]
        self.assertEqual(r["score"], 5)
        self.assertTrue(any("1010" in e for e in r["evidence"]))

    def test_spa_docs_fail(self):
        self.assertEqual(self.results["docs.readable_without_js"]["score"], 0)

    def test_human_only_auth_penalised(self):
        r = self.results["auth.flow_documented"]
        self.assertLess(r["score"], 4)
        self.assertTrue(any("browser" in e for e in r["evidence"]))

    def test_safety_flags_pipe_and_secret_without_leaking_it(self):
        r = self.results["safety.hygiene"]
        self.assertLess(r["score"], 4)
        blob = json.dumps(r)
        self.assertNotIn("eyJhbGciOiJIUzI1NiJ9.eyJzdWIi", blob)

    def test_mcp_skipped(self):
        self.assertIsNone(self.results["discovery.mcp_first_call"]["score"])
        self.assertEqual(self.results["discovery.mcp_first_call"]["status"], "skip")

    def test_low_total(self):
        report = build_report("https://bad.example", list(self.results.values()))
        self.assertLess(report["score"], 40)
        self.assertEqual(report["grade"], "F")


class GradeErrorTests(unittest.TestCase):
    def test_actionable_json_4xx_scores_full(self):
        r = Response("u", 400, {"Content-Type": "application/json"},
                     '{"error":"unknown action. Use: list, register"}')
        self.assertEqual(grade_error(r)[0], 10)

    def test_plain_500_scores_zero(self):
        self.assertEqual(grade_error(Response("u", 500, {}, "oops"))[0], 0)

    def test_traceback_penalised(self):
        r = Response("u", 401, {}, '{"message":"No auth header","traceback":"File x.py"}')
        self.assertLess(grade_error(r)[0], 8)

    def test_success_is_not_graded(self):
        self.assertIsNone(grade_error(Response("u", 200, {}, '{"ok":true}'))[0])

    def test_grade_letters(self):
        self.assertEqual([grade(s) for s in (90, 75, 60, 45, 10)], list("ABCDF"))


class CliTests(unittest.TestCase):
    def test_cli_writes_reports(self):
        with tempfile.TemporaryDirectory() as d:
            out = io.StringIO()
            rc = main(["https://good.example", "--out-dir", d, "--format", "json"],
                      fetcher=good_site(), stdout=out)
            self.assertEqual(rc, 0)
            files = sorted(os.listdir(d))
            self.assertEqual(len(files), 3)
            self.assertTrue(files[0].endswith("-good.example.html"))
            self.assertTrue(files[1].endswith("-good.example.json"))
            self.assertTrue(files[2].endswith("-good.example.md"))
            self.assertIn('"score"', out.getvalue())

    def test_no_probe_sends_no_posts(self):
        f = good_site()
        main(["https://good.example", "--no-probe"], fetcher=f, stdout=io.StringIO())
        self.assertFalse([c for c in f.calls if c[0] == "POST"])

    def test_extra_endpoint_and_docs_url(self):
        f = bad_site()
        f.routes[("POST", "https://bad.example/extra")] = (400, "application/json",
                                                          {"error": "unknown action. Use: list, invoke"})
        out = io.StringIO()
        main(["https://bad.example", "--endpoint", "https://bad.example/extra",
              "--docs-url", "https://bad.example/api-docs", "--format", "json"], fetcher=f, stdout=out)
        rep = json.loads(out.getvalue())
        q = [c for c in rep["checks"] if c["id"] == "errors.quality"][0]
        self.assertTrue(any("https://bad.example/extra" in e for e in q["evidence"]))


if __name__ == "__main__":
    unittest.main()
