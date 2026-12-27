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
  const until=async fn=>{
    while(!fn()){
      document.querySelector('#result').textContent=String(fn)+' '+(chat.contentDocument?.querySelector('#error')?.textContent||'')
      await new Promise(r=>setTimeout(r,200))
    }
  }
  await until(()=>desk.contentDocument.querySelector('.ticket.active'))
  const api=desk.contentWindow.demoRequest
  const rows=(await api('/api/ops')).body.rows
  if(rows.length!==15)throw Error('Missing samples')
  const a=rows.find(r=>r.state==='Waiting'&&r.reason==='FUTURE_DELIVERY_REQUESTED'&&r.lang==='ta')
  const b=rows.find(r=>r.state==='Waiting'&&r.id!==a.id)
  desk.contentDocument.querySelector('#oldest').click()
  const openIds=[...desk.contentDocument.querySelectorAll('.ticket')].map(e=>e.dataset.id)
  const expected=rows.filter(r=>['Human','Active','Waiting','Writing'].includes(r.state))
                     .sort((a,b)=>a.start-b.start).map(r=>r.id)
  if(openIds.join()!==expected.join())throw Error('Incorrect open queue order')
  desk.contentDocument.querySelector('#recent').click()
  chat.src='./?chat#'+a.id
  await until(()=>chat.contentDocument.querySelector('.chip'))
  const day=chat.contentDocument.querySelectorAll('[data-day]')[1]
  day.click()
  const choice=chat.contentDocument.querySelector('.slots .chip')
  if(!choice.dataset.reply.startsWith(day.dataset.day))throw Error('Incorrect slot date')
  choice.click()
  await until(()=>chat.contentDocument.querySelectorAll('#quick > button.chip').length===2)
  chat.contentDocument.querySelector('.chip').click()
  await until(()=>chat.contentDocument.querySelector('.receipt'))
  const view=async row=>(await api('/api/ops/'+row.id)).body
  const booked=await view(a)
  if(booked.state!=='Rescued'||booked.booking?.date!==day.dataset.day)throw Error('Reschedule failed')
  await api('/api/ops/'+b.id+'/take',{})
  await api('/api/ops/'+b.id+'/send',{text:'How can I help?'})
  if((await view(b)).events.at(-1).role!=='human')throw Error('Takeover failed')
  const ui=desk.contentDocument
  ui.getElementById('human').click()
  await until(()=>ui.querySelector('[data-id="'+b.id+'"]'))
  ui.querySelector('[data-id="'+b.id+'"]').click()
  await until(()=>!ui.getElementById('makeOffer').hidden&&ui.getElementById('detail').textContent.includes(b.awb))
  ui.getElementById('addNote').click()
  ui.getElementById('memo').value='Follow up at dispatch'
  ui.getElementById('applyTool').click()
  await until(()=>ui.getElementById('addNote').textContent.endsWith('1'))
  if((await api('/api/chat/'+b.id)).body.notes)throw Error('Note leaked')
  ui.getElementById('makeOffer').click()
  ui.getElementById('applyTool').click()
  await until(()=>!ui.getElementById('workspaceDialog').open)
  if((await view(b)).confirmation!=='reattempt')throw Error('No confirmation')
  await api('/api/chat/'+b.id+'/messages',{text:'yes',revision:(await view(b)).revision})
  if((await view(b)).state!=='Rescued')throw Error('Offer not confirmed')
  ui.getElementById('analytics').click()
  if(!ui.getElementById('insights').textContent.includes('90th percentile'))throw Error('Missing resolution report')
  if(ui.querySelectorAll('.brandReport tbody tr').length!==5)throw Error('Missing brand report')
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
                                   '--virtual-time-budget=600000', f'http://127.0.0.1:{http.server_port}/check'],
                                  capture_output=True, timeout=90, check=True)
            assert b'<output id="result">BROWSER_OK</output>' in page.stdout, page.stdout[:850]
            print('PASS browser demo, cross-tab scheduling, operator proposals, private notes and analytics')
        finally:
            http.shutdown()
