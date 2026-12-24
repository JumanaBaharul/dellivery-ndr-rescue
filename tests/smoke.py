"""Opt-in test. Creates a fresh tenant and reschedules one sandbox shipment."""
import datetime
import json
import os
import tempfile
import threading
import urllib.request
from pathlib import Path

from rescue import agent, api as server, desk, tms


def run():
    key = tms.call('', 'sandbox/tenants', {'name':'Rescue integration test'})['api_key']
    rows = next(tms.pages(key))
    awb = next(x['awb'] for x in rows if x['reason_code']=='CUSTOMER_NOT_REACHABLE')
    server.EVAL = True
    with server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as http:
        threading.Thread(target=http.serve_forever,daemon=True).start()
        def post(path,**data):
            r = urllib.request.Request('http://127.0.0.1:%s/api/eval/conversations'%http.server_port+path,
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
        run()
