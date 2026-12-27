const $=id=>document.getElementById(id), phone=window.demoRequest?location.search==='?chat':location.pathname==='/chat', form=document.querySelector('form')
let id=phone?location.hash.slice(1).split('.')[0]:'',rows=[],state='',last='',busy=false,loading=false,page='all',snapshot='',filterLang=''
let oldestFirst=false,revision=null,draftRevision=null,selectedDate=''
let currentChat=null, brands=[], toolContext=null, exactBrand=''
const openStates=new Set(['Waiting','Active','Human','Writing'])
function ageLabel(row){
 if(!openStates.has(row.state))return ''
 const mins=Math.max(0,Math.floor((Date.now()/1000-row.start)/60))
 const age=mins<1?'Just now':mins<60?mins+'m':Math.floor(mins/60)+'h '+mins%60+'m'
 return '<span class="age '+(mins>=120?'overdue':'')+'" title="Time since outreach">'+age+'</span>'
}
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
let liveDesk=false,health=null,operatorToken='',locked=false
const chatToken=phone?location.hash.slice(1).split('.').slice(1).join('.'):''
function demoBanner(){
 if(document.querySelector('.preview'))return
 const banner=document.createElement('div')
 banner.className='preview'
 banner.textContent='Interactive demo · Simulated TMS · Use fictional details only'
 if(!phone){
  const resetButton=document.createElement('button')
  resetButton.textContent='Reset demo'
  resetButton.onclick=async()=>{
   if(confirm('Reset the sample shipments in this browser?')){
    if(!window.demoRequest)await api('/reset',{})
    else await navigator.locks.request('dellivery-ndr:review:v1',()=>localStorage.removeItem('dellivery-ndr:review:v1'))
    location.reload()
   }
  }
  banner.append(resetButton)
 }
 document.body.prepend(banner)
}
if(window.demoRequest)demoBanner()
if(phone){document.body.className='phone';document.title='Dellivery · Delivery support'}
for(let s of ['Waiting','Active','Human','Writing','Rescued','Returned','Stopped','Closed']) $('status').add(new Option(statusNames[s]||s,s))
for(let [k,v] of Object.entries(titles)) $('reason').add(new Option(v,k))
function error(e){$('error').hidden=false;$('error').textContent=e.message}
async function api(path,data){
 const changed='This conversation changed. Check the latest message before replying.'
 if(window.demoRequest){
  const {status,body}=await window.demoRequest('/api/'+(phone?'chat':'ops')+path,data)
  if(status===409)throw Error(changed)
  if(status===422)throw Error('Offer delivery assistance only.')
  if(status!==200)throw Error('This sample chat is unavailable. Open it from the inbox in the same browser.')
  return body
 }
 const headers={'Content-Type':'application/json'}
 if(phone&&chatToken)headers['X-Chat-Token']=chatToken
 if(!phone&&operatorToken)headers['X-Ops-Token']=operatorToken
 const r=await fetch('/api/'+(phone?'chat':'ops')+path,{method:data?'POST':'GET',headers,body:JSON.stringify(data)})
 if(r.status===401&&!phone){
  operatorToken=''
  locked=true
  $('login').showModal()
  throw Error('Operator sign-in required.')
 }
 if(r.status===403)throw Error('This customer link is invalid or expired.')
 if(r.status===429)throw Error('Request limit reached. Please wait a minute.')
 if(r.status===409)throw Error(changed)
 if(!r.ok)throw Error(r.status===422?'Offer delivery assistance only.':r.status===404?'Conversation not found.':'Request failed. Check the connection and shipment status.')
 return r.json()
}
const pill=s=>'<span class="pill '+s+'">'+esc(statusNames[s]||s)+'</span>'
const colors=['#ede7ff;color:#6a40bf','#ffe8e6;color:#b63832','#e2f7ef;color:#12745a','#fff0cc;color:#986011','#e1eeff;color:#2b5db9']
const tint=name=>colors[({Wakefit:0,boAt:1,Plum:2,Bewakoof:3,Mamaearth:4})[name]??name.length%5]
function list(){
 const query=$('search').value.toLowerCase().trim()
 const hits=rows.filter(r=>(!exactBrand||r.brand===exactBrand)&&(!filterLang||r.lang===filterLang)&&(!$('status').value||r.state===$('status').value)&&(!$('reason').value||r.reason===$('reason').value)&&[r.brand,r.city,r.awb].join(' ').toLowerCase().includes(query))
 const open=hits.filter(r=>openStates.has(r.state))
 $('openCount').textContent=open.length
 $('recent').setAttribute('aria-pressed',String(!oldestFirst))
 $('oldest').setAttribute('aria-pressed',String(oldestFirst))
 if(oldestFirst)hits.splice(0,hits.length,...open.sort((a,b)=>a.start-b.start))
 $('count').textContent=hits.length
 $('queue').textContent=page==='human'?'Escalations':exactBrand|| (filterLang?languages[filterLang]:'Conversations')
 $('reset').hidden=!(query||$('status').value||$('reason').value||filterLang||exactBrand||oldestFirst)
 if(!hits.some(r=>r.id===id)){
  if(id&&document.body.classList.contains('open'))document.body.classList.remove('open')
  id=hits[0]?.id||'';$('message').value=''
 }
 $('list').innerHTML=hits.map(r=>'<button class="ticket '+(id===r.id?'active':'')+'" data-id="'+r.id+'"><span class="stamp" style="background:'+tint(r.brand)+'">'+esc(r.brand[0])+'</span><span class="fill"><span class="row between"><b>'+esc(r.brand)+'</b>'+pill(r.state)+'</span><small>'+esc(titles[r.reason])+' · '+esc(r.city)+'</small><span class="row between"><span class="code">'+esc(r.awb)+'</span>'+ageLabel(r)+'</span></span></button>').join('')||'<p style="padding:20px">No matching shipments</p>'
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
 const confirmation=c.confirmation
 $('hint').hidden=!['Human','Active','Waiting'].includes(state)
 $('hint').innerHTML='<b>'+icon('spark',15)+(confirmation?'Awaiting confirmation':state==='Human'?'Suggested next step':'Recovery plan')+'</b>'+(confirmation?'The customer can confirm or correct the proposal. No change has been submitted yet.':instructions[r.reason])
 const d=c.decision||{}
 const decision=d.retry?'Retry queued':d.clarifications?'Needs clarification':confirmation?'Awaiting customer approval':state==='Human'?'Operator review':state==='Writing'?'Submitting to TMS':d.action?'Recorded outcome':'Collecting details'
 const detail=[d.action?(actionLabels[d.action]||({'opt-out':'Opt out',address:'Address update'})[d.action]):'',d.date,d.slot,d.reminder?'Reminder sent':'',confirmation?(d.origin==='desk'?'Proposed by desk':'Proposed by assistant'):''].filter(Boolean).join(' · ')
 const review='<div class="review"><b>'+esc(decision)+'</b><small>'+esc(detail||titles[r.reason])+'</small></div>'
 const steps=c.events.map((e,i)=>{
 const label=i===0?'Delivery attempt failed':e.role==='system'?e.text:e.role==='agent'?(i===1?'Outreach sent':'Assistant replied'):e.role==='customer'?'Customer replied':'Desk replied'
 return '<div class="step">'+esc(label)+'<time>'+new Date(e.at*1000).toLocaleDateString('en-GB',{day:'numeric',month:'short'})+' · '+clock(e)+'</time></div>'
 }).join('')
 if(c.booking)fields.push(['Booked slot',formatDay(c.booking.date,'en')+' · '+c.booking.slot+' IST'])
 $('rail').innerHTML='<section><h2>'+icon('box',19)+'Shipment details</h2><div class="issue"><small>Failure reason</small><b>'+esc(titles[r.reason])+'</b></div>'+fields.map(([a,b])=>'<div class="field"><span>'+a+'</span><b>'+esc(b)+'</b></div>').join('')+'<div class="field">Status'+pill(state)+'</div>'+review+'</section><section><h2>'+icon('pulse',19)+'Activity timeline</h2>'+steps+'</section>'
}
function formatDay(date,lang){
 const locale={en:'en-IN',hinglish:'en-IN',hi:'hi-IN',ta:'ta-IN'}[lang]
 return new Intl.DateTimeFormat(locale,{weekday:'short',month:'short',day:'numeric',timeZone:'Asia/Kolkata'}).format(new Date(date+'T12:00:00+05:30'))
}
function suggestions(c){
 const quick=$('quick')
 const lang=c.language
 const text={
  en:['Yes','No','Pay online','Choose a delivery slot','Delivery booked'],
  hi:['हाँ','नहीं','ऑनलाइन भुगतान','डिलीवरी का समय चुनें','डिलीवरी तय हो गई'],
  ta:['ஆம்','இல்லை','ஆன்லைன்','விநியோக நேரத்தைத் தேர்ந்தெடுக்கவும்','விநியோகம் உறுதியானது'],
  hinglish:['Haan','Nahi','Online pay karna hai','Delivery ka time chunein','Delivery confirm ho gayi']
 }[lang]
 const reply=(label,message=label)=>'<button class="chip" data-reply="'+esc(message)+'">'+esc(label)+'</button>'
 const slotName=key=>({en:['Morning','Afternoon','Evening'],hi:['सुबह','दोपहर','शाम'],ta:['காலை','மதியம்','மாலை'],hinglish:['Subah','Dopahar','Shaam']})[lang][['morning','afternoon','evening'].indexOf(key)]
 let html=''
 if(c.booking){
  html='<div class="receipt">'+icon('check',24)+'<div><b>'+text[4]+'</b><br>'+formatDay(c.booking.date,lang)+' · '+slotName(c.booking.slot)+' IST</div></div>'
 }else if(c.confirmation){
  html=reply(text[0])+reply(text[1])
 }else{
  if(c.canPay)html+=reply(text[2])
  if(c.dates?.length){
   const todayIST=new Date(Date.now()+19800000).toISOString().slice(0,10)
   const date=[selectedDate,c.preferred,...c.dates.filter(d=>d>todayIST),...c.dates].find(d=>c.dates.includes(d))
   const days=c.dates.map(d=>'<button data-day="'+d+'" aria-pressed="'+(d===date)+'">'+formatDay(d,lang)+'</button>').join('')
   const slots=Object.entries(c.slots).map(([key,value])=>reply(slotName(key),date+' '+value)).join('')
   html+='<section class="picker"><div class="row between"><b>'+text[3]+'</b><small>IST</small></div><div class="days">'+days+'</div><div class="slots">'+slots+'</div></section>'
  }
 }
 quick.innerHTML=html
 quick.hidden=!html
 quick.onclick=e=>{
  const button=e.target.closest('button')
  if(!button||busy)return
  if(button.dataset.day){
   selectedDate=button.dataset.day
   suggestions(c)
   quick.querySelector('[aria-pressed=true]').focus()
  }else if(button.dataset.reply){
   selectedDate=''
   act('messages',button.dataset.reply)
  }
 }
}
async function view(){
 if(!id)return
 const old=id
 if(!phone&&!last.startsWith(id)){
   $('deskTools').hidden=true;currentChat=null;form.hidden=true;$('take').hidden=true;$('link').hidden=true
   $('events').textContent='';$('rail').textContent='';$('hint').hidden=true
   $('name').textContent='Loading shipment…';$('detail').textContent=''
   last=''
 }
 const c=await api('/'+id)
 if(old!==id)return
 state=c.state
 currentChat=c
 $('deskTools').hidden=phone||state==='Stopped'
 $('makeOffer').hidden=!(c.offers?.length)
 $('addNote').textContent='Private notes · '+(c.notes?.length||0)
 revision=c.revision
 const r=rows.find(r=>r.id===id)
 $('name').textContent=phone?'Dellivery · '+c.brand:c.brand
 $('avatar').innerHTML=phone?icon('box',21):esc(c.brand[0])
 if(!phone)$('avatar').style.cssText='background:'+tint(c.brand)
 $('detail').textContent=phone?c.awb+' · '+(statusNames[state]||state):c.awb+' · '+languages[r.lang]
 $('link').href=(window.demoRequest?'./?chat#':'/chat#')+id;$('link').hidden=phone||liveDesk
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
 const box=$('events'),stamp=id+c.events.length+state+(c.dates||[]).join()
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
const reportColumns=[
 ['brand','Brand'],['contacted','Contacted'],['rescued','Rescued'],['rate','Rescue %'],
 ['returned','Returns'],['open','Open'],['overdue','Open ≥ 2h'],['messages','Messages'],
 ['cost','Spend (INR)'],['perRescue','INR / rescue']
]
function brandTable(){
 const header=reportColumns.map(([,label])=>'<th scope="col">'+label+'</th>').join('')
 const body=brands.map(g=>{
  const cells=reportColumns.map(([key])=>{
   if(key==='brand')return '<th scope="row"><button data-key="brand" data-value="'+esc(g.brand)+'">'+esc(g.brand)+'</button></th>'
   let v=g[key]??'—'
   if(v!=='—'&&['cost','perRescue'].includes(key))v='₹'+Number(v).toFixed(2)
   if(key==='rate'&&v!=='—')v+='%'
   return '<td class="'+(key==='overdue'&&g.overdue?'late':'')+'">'+esc(v)+'</td>'
  }).join('')
  return '<tr>'+cells+'</tr>'
 }).join('')
 return '<section class="panel chart brandReport"><div class="row between"><h2>Brand performance</h2><button class="btn" id="exportReport">Export CSV</button></div><p>Select a brand to open its inbox. Rescues count accepted changes. Spend estimates cover outbound messages only.</p><div class="scrollTable"><table><thead><tr>'+header+'</tr></thead><tbody>'+body+'</tbody></table></div></section>'
}
function exportReport(){
 const quote=value=>{
  let text=String(value??'')
  if(/^[\s]*[=+@-]/.test(text))text="'"+text
  return '"'+text.replaceAll('"','""')+'"'
 }
 const data=[reportColumns.map(([,label])=>label),...brands.map(g=>reportColumns.map(([key])=>g[key]))]
 const csv=data.map(row=>row.map(quote).join(',')).join('\r\n')
 const url=URL.createObjectURL(new Blob(['\ufeff',csv],{type:'text/csv;charset=utf-8'}))
 const a=document.createElement('a')
 a.href=url
 a.download='rescue-brands-'+new Date().toISOString().slice(0,10)+'.csv'
 a.click()
 setTimeout(()=>URL.revokeObjectURL(url),3000)
}
const actionLabels={reattempt:'Reschedule delivery','payment-mode':'Switch to prepaid',rto:'Return to sender'}
function previewOffer(){
 const action=$('actionType').value
 $('deliveryFields').hidden=action!=='reattempt'
 $('previewAction').textContent=action==='reattempt'?
   formatDay($('deliveryDay').value,'en')+' · '+$('deliverySlot').value+' IST':
   action==='rto'?'Confirmation will return the parcel to the sender.':'On confirmation the TMS will send a payment link.'
}
function openTool(kind){
 if(!currentChat||busy)return
 const c=currentChat, note=kind==='note'
 toolContext={kind,id,revision:c.revision}
 $('toolTitle').textContent=note?'Private notes':'Propose a recovery action'
 $('target').textContent=c.brand+' · '+c.awb+' · '+languages[c.language]
 $('notePane').hidden=!note
 $('offerPane').hidden=note
 $('toolError').textContent=''
 $('applyTool').textContent=note?'Save private note':'Send for confirmation'
 if(note){
  $('memo').value=''
  $('history').innerHTML=[...c.notes].reverse().map(n=>'<article>'+esc(n.text)+'<time>'+esc(new Date(n.at*1000).toLocaleString())+'</time></article>').join('')
 }else{
  $('actionType').replaceChildren(...c.offers.map(k=>new Option(actionLabels[k],k)))
  $('deliveryDay').replaceChildren(...c.offerDates.map(day=>new Option(formatDay(day,'en'),day)))
  $('deliveryDay').selectedIndex=c.offerDates[0]===new Date(Date.now()+19800000).toISOString().slice(0,10)?1:0
  $('deliverySlot').selectedIndex=0
  previewOffer()
 }
 $('workspaceDialog').showModal()
 $(note?'memo':'actionType').focus()
}
$('makeOffer').onclick=()=>openTool('offer')
$('addNote').onclick=()=>openTool('note')
$('dismiss').onclick=()=>$('workspaceDialog').close()
for(const key of ['actionType','deliveryDay','deliverySlot'])$(key).onchange=previewOffer
$('applyTool').onclick=async()=>{
 if(busy||!toolContext)return
 const ctx=toolContext,note=ctx.kind==='note'
 const data=note?{text:$('memo').value.trim()}:{action:$('actionType').value,date:$('deliveryDay').value,slot:$('deliverySlot').value,revision:ctx.revision}
 if(note&&!data.text){$('toolError').textContent='Enter a note first.';return}
 if(ctx.id!==id){$('toolError').textContent='The selected shipment changed. Close and review it.';return}
 busy=true
 $('applyTool').disabled=true
 try{
  await api('/'+ctx.id+'/'+ctx.kind,data)
  $('workspaceDialog').close()
  snapshot=''
  if(!note){
   page='all';oldestFirst=false;exactBrand='';filterLang=''
   $('status').value='';$('reason').value='';$('search').value=''
   $('human').classList.remove('on');$('all').classList.add('on')
   $('message').value=''
  }
 }catch(e){$('toolError').textContent=e.message}
 finally{busy=false;$('applyTool').disabled=false;refresh()}
}
function systemReport(){
 if(!health)return ''
 const t=health.transport,w=health.workers
 const values=[['Unconfirmed writes',health.pending],['Reminder worker',w.maintenance||'On demand'],
  ['Polling',w.poll||'Off'],['Rate limits hit',health.limits]]
 if(t)values.push(['TMS budget',t.used+' / 30'],['Retries',t.retries],['Failed requests',t.failures],
  ['Accepted writes',t.writes],['Last TMS response',t.lastSuccess?clock({at:t.lastSuccess}):'Waiting'])
 return '<section class="panel chart brandReport"><div class="row between"><h2>System health</h2><span class="pill">'+(t?'Polling tenant':'Simulated desk')+'</span></div><p>Current process · '+Math.floor(health.uptime/60)+' min uptime. Pending writes reflect this desk only.</p><div class="vitals">'+values.map(([k,v])=>'<div><small>'+esc(k)+'</small><b>'+esc(v)+'</b></div>').join('')+'</div></section>'
}
function resolutionReport(){
 const times=rows.filter(r=>['Rescued','Returned'].includes(r.state)&&r.end>=r.start)
   .map(r=>r.end-r.start).sort((a,b)=>a-b)
 const percentile=q=>times.length?Math.ceil(times[Math.ceil(times.length*q)-1]/60)+' min':'—'
 const overdue=rows.filter(r=>['Waiting','Active','Writing','Human'].includes(r.state)&&Date.now()/1000-r.start>=7200)
 const values=[['Median',percentile(.5)],['90th percentile',percentile(.9)],
  ['Resolved within 2 hours',times.length?Math.round(100*times.filter(t=>t<=7200).length/times.length)+'%':'—'],
  ['Open for 2 hours or more',overdue.length]]
 return '<section class="panel chart brandReport"><h2>Resolution speed</h2><p>Time from first contact to an accepted rescue or return across '+times.length+' resolved shipments. Open shipments are counted separately.</p><div class="vitals">'+values.map(([k,v])=>'<div><small>'+k+'</small><b>'+v+'</b></div>').join('')+'</div></section>'
}

function analytics(){
 const sections=[['reason','Failure reasons','Choose a reason to inspect the affected shipments.',titles],['state','Conversation status','See which shipments still need attention.',statusNames],['lang','Language mix','Filter the inbox by the current conversation language.',languages],['brand','Brands','Compare shipment volume across brands.',{}]]
 $('insights').innerHTML=systemReport()+resolutionReport()+brandTable()+sections.map(([key,title,sub,labels])=>{
 const tally=new Map()
 for(const r of rows)tally.set(r[key],(tally.get(r[key])||0)+1)
 return '<section class="panel chart"><h2>'+title+'</h2><p>'+sub+'</p>'+[...tally].sort((a,b)=>b[1]-a[1]).map(([v,n])=>'<button class="bar" data-key="'+key+'" data-value="'+esc(v)+'"><span>'+esc(labels[v]||v)+'</span><span class="track"><i style="width:'+n*100/rows.length+'%"></i></span><b>'+n+'</b></button>').join('')+'</section>'
 }).join('')
}
async function refresh(){
 if(loading||busy||locked)return
 loading=true
 try{
 if(!phone){
 const d=await api('')
 health=d.health
 liveDesk=d.live
 if(d.resettable)demoBanner()
 const next=[d.version,d.total,Math.floor(Date.now()/60000),page==='analytics'?JSON.stringify(health):''].join('/')
 if(next!==snapshot){
  let cursor=d.next_page
  while(cursor){
   const chunk=await api('?page='+cursor)
   d.rows.push(...chunk.rows)
   cursor=chunk.next_page
  }
  d.rows=[...new Map(d.rows.map(row=>[row.id,row])).values()]
 }
 if(next!==snapshot){
 snapshot=next;rows=d.rows;brands=d.brands||[]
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
 oldestFirst=false
 page=key
 document.body.classList.remove('open')
 for(const k of ['all','human','analytics'])$(k).classList.toggle('on',key===k)
 $('work').hidden=key==='analytics'
 $('insights').hidden=key!=='analytics'
 $('status').value=key==='human'?'Human':field==='state'?value:''
 $('reason').value=field==='reason'?value:''
 $('search').value=''
 exactBrand=field==='brand'?value:''
 filterLang=field==='lang'?value:''
 if(key==='analytics')analytics()
 else{list();view().catch(error)}
}
function changeSort(oldest){
 oldestFirst=oldest
 list()
 $('list').scrollTop=0
 view().catch(error)
}
$('recent').onclick=()=>changeSort(false)
$('oldest').onclick=()=>changeSort(true)
$('insights').onclick=e=>{const b=e.target.closest('button');if(b?.id==='exportReport')exportReport();else if(b)navigate('all',b.dataset.key,b.dataset.value)}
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
 if(e.key==='/'&&!phone&&!document.querySelector('dialog[open]')&&!['INPUT','SELECT'].includes(e.target.tagName)){
 e.preventDefault();navigate('all');$('search').focus()
 }
})
$('message').addEventListener('input',()=>{
 if(!phone)return
 draftRevision=$('message').value.trim()?(draftRevision??revision):null
})
async function act(op,text,seen=revision){
 if(busy)return
 busy=true;$('send').disabled=true;$('error').hidden=true
 const target=id
 try{
  await api('/'+target+'/'+op,phone?{text,revision:seen}:{text})
  if(target===id){
   draftRevision=null
   $('message').value=''
   if(op==='resume'||op==='take'){
    page='all';$('all').classList.add('on');$('human').classList.remove('on')
    $('status').value='';$('reason').value='';$('search').value='';filterLang=''
    snapshot=''
   }
  }
 }catch(e){draftRevision=null;error(e)}
 finally{busy=false;$('send').disabled=false;refresh()}
}
$('take').onclick=()=>act(state==='Human'?'resume':'take')
form.onsubmit=e=>{e.preventDefault();act(phone?'messages':'send',$('message').hidden?'STOP':$('message').value,draftRevision??revision)}
$('loginForm').onsubmit=e=>{
 e.preventDefault()
 operatorToken=$('accessToken').value
 $('accessToken').value=''
 $('login').close()
 $('error').hidden=true
 locked=false
 refresh()
}
const timer=setInterval(()=>{if(!document.hidden)refresh()},3500)
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()})
refresh()
