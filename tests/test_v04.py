"""v0.4: OpenAPI discovery/parsing and opt-in authenticated mode (--token-file). No network."""

import io
import json
import os
import stat
import tempfile
import unittest
from contextlib import redirect_stderr

from agent_readiness_checker import openapi
from agent_readiness_checker.checks import Context, check_openapi, run_checks
from agent_readiness_checker.cli import main

from .fakes import FakeFetcher, bad_site, fixture, good_site

TOKEN = "arcTEST_s3cr3t-Tok3n_d41d8cd98f00b204e9800998ecf8427e"


def by_id(results):
    return {r["id"]: r for r in results}


class OpenAPIParsingTests(unittest.TestCase):
    def test_good_spec_scores_full(self):
        rs = by_id(run_checks(Context("https://good.example", good_site())))
        r = rs["docs.openapi"]
        self.assertEqual(r["score"], 10, r["evidence"])
        joined = " ".join(r["evidence"])
        self.assertIn("securitySchemes: bearer (http)", joined)
        self.assertIn("all 3 endpoints named in the docs are in the spec", joined)

    def test_thin_spec_findings(self):
        f = FakeFetcher({("GET", "https://thin.example/openapi.json"): (200, "application/json",
                                                                         fixture("thin_openapi.json"))})
        r = check_openapi(Context("https://thin.example", f))
        # present 2 + parses... no servers, no securitySchemes, 1 of 2 described, no error responses
        self.assertEqual(r["score"], 3)
        joined = " ".join(r["evidence"]) + " ".join(r["fixes"])
        self.assertIn("no servers", joined)
        self.assertIn("no securitySchemes", joined)
        self.assertIn("no description: GET /items", joined)
        self.assertIn("error responses", joined)

    def test_missing_spec_is_a_finding_not_a_crash(self):
        r = check_openapi(Context("https://none.example", FakeFetcher({})))
        self.assertEqual(r["score"], 0)
        self.assertEqual(r["status"], "fail")
        self.assertIn("no OpenAPI spec found", " ".join(r["evidence"]))
        self.assertTrue(any("/openapi.json" in f for f in r["fixes"]))

    def test_soft_404_and_auth_gated_spec(self):
        f = FakeFetcher({
            ("GET", "https://g.example/openapi.json"): (200, "text/html", fixture("spa_shell.html")),
            ("GET", "https://g.example/.well-known/openapi.json"): (401, "application/json", {"error": "auth"}),
        })
        r = check_openapi(Context("https://g.example", f))
        self.assertEqual(r["score"], 0)
        joined = " ".join(r["evidence"])
        self.assertIn("HTML page, not a spec", joined)
        self.assertIn("401/403 at:", joined)

    def test_invalid_json_does_not_crash(self):
        f = FakeFetcher({("GET", "https://j.example/openapi.json"): (200, "application/json", "{not json")})
        r = check_openapi(Context("https://j.example", f))
        self.assertEqual(r["score"], 0)
        self.assertIn("not valid JSON", " ".join(r["evidence"]))

    def test_yaml_spec_found_not_parsed(self):
        llms = "# Y\n\n- [OpenAPI](https://yaml.example/docs/openapi.yaml)\n"
        f = FakeFetcher({
            ("GET", "https://yaml.example/llms.txt"): (200, "text/plain", llms),
            ("GET", "https://yaml.example/docs/openapi.yaml"): (200, "application/yaml", fixture("openapi.yaml")),
        })
        rs = by_id(run_checks(Context("https://yaml.example", f, probe=False)))
        r = rs["docs.openapi"]
        self.assertIn("yaml spec found, not parsed", " ".join(r["evidence"]))
        self.assertEqual(r["score"], 4)
        self.assertIn("JSON", r["fixes"][0])

    def test_spec_link_in_llms_txt_is_tried_first(self):
        urls = openapi.candidate_urls("# T\n[spec](https://x.example/v1/swagger.json)\n[a](https://x.example/a)",
                                      "https://x.example/llms.txt", {}, None,
                                      lambda p: "https://x.example" + p)
        self.assertEqual(urls[0], "https://x.example/v1/swagger.json")
        self.assertIn("https://x.example/.well-known/openapi.json", urls)
        self.assertNotIn("https://x.example/a", urls)

    def test_swagger2_host_and_security_definitions(self):
        spec = {"swagger": "2.0", "host": "api.example", "securityDefinitions": {"k": {"type": "apiKey"}},
                "paths": {"/a": {"get": {"summary": "A", "responses": {"404": {"description": "nf"}}}}}}
        pts, ev, fixes = openapi.score_spec(spec)
        self.assertEqual(pts, 8)
        self.assertEqual(fixes, [])

    def test_documented_endpoint_missing_from_spec(self):
        spec = {"openapi": "3.0.0", "paths": {"/api/tasks": {}}}
        self.assertEqual(openapi.documented_paths_not_in_spec(
            spec, ["https://e.example/api/tasks", "https://e.example/api/notes"]), ["https://e.example/api/notes"])

    def test_skipped_on_static_feed_profile(self):
        feed = {"version": "https://jsonfeed.org/version/1.1", "items": [{"id": "1"}]}
        f = FakeFetcher({("GET", "https://s.example/feed.json"): (200, "application/json", feed)})
        rs = by_id(run_checks(Context("https://s.example", f)))
        self.assertIsNone(rs["docs.openapi"]["score"])


