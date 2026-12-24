"""Verify the shared web shell and restrict static access to public assets."""
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen

from rescue import api


class WebAssets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        http = api.ThreadingHTTPServer(("127.0.0.1", 0), api.Handler)
        cls.base = f"http://127.0.0.1:{http.server_port}"
        threading.Thread(target=http.serve_forever, daemon=True).start()
        cls.addClassCleanup(http.server_close)
        cls.addClassCleanup(http.shutdown)

    def test_both_views_link_to_public_assets(self):
        for path in ["/", "/chat"]:
            with self.subTest(path=path), urlopen(self.base + path, timeout=5) as response:
                html = response.read().decode()
                self.assertIn('href="/styles.css"', html)
                self.assertIn('src="/app.js"', html)
        for path, mime in [("/styles.css", "text/css"), ("/app.js", "text/javascript")]:
            with self.subTest(path=path), urlopen(self.base + path, timeout=5) as response:
                self.assertEqual(response.headers.get_content_type(), mime)
                self.assertTrue(response.read())

    def test_internal_files_are_not_public(self):
        for path in ["/.env", "/config/brands.json", "/../server.py", "/.private/key"]:
            with self.subTest(path=path), self.assertRaises(HTTPError) as error:
                urlopen(self.base + path, timeout=5)
            self.assertEqual(error.exception.code, 404)
