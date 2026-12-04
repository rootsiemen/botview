#!/usr/bin/env python3
"""BotView selftest: parser units + a full audit over canned responses."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import botview as bv

GOOD_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>A Great Page About Coffee Shops in Town</title>
<meta name="description" content="Find the best coffee shops in town with honest reviews, opening hours, prices and directions for every neighbourhood.">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="canonical" href="https://example.com/">
<link rel="icon" href="/favicon.ico">
<meta property="og:title" content="Coffee">
<meta property="og:description" content="Best coffee">
<meta property="og:image" content="https://example.com/og.png">
<script type="application/ld+json">{"@type": "WebSite", "name": "X"}</script>
</head>
<body>
<h1>Best coffee shops</h1>
<h2>Downtown</h2>
<p>Plenty of readable text about coffee, beans, brewing and cafes.</p>
<img src="/a.png" alt="A cafe">
</body>
</html>"""

BAD_HTML = """<html><head><title>Hi</title>
<meta name="robots" content="noindex">
</head><body><h1>One</h1><h1>Two</h1><img src="/x.png"></body></html>"""

LLMS = "# Site\n\n- [A](https://example.com/a)\n- [B](https://example.com/b)\n- [C](https://example.com/c)\n"
ROBOTS = "User-agent: *\nAllow: /\n"
SITEMAP = "<urlset><url><loc>https://example.com/</loc></url></urlset>"


def fake_fetch_factory(html):
    def fake(url, timeout=30):
        if url.endswith("/llms.txt"):
            return 200, LLMS
        if url.endswith("/llms-full.txt"):
            return 404, ""
        if url.endswith("/robots.txt"):
            return 200, ROBOTS
        if url.endswith("/sitemap.xml"):
            return 200, SITEMAP
        return 200, html
    return fake


class TestParser(unittest.TestCase):
    def test_good_page_fields(self):
        p = bv.PageParser()
        p.feed(GOOD_HTML)
        self.assertEqual(p.lang, "en")
        self.assertEqual(p.charset, "utf-8")
        self.assertTrue(p.viewport)
        self.assertEqual(len(p.h1), 1)
        self.assertEqual(p.h2_count, 1)
        self.assertEqual(p.img_total, 1)
        self.assertEqual(p.img_no_alt, 0)
        self.assertTrue(p.has_favicon)
        self.assertEqual(sorted(set(p.schema_types)), ["WebSite"])
        self.assertEqual(len(p.og), 3)

    def test_bad_page_fields(self):
        p = bv.PageParser()
        p.feed(BAD_HTML)
        self.assertEqual(len(p.h1), 2)
        self.assertEqual(p.img_no_alt, 1)
        self.assertIn("noindex", p.meta_robots)


class TestAudit(unittest.TestCase):
    def _run(self, html, headers):
        saved_fetch, saved_headers = bv.fetch, bv.fetch_headers
        bv.fetch = fake_fetch_factory(html)
        bv.fetch_headers = lambda url, timeout=30: headers
        try:
            return bv.audit("https://example.com")
        finally:
            bv.fetch, bv.fetch_headers = saved_fetch, saved_headers

    def test_good_site_scores_high(self):
        r = self._run(GOOD_HTML, {"content-encoding": "gzip",
                                  "strict-transport-security": "max-age=1"})
        self.assertEqual(r["max"], 100)
        self.assertGreaterEqual(r["score"], 90)
        names = [c["check"] for c in r["checks"]]
        self.assertEqual(len(names), 23)

    def test_bad_site_fails_specific_checks(self):
        r = self._run(BAD_HTML, {})
        by_name = {c["check"]: c["ok"] for c in r["checks"]}
        self.assertFalse(by_name["Exactly one H1"])
        self.assertFalse(by_name["No noindex"])
        self.assertFalse(by_name["Images have alt text"])
        self.assertFalse(by_name["Response compressed"])
        self.assertFalse(by_name["Security headers present"])
        self.assertFalse(by_name["Title length (10-60 chars)"])
        self.assertLess(r["score"], 60)


if __name__ == "__main__":
    unittest.main()
