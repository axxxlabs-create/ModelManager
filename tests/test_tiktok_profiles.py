import unittest
from app.main import normalize_tiktok_profile

class TikTokProfileTests(unittest.TestCase):
    def test_handle(self):
        self.assertEqual(normalize_tiktok_profile("@creator.name"), ("https://www.tiktok.com/@creator.name", "creator.name"))
    def test_bare_username(self):
        self.assertEqual(normalize_tiktok_profile("creator_123")[1], "creator_123")
    def test_profile_url(self):
        self.assertEqual(normalize_tiktok_profile("https://www.tiktok.com/@creator"), ("https://www.tiktok.com/@creator", "creator"))
    def test_reject_video_url_as_profile(self):
        self.assertIsNone(normalize_tiktok_profile("https://www.tiktok.com/@creator/video/123"))
    def test_reject_other_host(self):
        self.assertIsNone(normalize_tiktok_profile("https://example.com/@creator"))
    def test_reject_short_link(self):
        self.assertIsNone(normalize_tiktok_profile("https://vm.tiktok.com/abc"))
    def test_reject_credentials(self):
        self.assertIsNone(normalize_tiktok_profile("https://user@www.tiktok.com/@creator"))

if __name__ == "__main__":
    unittest.main()
