import unittest
from bs4 import BeautifulSoup
from app.main import image_candidates_from_page, image_candidates_from_json

class ImageDiscoveryTests(unittest.TestCase):
    def test_discovers_metadata_json_css_and_img_sources(self):
        html = """<html><head>
        <meta property="og:image" content="/share/cover?id=4">
        <script type="application/ld+json">{"@type":"Article","image":{"url":"/json/photo"}}</script>
        <style>.hero{background-image:url('/css/background.webp')}</style>
        </head><body><div style="background:url('/inline/background')"></div>
        <img src="/ordinary.jpg" data-src="/lazy.jpg"></body></html>"""
        found = image_candidates_from_page(BeautifulSoup(html, "html.parser"), "https://example.com/page")
        urls = {item[0] for item in found}
        self.assertIn("https://example.com/share/cover?id=4", urls)
        self.assertIn("https://example.com/json/photo", urls)
        self.assertIn("https://example.com/css/background.webp", urls)
        self.assertIn("https://example.com/inline/background", urls)
        self.assertIn("https://example.com/ordinary.jpg", urls)
        self.assertIn("https://example.com/lazy.jpg", urls)

    def test_discovers_svg_and_custom_image_elements(self):
        html = '<amp-img src="/amp/hero"></amp-img><svg><image href="/vector/icon.svg"></image></svg>'
        found = image_candidates_from_page(BeautifulSoup(html, "html.parser"), "https://example.com/")
        urls = {item[0] for item in found}
        self.assertIn("https://example.com/amp/hero", urls)
        self.assertIn("https://example.com/vector/icon.svg", urls)

    def test_discovers_extensionless_urls_from_json_feed(self):
        found = image_candidates_from_json({"gallery": [{"image": "/media?id=123"}]}, "https://example.com/feed")
        self.assertEqual(found[0][0], "https://example.com/media?id=123")
        self.assertTrue(found[0][1].startswith("json:feed"))

    def test_deduplicates_urls(self):
        html = '<meta property="og:image" content="/same"><img src="/same">'
        found = image_candidates_from_page(BeautifulSoup(html, "html.parser"), "https://example.com/")
        self.assertEqual(len(found), 1)

if __name__ == "__main__":
    unittest.main()
