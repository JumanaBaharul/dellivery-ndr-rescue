"""Run from repository root. Never log request bodies, URLs or keys."""
import json
import os
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from . import FRONTEND_DIR, agent, desk, tms

# Only these public resources can be served, regardless of the requested path.
ASSETS = {
    "/": ("index.html", "text/html"),
    "/chat": ("index.html", "text/html"),
    "/styles.css": ("styles.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
}


# Public samples never share an inbox with the polling or evaluation tenants.
PUBLIC_DEMO = os.getenv('PUBLIC_DEMO') == '1' and not desk.KEY
ADMIN = os.getenv('OPS_TOKEN','')
EVAL = os.getenv('ENABLE_EVAL')=='1'


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def send(self,obj,status=200,content_type="application/json"):
        body = obj if isinstance(obj,bytes) else json.dumps(obj).encode()
        self.send_response(status)
        self.send_header('Content-Type',content_type+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        if getattr(self, 'new_session', None):
            self.send_header('Set-Cookie', 'rescue_demo=' + self.new_session +
                             '; HttpOnly; SameSite=Strict; Secure; Path=/; Max-Age=86400')
        self.end_headers()
        self.wfile.write(body)

    def route(self):
        path = self.path.split('?')[0]
        post = self.command=='POST'
        if not post and path in ASSETS:
            filename, mime = ASSETS[path]
            return self.send((FRONTEND_DIR / filename).read_bytes(), content_type=mime)
        if path=='/health': return self.send({'ok':True})
        data = {}
        if post:
            n = int(self.headers.get('Content-Length',0))
            if not 0<n<=8192 or self.headers.get_content_type()!='application/json':
                return self.send({},400)
            data = json.loads(self.rfile.read(n))
        scope = 'eval' if path.startswith('/api/eval/') else desk.SPACE
        if scope=='eval' and not EVAL: return self.send({},404)
        if PUBLIC_DEMO and scope != 'eval' and path.startswith(('/api/ops','/api/chat/')):
            match_cookie = re.search(r'(?:^|; *)rescue_demo=([0-9a-f]{48})(?:;|$)',self.headers.get('Cookie',''))
            if not match_cookie and (post or path != '/api/ops'):
                return self.send({},404)
            if not match_cookie:
                self.new_session = secrets.token_hex(24)
            token = match_cookie.group(1) if match_cookie else self.new_session
            scope = 'sample-' + desk.digest('sample',token)
        if path.startswith('/api/ops') and ADMIN and not secrets.compare_digest(ADMIN,self.headers.get('X-Ops-Token','')):
            return self.send({},401)
        if path=='/api/ops' and not post:
            result = desk.dashboard(scope)
            if PUBLIC_DEMO and not result['rows']:
                with desk.lock(scope):
                    desk.demo(scope)
                result = desk.dashboard(scope)
            return self.send(result)
        if post and path=='/api/eval/conversations':
            awb,key = data['awb'],data['tms_api_key']
            if not re.fullmatch('[A-Za-z0-9_-]{1,64}',awb) or not re.fullmatch('[!-~]{1,512}',key):
                return self.send({},400)
            rows = tms.call(key,'ndr?awb='+awb)['data']
            x = next((x for x in rows if x['awb']==awb),None)
            if not x: return self.send({},404)
            c = desk.create(x,key,'eval')
            return self.send(dict(conversation_id=c['id'],messages=[] if desk.blocked(c) else [dict(text=c['events'][1]['text'])]))
        match = re.fullmatch('/api/(ops|chat|eval/conversations)/([a-f0-9]{32})(/messages|/take|/send|/resume|/note|/offer)?',path)
        if not match: return self.send({},404)
        route,i,op = match.groups()
        with desk.lock(i):
            c = desk.get(i)
            if not c or c['scope']!=scope: return self.send({},404)
            before = len(c['events'])
            if post:
                text = data.get('text','').strip()
                if (op=='/messages' and route=='chat' and not agent.optout(text)
                        and data.get('revision',before) != before):
                    return self.send({'error':'Conversation changed. Review the latest reply.'},409)
                if op=='/messages' and text:
                    desk.process(c,text)
                elif route!='ops' or desk.blocked(c):
                    return self.send({},409)
                elif op=='/note' and 0 < len(text) <= 500:
                    c.setdefault('notes', []).append(dict(text=text, at=time.time()))
                    desk.save(c)
                elif op=='/offer':
                    if data.get('revision') != before or not desk.offer(c, data):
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
            return self.send(desk.conversation_view(c, operator=route=='ops'))

    def do_GET(self):
        try: self.route()
        except (ValueError,KeyError,TypeError,AttributeError): self.send({},400)
        except tms.Rejected as e: self.send({},e.args[0])
        except Exception: self.send({},502)

    do_POST = do_GET


def serve():
    host = os.getenv('HOST','127.0.0.1')
    if host!='127.0.0.1' and not ADMIN and not PUBLIC_DEMO: raise SystemExit('Set OPS_TOKEN')
    desk.init()
    if desk.KEY:
        threading.Thread(target=desk.loop,args=(desk.poll,300),daemon=True).start()
    elif not PUBLIC_DEMO:
        desk.demo()
    threading.Thread(target=desk.loop,args=(desk.maintenance,5),daemon=True).start()
    ThreadingHTTPServer((host,int(os.getenv('PORT','8080'))),Handler).serve_forever()
