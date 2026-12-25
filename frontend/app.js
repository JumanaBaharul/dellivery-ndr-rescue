const $=id=>document.getElementById(id), phone=window.demoRequest?location.search==='?chat':location.pathname==='/chat', form=document.querySelector('form')
let id=phone?location.hash.slice(1):'',rows=[],state='',last='',busy=false,loading=false,page='all',snapshot='',filterLang=''
const titles={CUSTOMER_NOT_REACHABLE:'Unreachable',ADDRESS_ISSUE:'Address issue',FUTURE_DELIVERY_REQUESTED:'Later delivery',COD_NOT_READY:'Cash unavailable',CUSTOMER_REFUSED:'Refused'}
const languages={en:'English',hi:'Hindi',ta:'Tamil',hinglish:'Hinglish'}
const statusNames={Human:'Escalated',Writing:'Syncing'}
const esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const shapes={
 inbox:'M4 4h16l2 11v5H2v-5ZM2 14h6l2 3h4l2-3h6',
 users:'M16 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2M9 10a4 4 0 1 0 0-8 4 4 0 1 0 0 8M17 3a4 4 0 0 1 0 7m1 4a5 5 0 0 1 4 5v2',
 chart:'M3 3v18h18M8 16v-4m5 4V6m5 10V9',
 help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 5 2c-1 1-2 1-2 3m0 3h.01',
 search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',
 arrow:'M6 18 18 6M6 6h12v12',back:'M20 12H4m7-7-7 7 7 7',
 box:'m2 7 10-5 10 5v10l-10 5-10-5ZM2 7l10 5 10-5M12 12v10M7 4.5l10 5',
 clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2',
 spark:'M10 3q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9ZM19 2v6m-3-3h6',
 check:'M21 11v1a9 9 0 1 1-5-8M9 11l3 3L22 4',
 chat:'M21 11a9 9 0 0 1-12 9l-6 1 1-6a9 9 0 1 1 17-4',
 pay:'M6 4h13M6 9h13M8 4c9 0 9 10 0 10H6l9 7',
 send:'M22 2 2 10l9 3 3 9ZM11 13 22 2',
 pulse:'M2 12h5l3-9 4 18 3-9h5'
}
const icon=(key,size=17)=>'<svg width="'+size+'" height="'+size+'" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="'+shapes[key]+'"/></svg>'
document.querySelectorAll('[data-icon]').forEach(x=>x.outerHTML=icon(x.dataset.icon))
if(window.demoRequest){
 const banner=document.createElement('div')
 banner.className='preview'
 banner.textContent='Interactive demo · Simulated TMS · Use fictional details only'
 if(!phone){
  const resetButton=document.createElement('button')
  resetButton.textContent='Reset demo'
  resetButton.onclick=async()=>{
   if(confirm('Reset the sample shipments in this browser?')){
    await navigator.locks.request('dellivery-ndr:review:v1',()=>localStorage.removeItem('dellivery-ndr:review:v1'))
    location.reload()
   }
  }
  banner.append(resetButton)
 }
 document.body.prepend(banner)
}
if(phone){document.body.className='phone';document.title='Dellivery · Delivery support'}
for(let s of ['Waiting','Active','Human','Writing','Rescued','Returned','Stopped','Closed']) $('status').add(new Option(statusNames[s]||s,s))
for(let [k,v] of Object.entries(titles)) $('reason').add(new Option(v,k))
function error(e){$('error').hidden=false;$('error').textContent=e.message}
async function api(path,data){
 if(window.demoRequest){
  const {status,body}=await window.demoRequest('/api/'+(phone?'chat':'ops')+path,data)
  if(status===422)throw Error('Offer delivery assistance only.')
  if(status!==200)throw Error('This sample chat is unavailable. Open it from the inbox in the same browser.')
  return body
 }
 const headers={'Content-Type':'application/json'}
 if(!phone)headers['X-Ops-Token']=sessionStorage.ops||''
 const r=await fetch('/api/'+(phone?'chat':'ops')+path,{method:data?'POST':'GET',headers,body:JSON.stringify(data)})
 if(r.status===401){let token=prompt('Operations access token');if(token){sessionStorage.ops=token;return api(path,data)} clearInterval(timer);throw Error('Reload to sign in.')}
 if(!r.ok)throw Error(r.status===422?'Offer delivery assistance only.':r.status===404?'Conversation not found.':'Request failed. Check the connection and shipment status.')
 return r.json()
}
const pill=s=>'<span class="pill '+s+'">'+esc(statusNames[s]||s)+'</span>'
const colors=['#ede7ff;color:#6a40bf','#ffe8e6;color:#b63832','#e2f7ef;color:#12745a','#fff0cc;color:#986011','#e1eeff;color:#2b5db9']
const tint=name=>colors[({Wakefit:0,boAt:1,Plum:2,Bewakoof:3,Mamaearth:4})[name]??name.length%5]
function list(){
 const query=$('search').value.toLowerCase().trim()
 const hits=rows.filter(r=>(!filterLang||r.lang===filterLang)&&(!$('status').value||r.state===$('status').value)&&(!$('reason').value||r.reason===$('reason').value)&&[r.brand,r.city,r.awb].join(' ').toLowerCase().includes(query))
 $('count').textContent=hits.length
 $('queue').textContent=page==='human'?'Escalations':filterLang?languages[filterLang]:'Conversations'
 $('reset').hidden=!(query||$('status').value||$('reason').value||filterLang)
 if(!hits.some(r=>r.id===id)){
  if(id&&document.body.classList.contains('open'))document.body.classList.remove('open')
  id=hits[0]?.id||'';$('message').value=''
 }
 $('list').innerHTML=hits.map(r=>'<button class="ticket '+(id===r.id?'active':'')+'" data-id="'+r.id+'"><span class="stamp" style="background:'+tint(r.brand)+'">'+esc(r.brand[0])+'</span><span class="fill"><span class="row between"><b>'+esc(r.brand)+'</b>'+pill(r.state)+'</span><small>'+esc(titles[r.reason])+' · '+esc(r.city)+'</small><span class="code">'+esc(r.awb)+'</span></span></button>').join('')||'<p style="padding:20px">No matching shipments</p>'
 $('thread').hidden=$('rail').hidden=!id
 $('empty').hidden=!!id
}
const clock=e=>new Date(e.at*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'})
function rail(c,r){
 const fields=[['Tracking ID',r.awb],['Destination',r.city],['Language',languages[r.lang]],['Handled by',state==='Human'?'Operations':state==='Waiting'||state==='Active'?'Assistant':'—']]
 const instructions={
 CUSTOMER_NOT_REACHABLE:'Ask when the customer will be available. Confirm the date and time slot before scheduling.',
 FUTURE_DELIVERY_REQUESTED:'Offer a slot within three days. Sunday deliveries are unavailable.',
 ADDRESS_ISSUE:'Check the house number, street and landmark. Verify the six-digit PIN before saving the address.',
 COD_NOT_READY:'Offer a prepaid link or another delivery slot. The TMS sends the payment link.',
 CUSTOMER_REFUSED:'Check whether the customer still wants the parcel. Only return it after confirmation.'
 }
 const confirmation=c.events.at(-1)?.role==='agent'&&c.events.at(-1).text.includes(' — ')
 $('hint').hidden=!['Human','Active','Waiting'].includes(state)
 $('hint').innerHTML='<b>'+icon('spark',15)+(confirmation?'Awaiting confirmation':state==='Human'?'Suggested next step':'Recovery plan')+'</b>'+(confirmation?'The customer can confirm or correct the proposal. No change has been submitted yet.':instructions[r.reason])
 const steps=c.events.map((e,i)=>{
 const label=i===0?'Delivery attempt failed':e.role==='system'?e.text:e.role==='agent'?(i===1?'Outreach sent':'Assistant replied'):e.role==='customer'?'Customer replied':'Desk replied'
 return '<div class="step">'+esc(label)+'<time>'+new Date(e.at*1000).toLocaleDateString('en-GB',{day:'numeric',month:'short'})+' · '+clock(e)+'</time></div>'
 }).join('')
 $('rail').innerHTML='<section><h2>'+icon('box',19)+'Shipment details</h2><div class="issue"><small>Failure reason</small><b>'+esc(titles[r.reason])+'</b></div>'+fields.map(([a,b])=>'<div class="field"><span>'+a+'</span><b>'+esc(b)+'</b></div>').join('')+'<div class="field">Status'+pill(state)+'</div></section><section><h2>'+icon('pulse',19)+'Activity timeline</h2>'+steps+'</section>'
}
function suggestions(c){
 const e=c.events.at(-1)
 const t=e?.text||''
 const lang=/[஀-௿]/.test(t)?3:/[ऀ-ॿ]/.test(t)?2:/Aap|Haan|bhejein|chahiye|parcel ke/i.test(t)?1:0
 const sets=[
  ['Tomorrow morning','Tomorrow evening','Day after tomorrow afternoon'],
  ['Kal subah','Kal shaam','Parso dopahar'],
  ['कल सुबह','कल शाम','परसों दोपहर'],
  ['நாளை காலை','நாளை மாலை','நாளை மறுநாள் மதியம்']]
 let options=[]
 if(e?.role==='agent'&&['Waiting','Active'].includes(state)){
  if(/ — /.test(t)) options=[['Yes','No'],['Haan','Nahi'],['हाँ','नहीं'],['ஆம்','இல்லை']][lang]
  else if(/morning|subah|सुबह|காலை/i.test(t)) options=sets[lang]
  else if(/payment link|भुगतान लिंक|கட்டண இணைப்பு/i.test(t))options=[['Pay online'],['Online pay karna hai'],['ऑनलाइन भुगतान'],['ஆன்லைன்']][lang].concat(sets[lang][0])
 }
 const weekday=new Date(Date.now()+19800000).getUTCDay()
 options=options.filter(x=>!sets[lang].includes(x)||(weekday+(sets[lang].indexOf(x)===2?2:1))%7!==0)
 $('quick').hidden=!options.length
 $('quick').innerHTML=options.map(x=>'<button class="chip">'+x+'</button>').join('')
}
async function view(){
 if(!id)return
 const old=id
 if(!phone&&!last.startsWith(id)){
   form.hidden=true;$('take').hidden=true;$('link').hidden=true
   $('events').textContent='';$('rail').textContent='';$('hint').hidden=true
   $('name').textContent='Loading shipment…';$('detail').textContent=''
   last=''
 }
 const c=await api('/'+id)
 if(old!==id)return
 state=c.state
 const r=rows.find(r=>r.id===id)
 $('name').textContent=phone?'Dellivery · '+c.brand:c.brand
 $('avatar').innerHTML=phone?icon('box',21):esc(c.brand[0])
 if(!phone)$('avatar').style.cssText='background:'+tint(c.brand)
 $('detail').textContent=phone?c.awb+' · '+(statusNames[state]||state):c.awb+' · '+languages[r.lang]
 $('link').href=(window.demoRequest?'./?chat#':'/chat#')+id;$('link').hidden=phone
 $('take').hidden=phone||!['Human','Active','Waiting'].includes(state)
 $('take').textContent=state==='Human'?'Resume assistant':'Take over'
 form.hidden=phone?state==='Stopped':state!=='Human'
 const closed=phone&&!['Human','Active','Waiting'].includes(state)
 $('message').hidden=closed
 $('message').required=!closed
 $('send').innerHTML=closed?'Stop future messages':icon('send')+(phone?'':' Send')
 $('send').setAttribute('aria-label',closed?'Stop future messages':'Send')
 $('note').hidden=state==='Human'
 $('note').innerHTML=icon('spark',18)+(state==='Writing'?'Waiting for TMS confirmation.':$('take').hidden?'Conversation complete.':'Assistant active · Take over to reply directly.')
 const box=$('events'),stamp=id+c.events.length+state
 if(stamp===last)return
 last=stamp
 if(!phone)rail(c,r);else suggestions(c)
 let date=''
 box.innerHTML=c.events.filter(e=>e.role!=='system').map(e=>{
  let d=new Date(e.at*1000),label=d.toDateString()===new Date().toDateString()?'Today':d.toLocaleDateString('en-GB',{day:'numeric',month:'short'})
  const divider=date===label?'':'<div class="date">'+label+'</div>'
  date=label
  return divider+'<div class="message '+e.role+'"><div class="avatar">'+icon(e.role==='agent'?'spark':'users')+'</div><div class="text"><div class="label">'+({customer:phone?'You':'Customer',agent:phone?'Dellivery':'Rescue assistant',human:'Operations'})[e.role]+'<time>'+clock(e)+'</time></div><div class="bubble '+e.role+'">'+esc(e.text)+'</div></div></div>'
 }).join('')
 box.scrollTop=box.scrollHeight
}
function analytics(){
 const sections=[['reason','Failure reasons','Choose a reason to inspect the affected shipments.',titles],['state','Conversation status','See which shipments still need attention.',statusNames],['lang','Language mix','Filter the inbox by the current conversation language.',languages],['brand','Brands','Compare shipment volume across brands.',{}]]
 $('insights').innerHTML=sections.map(([key,title,sub,labels])=>{
 const tally=new Map()
 for(const r of rows)tally.set(r[key],(tally.get(r[key])||0)+1)
 return '<section class="panel chart"><h2>'+title+'</h2><p>'+sub+'</p>'+[...tally].sort((a,b)=>b[1]-a[1]).map(([v,n])=>'<button class="bar" data-key="'+key+'" data-value="'+esc(v)+'"><span>'+esc(labels[v]||v)+'</span><span class="track"><i style="width:'+n*100/rows.length+'%"></i></span><b>'+n+'</b></button>').join('')+'</section>'
 }).join('')
}
async function refresh(){
 if(loading||busy)return
 loading=true
 try{
 if(!phone){
 const d=await api(''),next=JSON.stringify(d)
 if(next!==snapshot){
 snapshot=next;rows=d.rows
 $('mode').innerHTML='<span class="dot"></span>'+(d.live?'TMS sandbox':'Demo mode')
 $('escalations').textContent=rows.filter(r=>r.state==='Human').length
 $('stats').innerHTML=d.stats.map((x,i)=>'<div class="metric"><span>'+icon(['chat','check','spark','clock','pay'][i],15)+['Contacted','Resolved','Rescued','Median time','Cost / rescue'][i]+'</span><strong>'+esc(x)+'</strong></div>').join('')
 if(page==='analytics')analytics();else list()
 }
 }
 if(page!=='analytics')await view()
 }catch(e){error(e)}finally{loading=false}
}
function navigate(key,field='',value=''){
 if(busy)return
 page=key
 document.body.classList.remove('open')
 for(const k of ['all','human','analytics'])$(k).classList.toggle('on',key===k)
 $('work').hidden=key==='analytics'
 $('insights').hidden=key!=='analytics'
 $('status').value=key==='human'?'Human':field==='state'?value:''
 $('reason').value=field==='reason'?value:''
 $('search').value=field==='brand'?value:''
 filterLang=field==='lang'?value:''
 if(key==='analytics')analytics()
 else{list();view().catch(error)}
}
$('insights').onclick=e=>{const b=e.target.closest('button');if(b)navigate('all',b.dataset.key,b.dataset.value)}
$('list').onclick=e=>{
 const b=e.target.closest('button')
 if(!b||busy)return
 id=b.dataset.id;$('message').value='';document.body.classList.add('open')
 list();view().catch(error)
}
for(let key of ['search','status','reason'])$(key).oninput=()=>{
 if(page==='human'&&$('status').value!=='Human'){page='all';$('all').classList.add('on');$('human').classList.remove('on')}
 list();view().catch(error)
}
for(const key of ['all','human','analytics'])$(key).onclick=()=>navigate(key)
$('back').onclick=()=>document.body.classList.remove('open')
$('clear').onclick=$('reset').onclick=()=>navigate('all')
$('info').onclick=()=>document.querySelector('dialog').showModal()
document.addEventListener('keydown',e=>{
 if(e.key==='/'&&!phone&&!document.querySelector('dialog').open&&!['INPUT','SELECT'].includes(e.target.tagName)){
 e.preventDefault();navigate('all');$('search').focus()
 }
})
async function act(op,text){
 if(busy)return
 busy=true;$('send').disabled=true;$('error').hidden=true
 const target=id
 try{
  await api('/'+target+'/'+op,{text})
  if(target===id){
   $('message').value=''
   if(op==='resume'||op==='take'){
    page='all';$('all').classList.add('on');$('human').classList.remove('on')
    $('status').value='';$('reason').value='';$('search').value='';filterLang=''
    snapshot=''
   }
  }
 }catch(e){error(e)}
 finally{busy=false;$('send').disabled=false;refresh()}
}
$('quick').onclick=e=>{if(e.target.closest('button'))act('messages',e.target.textContent)}
$('take').onclick=()=>act(state==='Human'?'resume':'take')
form.onsubmit=e=>{e.preventDefault();act(phone?'messages':'send',$('message').hidden?'STOP':$('message').value)}
const timer=setInterval(()=>{if(!document.hidden)refresh()},3500)
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()})
refresh()
