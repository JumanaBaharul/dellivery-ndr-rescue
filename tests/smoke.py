"""Opt-in test. Creates a fresh tenant and reschedules one sandbox shipment."""
import datetime
import json
import os
import tempfile
import threading
import urllib.request
from pathlib import Path

from rescue import agent, api as server, desk, tms


def run(base=None):
    key = tms.call('', 'sandbox/tenants', {'name':'Rescue integration test'})['api_key']
    rows = next(tms.pages(key))
    awb = next(x['awb'] for x in rows if x['reason_code']=='CUSTOMER_NOT_REACHABLE')
    server.EVAL = True
    with server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as http:
        threading.Thread(target=http.serve_forever,daemon=True).start()
        def post(path,**data):
            r = urllib.request.Request((base or 'http://127.0.0.1:%s'%http.server_port)+'/api/eval/conversations'+path,
                                       json.dumps(data).encode(),{'Content-Type':'application/json'})
            with urllib.request.urlopen(r,timeout=90) as response:
                return json.load(response)
        start = post('',awb=awb,tms_api_key=key)
        assert start['messages'][0]['text']
        path = '/'+start['conversation_id']+'/messages'
        day = agent.today()+datetime.timedelta(days=1)
        if day.weekday()==6: day+=datetime.timedelta(days=1)
        assert str(day) in post(path,text=str(day)+' evening')['messages'][0]['text']
        assert post(path,text='yes')['messages']
        assert not post(path,text='yes')['messages']
        shipment = tms.call(key,'shipments/'+awb)
        print(shipment['status'], shipment['next_attempt'],[x['event'] for x in shipment['timeline']])
        assert str(day) in str(shipment['next_attempt']) and 'evening' in str(shipment['next_attempt'])
        http.shutdown()


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        desk.DB = str(Path(tmp)/'smoke.db')
        desk.init()
        import argparse
        parser = argparse.ArgumentParser()
        parser.add_argument('--deployed', action='store_true',
                            help='Test the public Render service using a fresh sandbox tenant')
        remote='https://dellivery-ndr-rescue-8zyy.onrender.com' if parser.parse_args().deployed else None
        if remote:
            with urllib.request.urlopen(remote+'/health', timeout=100) as response:
                assert json.load(response)['ok']
            print('Render health OK',flush=True)
        run(remote)