def _echo_site():
    """good_site plus an authenticated read endpoint that echoes the token back (worst case)."""
    f = good_site()

    def me(method, url, body, headers, ua):
        auth = headers.get("Authorization", "")
        if not auth:
            return (401, "application/json", {"error": "Missing token"})
        if auth == "Bearer " + TOKEN:
            return (200, "application/json", {"agent": "demo", "your_token": TOKEN, "html": "<%s>" % TOKEN})
        return (401, "application/json", {"error": "Invalid token " + auth})

    f.routes[("GET", "https://good.example/api/me")] = me
    return f


class TokenFileTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.token_path = os.path.join(self.dir, "token")
        with open(self.token_path, "w") as fh:
            fh.write(TOKEN + "\n")
        os.chmod(self.token_path, stat.S_IRUSR | stat.S_IWUSR)

    def _run(self, *extra, fetcher=None):
        out_dir = os.path.join(self.dir, "out")
        fetcher = fetcher or _echo_site()
        for fmt in ("md", "json", "html"):
            buf = io.StringIO()
            code = main(["https://good.example", "--format", fmt, "--out-dir", out_dir] + list(extra),
                        fetcher=fetcher, stdout=buf)
            self.assertEqual(code, 0)
            yield fmt, buf.getvalue()
        for name in os.listdir(out_dir):
            with open(os.path.join(out_dir, name), encoding="utf-8") as fh:
                yield name, fh.read()

    def test_token_never_appears_in_any_output(self):
        outputs = list(self._run("--token-file", self.token_path, "--auth-probe", "https://good.example/api/me"))
        self.assertEqual(len(outputs), 6)  # 3 stdout formats + .md/.json/.html files
        for name, text in outputs:
            self.assertNotIn(TOKEN, text, name)
            self.assertNotIn(TOKEN[:24], text, name)
            self.assertNotIn(json.dumps(TOKEN)[1:-1], text, name)
        js = json.loads(dict(outputs)["json"])
        self.assertTrue(js["authenticated"])
        r = {c["id"]: c for c in js["checks"]}["auth.authenticated_read"]
        self.assertEqual(r["score"], 10)
        self.assertTrue(any("[token from --token-file sent; redacted]" in l for l in js["requests"]))

    def test_token_sent_only_to_auth_probe_urls(self):
        f = _echo_site()
        list(self._run("--token-file", self.token_path, "--auth-probe", "https://good.example/api/me", fetcher=f))
        for method, url, body, headers, ua in f.calls:
            sent = json.dumps([body, headers])
            if TOKEN in sent:
                self.assertEqual((method, url), ("GET", "https://good.example/api/me"))

    def test_rejected_token_reply_is_scrubbed(self):
        bad_path = os.path.join(self.dir, "bad")
        other = "zzOTHER-token-value-1234567890"
        with open(bad_path, "w") as fh:
            fh.write(other)
        os.chmod(bad_path, 0o600)
        outputs = list(self._run("--token-file", bad_path, "--auth-probe", "https://good.example/api/me"))
        for name, text in outputs:
            self.assertNotIn(other, text, name)
        js = json.loads(dict(outputs)["json"])
        self.assertEqual({c["id"]: c for c in js["checks"]}["auth.authenticated_read"]["score"], 2)

    def test_default_is_unauthenticated(self):
        f = _echo_site()
        buf = io.StringIO()
        main(["https://good.example", "--format", "json"], fetcher=f, stdout=buf)
        js = json.loads(buf.getvalue())
        self.assertFalse(js["authenticated"])
        self.assertIsNone({c["id"]: c for c in js["checks"]}["auth.authenticated_read"]["score"])
        self.assertFalse(any(("Authorization", "Bearer " + TOKEN) in h.items() for _, _, _, h, _ in f.calls))

    def test_bad_token_files_fail_without_echoing_contents(self):
        empty = os.path.join(self.dir, "empty")
        open(empty, "w").close()
        multi = os.path.join(self.dir, "multi")
        with open(multi, "w") as fh:
            fh.write("first-secret-line\nsecond-secret-line\n")
        for path in (empty, multi, os.path.join(self.dir, "missing")):
            err = io.StringIO()
            with redirect_stderr(err):
                code = main(["https://good.example", "--token-file", path], fetcher=good_site(), stdout=io.StringIO())
            self.assertEqual(code, 2)
            self.assertNotIn("secret-line", err.getvalue())

    def test_auth_probe_requires_https_and_token_file(self):
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(main(["https://good.example", "--auth-probe", "https://good.example/api/me"],
                                  fetcher=good_site(), stdout=io.StringIO()), 2)
            self.assertEqual(main(["https://good.example", "--token-file", self.token_path,
                                   "--auth-probe", "http://good.example/api/me"],
                                  fetcher=good_site(), stdout=io.StringIO()), 2)

    def test_bad_site_still_runs(self):
        rs = by_id(run_checks(Context("https://bad.example", bad_site())))
        self.assertEqual(rs["docs.openapi"]["score"], 0)


if __name__ == "__main__":
    unittest.main()
