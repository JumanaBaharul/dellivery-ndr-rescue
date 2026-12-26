"""Verify the shared web shell and restrict static access to public assets."""
import json
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from rescue import api, desk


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

    def test_outdated_confirmation_cannot_approve_replacement(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(desk, 'DB', str(Path(tmp)/'chat.db')):
            desk.init()
            chat = desk.create(dict(brand='Sample', awb='A', ndr_id='N', customer={},
                                    address={'city':'Delhi'}, reason_code='CUSTOMER_NOT_REACHABLE'))
            path = self.base + '/api/chat/' + chat['id']
            def send(text, revision):
                request = Request(path+'/messages', json.dumps(dict(text=text, revision=revision)).encode(),
                                  {'Content-Type':'application/json'})
                with urlopen(request, timeout=5) as response:
                    return json.load(response)

            dates = desk.conversation_view(chat)['dates']
            send(dates[0]+' morning', len(chat['events']))
            with urlopen(path, timeout=5) as response:
                previous = json.load(response)['revision']
            send(dates[1]+' afternoon', previous)
            with self.assertRaises(HTTPError) as error:
                send('yes', previous)
            self.assertEqual(error.exception.code,409)
            self.assertEqual(desk.get(chat['id'])['state'],'Active')
            send('STOP', previous)
            self.assertEqual(desk.get(chat['id'])['state'],'Stopped')
