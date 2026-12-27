"""Run from repository root. Never log request bodies, URLs or keys."""
import json
import os
import secrets
from urllib.parse import urlsplit, parse_qs
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from . import FRONTEND_DIR, agent, desk, tms, guard

# Only these public resources can be served, regardless of the requested path.
ASSETS = {
    "/": ("index.html", "text/html"),
    "/chat": ("index.html", "text/html"),
    "/styles.css": ("styles.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
}


EVAL = os.getenv('ENABLE_EVAL')=='1'


ADMIN = os.getenv('OPS_TOKEN','')
PUBLIC = False  # enabled by serve() only for hosted samples, never polling
SESSION_COOKIE = 'rescue_demo'


class Server(ThreadingHTTPServer):
    """Enforce capacity before allocating threads, including for slow connections."""
    request_queue_size = 32
    slots = threading.BoundedSemaphore(24)

    def process_request(self, request, address):
        request.settimeout(12)
        if not self.slots.acquire(False):
            try:
                request.sendall(b'HTTP/1.1 503 Busy\r\nRetry-After: 3\r\nContent-Length: 0\r\n\r\n')
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request,address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request,address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        import sys
        guard.fault('connection',sys.exc_info()[1])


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
        if getattr(self,'issue_cookie',None):
            flags = '; Secure' if os.getenv('RENDER') or os.getenv('HOST')=='0.0.0.0' else ''
            self.send_header('Set-Cookie',f'{SESSION_COOKIE}={self.issue_cookie}; HttpOnly; SameSite=Strict; Path=/; Max-Age=86400'+flags)
        if status == 429:
            self.send_header('Retry-After','60')
        self.send_header('X-Content-Type-Options','nosniff')
        self.end_headers()
        self.wfile.write(body)

    def route(self):
        path = urlsplit(self.path).path
        self.issue_cookie = None
        client = getattr(self,'client_address',None)
        peer = client[0] if client else None
        if peer and path!='/health':
            group,cap = ('eval',90) if path.startswith('/api/eval/') else ('desk',240)
            if not guard.traffic.accept(peer,group,cap):
                return self.send({},429)
        post = self.command=='POST'
        if not post and path in ASSETS:
            filename, mime = ASSETS[path]
            return self.send((FRONTEND_DIR / filename).read_bytes(), content_type=mime)
        if path=='/health':
            sha=os.getenv('RENDER_GIT_COMMIT','')
            return self.send(dict(ok=True,commit=sha) if re.fullmatch('[a-f0-9]{40}',sha) else {'ok':True})
        data = {}
        if post:
            n = int(self.headers.get('Content-Length',0))
            if not 0<n<=8192 or self.headers.get_content_type()!='application/json':
                return self.send({},400)
            data = json.loads(self.rfile.read(n))
            if not isinstance(data,dict): return self.send({},400)
        scope = 'eval' if path.startswith('/api/eval/') else desk.SPACE
        if scope=='eval' and not EVAL: return self.send({},404)
        if path.startswith('/api/ops') and (ADMIN or desk.KEY):
            supplied = self.headers.get('X-Ops-Token','')
            if not ADMIN or not secrets.compare_digest(supplied.encode(),ADMIN.encode()):
                return self.send({},401)
        if PUBLIC and path.startswith(('/api/ops','/api/chat/')):
            m = re.search(r'(?:^|; *)rescue_demo=([0-9a-f]{48})(?:;|$)',self.headers.get('Cookie',''))
            if not m and (post or path!='/api/ops'):
                return self.send({},404)
            token = m.group(1) if m else secrets.token_hex(24)
            scope = 'sample-'+desk.digest('session',token)
            if not m:
                self.issue_cookie = token
            if path=='/api/ops/reset' and post:
                if peer and not guard.traffic.accept(peer,'reset',5):
                    return self.send({},429)
                desk.purge(scope)
                self.issue_cookie = secrets.token_hex(24)
                return self.send({'ok':True})
        if path=='/api/ops' and not post:
            page=int(parse_qs(urlsplit(self.path).query).get('page',['1'])[0])
            if not 1<=page<=10000: return self.send({},400)
            result = desk.dashboard(scope,page)
            if PUBLIC and not result['total']:
                if peer and not guard.traffic.accept(peer,'new-demo',12):
                    return self.send({},429)
                desk.demo(scope)
                result = desk.dashboard(scope,page)
            if page==1:
                result['resettable']=PUBLIC
                result['health']=dict(workers=dict(guard.workers),limits=guard.traffic.limited,
                    uptime=int(time.time()-guard.started),transport=tms.health(desk.KEY) if desk.KEY else None,
                    pending=desk.pending_count(scope))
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
        if op=='/messages' and route=='ops': return self.send({},405)
        if route=='eval/conversations' and (not post or op!='/messages'): return self.send({},404)
        if route=='chat' and desk.KEY and not guard.valid_invite(i,self.headers.get('X-Chat-Token','')):
            return self.send({},403)
        with desk.lock(i):
            c = desk.get(i)
            if not c or c['scope']!=scope: return self.send({},404)
            before = len(c['events'])
            if post:
                text = data.get('text','').strip()
                if (op=='/messages' and route=='chat' and not agent.optout(text)
                        and data.get('revision') != before):
                    return self.send({'error':'Conversation changed. Review the latest reply.'},409)
                if len(text)>1200: return self.send({},413)
                if len(c['events'])>=250 and not (op=='/messages' and agent.optout(text)):
                    return self.send({},429)
                if op=='/messages' and text:
                    desk.process(c,text)
                elif route!='ops' or desk.blocked(c):
                    return self.send({},409)
                elif op=='/note' and 0 < len(text) <= 500 and len(c.get('notes',[]))<50:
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
        except (BrokenPipeError,ConnectionResetError): return
        except Exception as exc:
            guard.fault('http',exc)
            self.send({},502)

    do_POST = do_GET


def serve():
    global PUBLIC
    host = os.getenv('HOST','127.0.0.1')
    if (os.getenv('RENDER') or os.getenv('PUBLIC_DEMO')=='1') and (desk.KEY or ADMIN):
        raise SystemExit('Public demo cannot use polling or operator credentials')
    PUBLIC = not desk.KEY and not ADMIN
    if desk.KEY:
        keys = [ADMIN,os.getenv('CUSTOMER_SECRET',''),os.getenv('DATA_KEY','')]
        if any(len(k)<32 for k in keys) or len(set(keys))!=3:
            raise SystemExit('Polling requires independent OPS_TOKEN, CUSTOMER_SECRET and DATA_KEY (32+ characters)')
    url=os.getenv('DATABASE_URL')
    guard.enable_storage(desk.DB,bool(desk.KEY or url))
    if url:
        from .postgres import connect
        desk.pool=connect(url)
    desk.init()
    threading.Thread(target=desk.loop,args=(desk.purge,3600),daemon=True).start()
    if desk.KEY:
        threading.Thread(target=desk.loop,args=(desk.poll,300),daemon=True).start()
    elif not PUBLIC:
        desk.demo()
    threading.Thread(target=desk.loop,args=(desk.maintenance,5),daemon=True).start()
    Server((host,int(os.getenv('PORT','8080'))),Handler).serve_forever()
