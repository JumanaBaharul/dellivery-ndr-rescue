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

    def test_note_visibility_and_stale_desk_offer(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(desk,'DB',str(Path(tmp)/'chat.db')), patch.object(api,'ADMIN','test'):
            desk.init()
            chat = desk.create(dict(brand='Sample',awb='A',ndr_id='N',customer={},
                                    address={'city':'Delhi'},reason_code='CUSTOMER_NOT_REACHABLE'))
            def request(route, path='', data=None):
                target = self.base+'/api/'+route+'/'+chat['id']+path
                headers = {'Content-Type':'application/json'}
                if route=='ops':
                    headers['X-Ops-Token']='test'
                with urlopen(Request(target,None if data is None else json.dumps(data).encode(),headers),timeout=5) as r:
                    return json.load(r)
            before = request('chat')
            request('ops','/note',{'text':'Internal handoff'})
            self.assertEqual(request('chat'),before)
            self.assertEqual(request('ops')['notes'][0]['text'],'Internal handoff')
            with self.assertRaises(HTTPError):
                request('chat','/note',{'text':'invalid'})
            request('ops','/take',{})
            rev = request('ops')['revision']
            request('chat','/messages',{'text':'question'})
            with self.assertRaises(HTTPError) as conflict:
                request('ops','/offer',dict(action='rto',revision=rev))
            self.assertEqual(conflict.exception.code,409)
            request('ops','/offer',dict(action='payment-mode',revision=request('ops')['revision']))
            self.assertEqual(request('chat')['confirmation'],'payment-mode')
            self.assertNotIn('notes',request('chat'))

    def test_public_demo_isolation(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(desk,'DB',str(Path(tmp)/'chat.db')), patch.object(api,'PUBLIC_DEMO',True), patch.object(api,'ADMIN',''):
            desk.init()
            def visit():
                with urlopen(self.base+'/api/ops',timeout=15) as response:
                    cookie=response.headers['Set-Cookie'].split(';')[0]
                    rows=json.load(response)['rows']
                    self.assertEqual(len(rows),15)
                    return cookie, {r['awb']:r['id'] for r in rows}
            a,first=visit()
            b,second=visit()
            self.assertTrue(set(first.values()).isdisjoint(second.values()))
            awb=next(iter(first))
            path=self.base+'/api/chat/'+first[awb]
            with self.assertRaises(HTTPError) as error:
                urlopen(Request(path,headers={'Cookie':b}),timeout=5)
            self.assertEqual(error.exception.code,404)
            with urlopen(Request(path+'/messages',b'{"text":"STOP"}',
                                  {'Cookie':a,'Content-Type':'application/json'}),timeout=5) as response:
                self.assertEqual(response.status,200)
            self.assertTrue(desk.blocked(desk.get(first[awb])))
            self.assertFalse(desk.blocked(desk.get(second[awb])))
