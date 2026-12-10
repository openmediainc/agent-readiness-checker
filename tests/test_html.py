import io
import re
import unittest
from html.parser import HTMLParser

from agent_readiness_checker.checks import Context, run_checks
from agent_readiness_checker.cli import main
from agent_readiness_checker.report import build_report, to_html
from tests.fakes import bad_site, good_site


def report_for(site, base):
    ctx = Context(base, site)
    return build_report(base, run_checks(ctx), ctx.request_log)


class Collector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.attrs = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attrs.extend(attrs)


class HtmlReportTests(unittest.TestCase):
    def test_contains_score_grade_target_and_every_check(self):
        rep = report_for(good_site(), "https://good.example")
        page = to_html(rep)
        self.assertTrue(page.startswith("<!doctype html>"))
        self.assertIn("https://good.example", page)
        self.assertIn("Grade %s" % rep["grade"], page)
        self.assertIn(">%d<" % rep["score"], page)
        for c in rep["checks"]:
            self.assertIn('id="%s"' % c["id"], page)

    def test_self_contained_no_scripts_or_external_loads(self):
        page = to_html(report_for(bad_site(), "https://bad.example"))
        col = Collector()
        col.feed(page)
        self.assertNotIn("script", col.tags)
        self.assertNotIn("link", col.tags)
        self.assertNotIn("img", col.tags)
        self.assertNotIn("iframe", col.tags)
        for name, value in col.attrs:
            self.assertFalse(name in ("src", "srcset", "action"), name)
            if name == "href":
                self.assertTrue(value.startswith("#"), value)
        self.assertIsNone(re.search(r"@import|url\(", page))

    def test_escapes_untrusted_evidence(self):
        rep = report_for(good_site(), "https://good.example")
        evil = '<script>alert(1)</script><img src=x onerror=alert(1)> "q"'
        rep["checks"][0]["evidence"].append(evil)
        rep["checks"][0]["fixes"].append(evil)
        rep["checks"][0]["title"] = evil
        rep["target"] = evil
        page = to_html(rep)
        self.assertNotIn("<script>alert", page)
        self.assertNotIn("<img src=x", page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)

    def test_skipped_check_renders_na(self):
        rep = report_for(good_site(), "https://good.example")
        rep["checks"][0]["score"] = None
        rep["checks"][0]["status"] = "skip"
        self.assertIn("n/a", to_html(rep))

    def test_cli_format_html_to_stdout(self):
        out = io.StringIO()
        rc = main(["https://good.example", "--format", "html", "--no-probe"], fetcher=good_site(), stdout=out)
        self.assertEqual(rc, 0)
        self.assertTrue(out.getvalue().startswith("<!doctype html>"))
        self.assertNotIn("# Agent-readiness report", out.getvalue())

    def test_html_is_well_formed_enough(self):
        page = to_html(report_for(bad_site(), "https://bad.example"))
        col = Collector()
        col.feed(page)
        col.close()
        for tag in ("html", "head", "body", "main", "table", "h1"):
            self.assertIn(tag, col.tags)
        self.assertEqual(page.count("<section"), page.count("</section>"))
        self.assertEqual(page.count("<table"), page.count("</table>"))


if __name__ == "__main__":
    unittest.main()
