import unittest

from agent_readiness_checker.textutil import (extract_endpoints, extract_links, find_secret_like,
                                              html_visible_text, is_spa_shell, redact)
from tests.fakes import fixture


class TextUtilTests(unittest.TestCase):
    def test_extract_links_markdown_and_bare(self):
        links = extract_links("see [docs](/docs.md) and https://x.example/a.", "https://x.example/")
        self.assertEqual(links, ["https://x.example/docs.md", "https://x.example/a"])

    def test_extract_endpoints_template_form(self):
        text = ("## Endpoints (POST JSON to https://h.example/functions/<name>)\n\n"
                "- **apiOne** — first\n- **apiTwo** — second\n")
        self.assertEqual(extract_endpoints(text),
                         ["https://h.example/functions/apiOne", "https://h.example/functions/apiTwo"])

    def test_extract_endpoints_drops_bare_prefix(self):
        text = "Host: https://a.example/functions/v1/ then https://a.example/functions/v1/claim"
        self.assertEqual(extract_endpoints(text), ["https://a.example/functions/v1/claim"])

    def test_spa_shell_detection(self):
        self.assertTrue(is_spa_shell(fixture("spa_shell.html")))
        page = "<html><body><h1>API</h1><p>" + "field docs " * 40 + "</p></body></html>"
        self.assertFalse(is_spa_shell(page))
        self.assertIn("API", html_visible_text(page))

    def test_secret_detection_and_redaction(self):
        jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmnop"
        self.assertEqual(find_secret_like("token " + jwt), [jwt])
        self.assertNotIn(jwt, redact("token " + jwt))
        hex64 = "a" * 64
        self.assertNotIn(hex64, redact("t=" + hex64))
        tx = "0x" + "b" * 64  # transaction hashes are public and kept
        self.assertIn(tx, redact(tx, limit=500))
        self.assertTrue(redact("x" * 500, limit=10).endswith("..."))


if __name__ == "__main__":
    unittest.main()
