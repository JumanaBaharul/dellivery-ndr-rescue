"""Run from repository root. Never log request bodies, URLs or keys."""
import json
import os
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

def configure():
    """Load only documented settings. Never evaluate shell commands in .env."""
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--sandbox', action='store_true', help='Require a polling tenant')
    parser.add_argument('--eval', action='store_true', help='Enable evaluation routes')
    args = parser.parse_args()
    allowed = {'HOST','PORT','DB','OPS_TOKEN','TMS_API_KEY','ENABLE_EVAL','REMINDER_SECONDS','MESSAGE_INR'}
    path = Path('.env')
    if path.is_file():
        for n, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
            if not line.strip() or line.lstrip().startswith('#'):
                continue
            name, sep, value = line.partition('=')
            if not sep or name.strip() not in allowed:
                raise SystemExit(f'Invalid .env line {n}. See .env.example')
            if value.strip():
                os.environ.setdefault(name.strip(),value.strip())
    if args.sandbox and not os.getenv('TMS_API_KEY'):
        key = Path('.private/key')
        if not key.is_file() or not key.read_text().strip():
            raise SystemExit('Set TMS_API_KEY first')
        os.environ['TMS_API_KEY'] = key.read_text().strip()
    if args.eval:
        os.environ['ENABLE_EVAL'] = '1'


if __name__=='__main__':
    configure()

import agent
import desk
import tms

ADMIN = os.getenv('OPS_TOKEN','')
EVAL = os.getenv('ENABLE_EVAL')=='1'


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def send(self,obj,status=200):
        html = isinstance(obj,bytes)
        body = obj if html else json.dumps(obj).encode()
        self.send_response(status)
        self.send_header('Content-Type',('text/html' if html else 'application/json')+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        self.end_headers()
        self.wfile.write(body)

    def route(self):
        path = self.path.split('?')[0]
        post = self.command=='POST'
        if not post and path in ['/','/chat']:
            return self.send(Path('index.html').read_bytes())
        if path=='/health': return self.send({'ok':True})
        data = {}
        if post:
            n = int(self.headers.get('Content-Length',0))
            if not 0<n<=8192 or self.headers.get_content_type()!='application/json':
                return self.send({},400)
            data = json.loads(self.rfile.read(n))
        scope = 'eval' if path.startswith('/api/eval/') else desk.SPACE
        if scope=='eval' and not EVAL: return self.send({},404)
        if path.startswith('/api/ops') and ADMIN and not secrets.compare_digest(ADMIN,self.headers.get('X-Ops-Token','')):
            return self.send({},401)
        if path=='/api/ops' and not post: return self.send(desk.dashboard())
        if post and path=='/api/eval/conversations':
            awb,key = data['awb'],data['tms_api_key']
            if not re.fullmatch('[A-Za-z0-9_-]{1,64}',awb) or not re.fullmatch('[!-~]{1,512}',key):
                return self.send({},400)
            rows = tms.call(key,'ndr?awb='+awb)['data']
            x = next((x for x in rows if x['awb']==awb),None)
            if not x: return self.send({},404)
            c = desk.create(x,key,'eval')
            return self.send(dict(conversation_id=c['id'],messages=[] if desk.blocked(c) else [dict(text=c['events'][1]['text'])]))
        match = re.fullmatch('/api/(ops|chat|eval/conversations)/([a-f0-9]{32})(/messages|/take|/send|/resume)?',path)
        if not match: return self.send({},404)
        route,i,op = match.groups()
        with desk.lock(i):
            c = desk.get(i)
            if not c or c['scope']!=scope: return self.send({},404)
            before = len(c['events'])
            if post:
                text = data.get('text','').strip()
                if op=='/messages' and text:
                    desk.process(c,text)
                elif route!='ops' or desk.blocked(c):
                    return self.send({},409)
                elif op=='/take' and c['state'] in ['Waiting','Active']:
                    c.update(state='Human',pending=None)
                    desk.event(c,'system','Desk took over')
                    desk.save(c)
                elif op=='/resume' and c['state']=='Human':
                    c.update(state='Active',pending=None)
                    desk.event(c,'system','Returned to assistant')
                    desk.save(c)
                elif op=='/send' and c['state']=='Human' and text:
                    if re.search(agent.POLICY,text,re.I): return self.send({},422)
                    desk.event(c,'human',text)
                    desk.save(c)
                else: return self.send({},409)
                return self.send(dict(messages=[dict(text=e['text']) for e in c['events'][before:] if e['role']=='agent']))
            if route=='eval/conversations': return self.send({},404)
            return self.send(dict(state='Stopped' if desk.blocked(c) else c['state'],brand=c['brand'],awb=c['awb'],
                                  events=[e for e in c['events'] if route=='ops' or e['role']!='system']))

    def do_GET(self):
        try: self.route()
        except (ValueError,KeyError,TypeError,AttributeError): self.send({},400)
        except tms.Rejected as e: self.send({},e.args[0])
        except Exception: self.send({},502)

    do_POST = do_GET


if __name__=='__main__':
    host = os.getenv('HOST','127.0.0.1')
    if host!='127.0.0.1' and not ADMIN: raise SystemExit('Set OPS_TOKEN')
    desk.init()
    if desk.KEY:
        threading.Thread(target=desk.loop,args=(desk.poll,300),daemon=True).start()
    else:
        desk.demo()
    threading.Thread(target=desk.loop,args=(desk.maintenance,5),daemon=True).start()
    ThreadingHTTPServer((host,int(os.getenv('PORT','8080'))),Handler).serve_forever()
