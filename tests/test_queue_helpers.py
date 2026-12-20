import unittest
from app.main import extract_tiktok_video_urls

class TikTokHashtagExtractionTests(unittest.TestCase):
    def test_extracts_absolute_and_relative_video_urls(self):
        html = '''<a href="/@alice/video/123">one</a><script>"https://www.tiktok.com/@bob/video/456"</script>'''
        self.assertEqual(extract_tiktok_video_urls(html), [
            'https://www.tiktok.com/@bob/video/456',
            'https://www.tiktok.com/@alice/video/123',
        ])

    def test_deduplicates_and_limits_results(self):
        html = ''.join(f'<a href="/@user/video/{i}">x</a>' for i in range(10))
        self.assertEqual(len(extract_tiktok_video_urls(html, 3)), 3)

    def test_extracts_json_escaped_video_urls(self):
        html = r'\"https:\\u002F\\u002Fwww.tiktok.com\\u002F@maker\\u002Fvideo\\u002F789\"'
        self.assertEqual(extract_tiktok_video_urls(html), ['https://www.tiktok.com/@maker/video/789'])

    def test_ignores_non_video_links(self):
        self.assertEqual(extract_tiktok_video_urls('<a href="/@user">profile</a>'), [])

if __name__ == '__main__':
    unittest.main()
