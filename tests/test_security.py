"""Release gates for the hosted Python service. No external credentials needed."""
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from rescue import api, desk, guard, agent


class ReleaseChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = str(Path(tmp.name) / 'release.db')
        for setting in [
            patch.object(desk,'DB',self.db), patch.object(desk,'KEY',''),
            patch.object(desk,'SPACE','demo'), patch.object(api,'PUBLIC',True),
            patch.object(api,'ADMIN',''), patch.object(api,'EVAL',True),
            patch.object(guard,'traffic',guard.Admission()), patch.object(guard,'cipher',None),
            patch.dict(os.environ,{'CUSTOMER_SECRET':'x'*40,'DATA_KEY':'y'*40})
        ]:
            setting.start()
            self.addCleanup(setting.stop)
        guard.enable_storage(self.db,False)
        desk.init()
        self.http = api.Server(('127.0.0.1',0),api.Handler)
        threading.Thread(target=self.http.serve_forever,kwargs={'poll_interval':.02},daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.base = 'http://127.0.0.1:%d/api/' % self.http.server_port
        self.item = dict(awb='SAMPLE001',ndr_id='sample',reason_code='CUSTOMER_NOT_REACHABLE',
                         brand='Protected Brand',address={'city':'Mumbai'},customer={})

    def request(self,path,body=None,**headers):
        data = None if body is None else json.dumps(body).encode()
        req = Request(self.base+path,data,{'Content-Type':'application/json',**headers})
        with urlopen(req,timeout=10) as response:
            return json.load(response),response.headers.get('Set-Cookie','').split(';')[0]

    def denied(self,code,*args,**kwargs):
        with self.assertRaises(HTTPError) as err:
            self.request(*args,**kwargs)
        self.assertEqual(err.exception.code,code)

    def test_guest_boundaries_and_reset(self):
        a,one = self.request('ops')
        b,two = self.request('ops')
        self.assertNotEqual(one,two)
        i = a['rows'][0]['id']
        self.denied(404,'ops/'+i,Cookie=two)
        self.denied(404,'chat/'+i,Cookie=two)
        self.denied(405,'ops/'+i+'/messages',{'text':'yes'},Cookie=one)
        self.denied(409,'chat/'+i+'/messages',{'text':'yes'},Cookie=one)
        self.request('chat/'+i+'/messages',{'text':'STOP'},Cookie=one)
        self.assertFalse(desk.blocked(desk.get(b['rows'][0]['id'])))
        _,new = self.request('ops/reset',{},Cookie=one)
        self.assertNotEqual(new,one)
        self.assertIsNone(desk.get(i))
        self.assertTrue(desk.get(b['rows'][0]['id']))

    def test_polling_customer_and_operator_are_separate(self):
        desk.KEY='sandbox'
        desk.SPACE='polling'
        api.PUBLIC=False
        api.ADMIN='operator'
        c=desk.create(self.item,desk.KEY)
        route='chat/'+c['id']
        operator={'X-Ops-Token':'operator'}
        self.denied(401,'ops')
        self.assertEqual(self.request('ops',**operator)[0]['total'],1)
        self.denied(405,'ops/'+c['id']+'/messages',{'text':'Yes'},**operator)
        self.denied(403,route,**operator)
        def ticket(i,delta):
            expiry=str(int(time.time())+delta)
            return {'X-Chat-Token':expiry+'.'+guard.invite(i,expiry)}
        self.denied(403,route,**ticket(c['id'],-1))
        self.denied(403,route,**ticket('other',180))
        customer=ticket(c['id'],180)
        visible=self.request(route,**customer)[0]
        self.assertNotIn('notes',visible)
        self.assertNotIn('key',visible)
        self.denied(401,'ops',**customer)
        self.denied(409,route+'/messages',{'text':'yes'},**customer)

    def test_eval_contract_and_isolation(self):
        with patch('rescue.tms.call',return_value={'data':[self.item]}) as mock:
            start,_=self.request('eval/conversations',dict(awb='SAMPLE001',tms_api_key='sandbox'))
            self.assertEqual(set(start),{'conversation_id','messages'})
            path='eval/conversations/'+start['conversation_id']+'/messages'
            self.request(path,{'text':agent.delivery_dates()[-1]+' morning'})
            self.request(path,{'text':'yes'})
            self.request(path,{'text':'yes'})
            self.assertEqual(mock.call_count,2)
            self.assertEqual(self.request('ops')[0]['total'],15)
            api.EVAL=False
            self.denied(404,path,{'text':'hello'})

    def test_encrypted_restart_and_retention(self):
        c=desk.create(self.item,'fixture-secret','eval')
        desk.event(c,'customer','sensitive sample text')
        desk.save(c)
        for private in (b'fixture-secret',b'sensitive sample text',b'Protected Brand'):
            self.assertNotIn(private,Path(self.db).read_bytes())
        guard.enable_storage(self.db,False)
        desk.init()
        self.assertEqual(desk.get(c['id'])['key'],'fixture-secret')
        with patch('rescue.desk.time.time',return_value=time.time()+8*86400):
            desk.purge()
        self.assertIsNone(desk.get(c['id']))

    def test_queue_pagination(self):
        for i in range(103):
            desk.create(dict(self.item,ndr_id=str(i)))
        first=desk.dashboard()
        second=desk.dashboard(page=first['next_page'])
        self.assertEqual(len(first['rows']),100)
        self.assertEqual(len(second['rows']),3)
        self.assertIsNone(second['next_page'])
        self.assertNotIn('events',first['rows'][0])

    def test_budget_and_redaction(self):
        self.assertTrue(guard.traffic.accept('peer','group',1))
        self.assertFalse(guard.traffic.accept('peer','group',1))
        with patch.object(guard.traffic,'accept',return_value=False):
            self.denied(429,'eval/conversations',{})
        with self.assertLogs('rescue',level='WARNING') as logs:
            guard.fault('test',ValueError('secret-text'))
        self.assertNotIn('secret-text',str(logs.output))

    def test_ambiguous_times_escalate_without_booking(self):
        c=desk.create(self.item)
        for _ in range(2):
            desk.process(c,'tomorrow morning or evening')
            self.assertFalse(c.get('pending'))
        self.assertEqual(c['state'],'Human')
    def test_render_rejects_polling(self):
        with patch.dict(os.environ,RENDER='true'), patch.object(desk,'KEY','accidental'):
            with self.assertRaisesRegex(SystemExit,'Public demo'):
                api.serve()

    def test_guest_confirmations_never_call_transport(self):
        with self.assertRaises(ValueError):
            desk.create(self.item,'fixture','sample-x')
        with patch('rescue.tms.call') as transport:
            data,cookie=self.request('ops')
            row=next(r for r in data['rows'] if r['state']=='Waiting')
            path='chat/'+row['id']
            for text in ['pay online','yes']:
                view,_=self.request(path,Cookie=cookie)
                self.request(path+'/messages',dict(text=text,revision=view['revision']),Cookie=cookie)
            transport.assert_not_called()
