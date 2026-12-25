"""Opt-in browser check for the built Python demo. Run after tools/build_demo.py."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import threading

# Load two independent browser contexts on one origin, like the desk and chat tabs.
SCENARIO = """
<iframe id="desk" src="./"></iframe><iframe id="chat"></iframe>
<output id="result"></output>
<script>
async function run(){
  const desk=document.querySelector('#desk'), chat=document.querySelector('#chat')
  const until=async fn=>{while(!fn())await new Promise(r=>setTimeout(r,100))}
  await until(()=>desk.contentDocument.querySelector('.ticket.active'))
  const api=desk.contentWindow.demoRequest
  const rows=(await api('/api/ops')).body.rows
  if(rows.length!==15)throw Error('Missing samples')
  const [a,b]=rows.filter(r=>r.state==='Waiting')
  chat.src='./?chat#'+a.id
  await until(()=>chat.contentDocument.querySelector('.chip'))
  const send=text=>chat.contentWindow.demoRequest('/api/chat/'+a.id+'/messages',{text})
  await send(chat.contentDocument.querySelector('.chip').textContent)
  await send('Yes')
  const view=async row=>(await api('/api/ops/'+row.id)).body
  if((await view(a)).state!=='Rescued')throw Error('Reschedule failed')
  await api('/api/ops/'+b.id+'/take',{})
  await api('/api/ops/'+b.id+'/send',{text:'How can I help?'})
  if((await view(b)).events.at(-1).role!=='human')throw Error('Takeover failed')
  document.querySelector('#result').textContent='BROWSER_OK'
}
run().catch(e=>document.querySelector('#result').textContent=e.message)
</script>"""


class Preview(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/check':
            return super().do_GET()
        self.send_response(200)
        self.send_header('Content-Type','text/html')
        self.end_headers()
        self.wfile.write(SCENARIO.encode())

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    chrome = os.getenv('CHROME') or shutil.which('google-chrome') or shutil.which('chromium')
    if not chrome:
        chrome = r'C:\Program Files\Google\Chrome\Application\chrome.exe'
    assert Path('build/pages/index.html').exists(), 'Build the demo first'
    handler = partial(Preview, directory='build/pages')
    with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(('127.0.0.1', 0), handler) as http:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        try:
            page = subprocess.run([chrome, '--incognito', '--headless', '--disable-gpu',
                                   '--no-first-run', '--user-data-dir='+tmp, '--dump-dom',
                                   '--virtual-time-budget=240000', f'http://127.0.0.1:{http.server_port}/check'],
                                  capture_output=True, timeout=90, check=True)
            assert b'<output id="result">BROWSER_OK</output>' in page.stdout, page.stdout[:400]
            print('PASS browser demo, cross-tab reschedule and operator takeover')
        finally:
            http.shutdown()