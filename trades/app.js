const $=q=>document.querySelector(q),esc=s=>String(s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const link=(url,text)=>/^https:\/\//.test(url)?'<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(text)+' ↗</a>':''
let rows=[],view='active',id='',target='',last='',busy=false
const ordinary=r=>!r.prospect&&(!r.category||r.category==='lead')
const toContact=r=>r.category==='to_contact',noteOf=r=>r.messages.find(m=>m.side==='note')
const posted=r=>noteOf(r)?.body.match(/posted (\d{4}-\d\d-\d\d)/)?.[1]||'9999',firstDM=r=>noteOf(r)?.body.split('FIRST MESSAGE READY TO SEND:\n')[1]?.trim()||''
const booked=r=>ordinary(r)&&!!r.brief&&!r.cold,home=r=>r.brief?'Active Prospects':'Active Leads'
const inbound=r=>r.messages.filter(m=>m.side==='in'),answered=r=>inbound(r).length>0
function avatar(r){
 let [color,mark]=({YouTube:['#e33232','▶'],Instagram:['#bb3c8f','◎'],Facebook:['#2374ea','f'],Skool:['#e59125','s']})[r.platform]||['#647675','•']
 let a=r.name.replace(/^@/,'').split(/[ ._/-]+/).filter(Boolean)
 return '<div class="avatar" style="background:'+['#d9eae5','#f6e6d6','#e3e7f8','#ede3f3','#e7ecd8'][parseInt(r.id[0],16)%5]+'">'+esc((a[0][0]+(a[1]?.[0]||a[0][1]||'')).toUpperCase())+'<i style="background:'+color+'">'+mark+'</i></div>'
}
function date(t){if(!t)return '';if(/^\d{8}$/.test(t))t=t.slice(0,4)+'-'+t.slice(4,6)+'-'+t.slice(6)+'T12:00:00';return /^\d{4}-/.test(t)?new Date(t).toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'}):t.split(';')[0]}
function activityTime(r){
 const t=String(r.messages.at(-1)?.stamp||'')
 if(/^\d{8}$/.test(t))return Date.parse(t.slice(0,4)+'-'+t.slice(4,6)+'-'+t.slice(6)+'T00:00:00Z')
 return Date.parse(t)||0
}
function list(){

 $('#prospects span').textContent=rows.filter(r=>r.prospect||booked(r)).length;$('#all span').textContent=rows.filter(ordinary).length;$('#tocontact span').textContent=rows.filter(toContact).length;$('#active span').textContent=rows.filter(r=>ordinary(r)&&answered(r)&&!r.cold&&!r.brief).length;$('#cold span').textContent=rows.filter(r=>ordinary(r)&&r.cold).length
 for(const tab of ['tocontact','all','active','cold','prospects','sales','analytics'])$('#'+tab).classList.toggle('on',view===tab)
 let q=$('input').value.toLowerCase().trim(),shown=rows.filter(r=>(view==='prospects'?r.prospect||booked(r):view==='tocontact'?toContact(r):ordinary(r)&&(view==='all'||(view==='cold'?r.cold:answered(r)&&!r.cold&&!r.brief)))&&[r.name,r.platform,r.trade,r.location,...Object.values(r.brief||{}),...r.messages.map(m=>m.body)].join(' ').toLowerCase().includes(q))
 if(view==='tocontact')shown.sort((a,b)=>posted(a).localeCompare(posted(b)))
 if(view==='active'||view==='prospects')shown.sort((a,b)=>activityTime(b)-activityTime(a))
 if(!shown.some(r=>r.id===id)){id=shown[0]?.id||'';target=''}
 $('#list').innerHTML=shown.map(r=>'<button class="contact '+(r.id===id?'chosen':'')+'" data-lead="'+r.id+'">'+avatar(r)+'<div class="details"><b>'+esc(r.name)+'</b><small>'+esc(r.messages.at(-1)?.side==='out'?'You: ':'')+esc(view==='tocontact'?[r.trade,r.location].filter(Boolean).join(' · '):r.messages.at(-1)?.body||'No messages recorded')+'</small></div></button>').join('')||'<div class="empty">No matching leads</div>'
}
// Sales Calls: practise with an Active Prospect. The phone runs on Michael's Mac and is only reloaded when he picks someone else.
// The script beside it comes from call_script.js. It follows the phone's call clock and keeps his ticks for the pain points and levers.
const PHONE='http://127.0.0.1:4318'
let callRecords=[],salesId='',practising=false,callSeconds=NaN,scriptSig='',pickSig=''
// Ticks are the pain points and levers he has hit on this call. Kept per person for 12 hours so a refresh does not lose them.
const tickMem={},tickKey=lid=>'bmt-ticks-'+lid
function getTicks(lid){
 if(tickMem[lid])return tickMem[lid]
 let a=[]
 try{const o=JSON.parse(localStorage.getItem(tickKey(lid))||'null');if(o&&Array.isArray(o.ids)&&Date.now()-o.t<432e5)a=o.ids.filter(x=>/^[pl]\d$/.test(x))}catch{/* nothing saved */}
 return tickMem[lid]=a
}
function setTicks(lid,a){
 tickMem[lid]=a
 try{a.length?localStorage.setItem(tickKey(lid),JSON.stringify({t:Date.now(),ids:a})):localStorage.removeItem(tickKey(lid))}catch{/* storage is off: ticks last until the page reloads */}
}
// Brings the checkboxes, counts and the line before the ask in step with the saved ticks, without rebuilding the script.
function syncTicks(){
 const r=rows.find(x=>x.id===salesId);if(!r||!window.callScript)return
 const set=new Set(getTicks(salesId)),g=callScript.gate(r,[...set])
 for(const c of document.querySelectorAll('#script [data-tick]'))c.checked=set.has(c.dataset.tick)
 for(const k of ['pains','levers'])for(const el of document.querySelectorAll('#script [data-count="'+k+'"]'))el.textContent=g[k][0]+' of '+g[k][1]
 const gate=$('#script [data-gate]'),open=$('#script [data-gate-open]')
 if(gate){gate.textContent=g.text;gate.classList.toggle('done',!g.open.length)}
 if(open){open.hidden=!g.open.length;open.textContent=g.open.length?'Still open: '+g.open.join(' · '):''}
}
addEventListener('message',e=>{
 if(e.origin!==PHONE||e.source!==$('#practicePhone').contentWindow||!e.data||e.data.lead!==salesId)return
 const was=practising
 practising=e.data.bmtPractice==='live'
 const s=e.data.seconds;callSeconds=practising&&typeof s==='number'&&s>=0&&s<=7200?s:NaN
 if(!was&&practising&&callSeconds<=3){setTicks(salesId,[]);syncTicks()}// a new practice call starts with a clean checklist
 markNow()
})
// Highlights the block of the script the call clock is in. It never scrolls by itself.
function markNow(){
 const st=window.callScript?.status(callSeconds)||{index:-1,clock:'0:00',pct:0,over:false,text:''},bar=$('#nowBar'),here=Math.min(st.index,4)
 bar.classList.toggle('idle',st.index<0);bar.classList.toggle('over',st.over)
 $('#nowClock').textContent=st.clock;$('#nowFill').style.width=st.pct+'%';$('#nowText').textContent=st.text;$('#nowGo').hidden=st.index<0
 for(const el of document.querySelectorAll('#script .cs-step')){const i=+el.dataset.step;el.classList.toggle('now',i===here);el.classList.toggle('past',here>=0&&i<here)}
}
// The iPhone is drawn at its real size and scaled to the room it has. Side by side the height decides and the column hugs the phone; stacked, the width decides.
function fitPhone(){
 const stage=$('#phoneStage'),wide=matchMedia('(min-width:1001px)').matches
 const k=Math.max(.4,Math.min(1,(stage.clientHeight-24)/880,wide?1:(stage.clientWidth-24)/421))
 $('#salesCalls').style.setProperty('--phoneCol',wide?Math.max(360,Math.round(421*k+56))+'px':'')
 $('#phoneScale').style.width=421*k+'px';$('#phoneScale').style.height=880*k+'px';$('#iphone').style.transform='scale('+k+')'
}
new ResizeObserver(fitPhone).observe($('#phoneStage'))
function renderSales(){
 const call=r=>callRecords.find(c=>c.lead===r.id),when=r=>call(r)?.stage==='Booked'?Date.parse(call(r).scheduled):NaN
 const order=r=>{const t=when(r);return !t?Infinity:t<Date.now()-36e5?1e15-t:t}
 const people=rows.filter(booked).sort((a,b)=>order(a)-order(b)||a.name.localeCompare(b.name))
 const label=r=>when(r)?new Date(when(r)).toLocaleString('en-US',{weekday:'short',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}):call(r)?.stage||'No call booked'
 if(!people.some(r=>r.id===salesId)&&!practising)salesId=people[0]?.id||''
 // The drop-down is rebuilt only when its choices change, so it is not closed under his finger by a background refresh.
 const pick=$('#salesPick'),opts=people.map(r=>[r.id,r.name+' · '+label(r)]),osig=JSON.stringify(opts)
 if(osig!==pickSig){pickSig=osig;pick.innerHTML=opts.map(([v,t])=>'<option value="'+esc(v)+'">'+esc(t)+'</option>').join('')||'<option value="">Nobody in Active Prospects yet</option>'}
 pick.value=salesId;pick.disabled=!people.length
 const r=people.find(r=>r.id===salesId),frame=$('#practicePhone')
 // Rebuild the script only when something it shows has changed, so scroll position and open sections survive a refresh.
 const sig=r?JSON.stringify([r.id,r.name,r.brief,r.plan,call(r)?.stage,call(r)?.scheduled]):''
 if(sig!==scriptSig){
  scriptSig=sig;$('#salesProfile').innerHTML=r?'<details class="profile"><summary><b>Their profile</b><span>'+esc([r.brief.trade,r.brief.location].join(' · '))+'</span></summary>'+briefCard(r)+'</details>':''
  $('#script').innerHTML=!r?'':window.callScript?callScript.html(r,call(r),{zone:Intl.DateTimeFormat().resolvedOptions().timeZone,ticks:getTicks(r.id)}):'<p class="empty">The call script did not load. Reload the page.</p>'
  markNow()
 }
 $('#salesPhone').hidden=!salesId
 if(salesId&&frame.dataset.lead!==salesId){
  const url=PHONE+'/phone.html?lead='+encodeURIComponent(salesId)
  practising=false;callSeconds=NaN;markNow();frame.dataset.lead=salesId;frame.src=url;$('#phoneWindow').href=url
 }
}
$('#salesPick').onchange=e=>{
 const v=e.target.value
 if(!v||v===salesId)return
 if(practising&&!confirm('Hang up this practice call and switch?')){e.target.value=salesId;return}
 salesId=v;practising=false;callSeconds=NaN;renderSales()
}
document.addEventListener('change',e=>{
 const c=e.target
 if(!c.matches||!c.matches('#script [data-tick]')||!salesId)return
 const set=new Set(getTicks(salesId));c.checked?set.add(c.dataset.tick):set.delete(c.dataset.tick)
 setTicks(salesId,[...set]);syncTicks()
})
const briefFields=[['location','Location'],['timezone','Time zone'],['trade','Trade'],['pain','Pain point'],['help','Helping with first']]
const briefCard=r=>r.brief?'<dl class="brief" aria-label="Prospect profile">'+briefFields.map(([k,label])=>'<div class="'+k+'"><dt>'+label+'</dt><dd>'+esc(r.brief[k])+'</dd></div>').join('')+'</dl>':''
function render(){
 document.body.classList.toggle('sales-open',view==='sales')
 $('#salesCalls').hidden=view!=='sales'
 list();if(view==='sales'){renderSales();return}
 let r=rows.find(x=>x.id===id),panel=$('article')
 $('main').classList.toggle('analytics',view==='analytics')
 if(view==='analytics'){
  panel.innerHTML='<div class="analytics-card"><h1>Free Guide Analytics</h1><p>See how people use your free construction business guide.</p><a class="report-link" href="https://analytics.google.com/analytics/web/?authuser=7#/analysis/a403761847p548831579/edit/Sv12BpeNTDWlSiFlI0qCrw" target="_blank" rel="noopener noreferrer">Open analytics report</a><ul><li><b>Chapter drop-off:</b> see where readers stop progressing through the guide.</li><li><b>Section reading time:</b> compare estimated active reading time and reader counts.</li><li><b>Visits and engagement:</b> use Google Analytics reports for traffic sources, devices, countries, video events and successful interest submissions.</li></ul><p class="muted">Sign in with your Black Mountain Technologies Google account. Collection began December 18, 2026. Reports may take 24–48 hours to populate. Visitors are anonymous and reading time is an estimate.</p><p>People who submit their details appear in <button id="showProspects" style="color:#14644e;text-decoration:underline">Active Prospects</button>.</p></div>'
  $('#showProspects').onclick=()=>{view='prospects';id=target='';render()};return
 }
 if(!r){panel.innerHTML='<div class="empty"><strong>No conversations here</strong>'+(view==='tocontact'?'Researched leads waiting for a first message appear here.':view==='cold'?'Leads you move here return to Active Leads when a new reply is recorded.':'Leads appear in Active Leads when a reply is recorded.')+'</div>';$('main').classList.remove('open');return}
 if(r.prospect){
  const p=r.prospect
  panel.innerHTML='<div class="person"><button class="back" aria-label="Back">‹</button>'+avatar(r)+'<div class="details"><b>'+esc(r.name)+'</b><small>Interested in the paid guide</small></div></div><div class="prospect-card"><h2>'+esc(p.name)+'</h2><dl><dt>Email</dt><dd>'+esc(p.email)+'</dd><dt>Phone</dt><dd>'+esc(p.phone||'Not provided')+'</dd><dt>Trade</dt><dd>'+esc(p.trade)+'</dd><dt>Submitted</dt><dd>'+esc(date(p.stamp))+'</dd><dt>Permission to contact</dt><dd>'+esc(p.consent)+'</dd></dl><p><a href="mailto:'+encodeURIComponent(p.email)+'">Email prospect ↗</a>'+(p.phone?'<a href="tel:'+encodeURIComponent(p.phone)+'">Call prospect ↗</a>':'')+'</p><p class="prospect-note">Submitted through the free guide. Interested prospect · no payment recorded. Replies happen in your email or phone app.</p></div>'
  $('.back').onclick=()=>$('main').classList.remove('open');return
 }
 let ins=inbound(r),parent=ins.find(m=>m.id===target)||ins.at(-1);target=parent?.id||''
 let prev='',history=r.messages.map(m=>{
 let d=date(m.stamp),head=d!==prev?'<div class="date">'+esc(d)+'</div>':'';prev=d
 let outgoing=m.side==='out',quoted=outgoing&&ins.find(x=>x.id===m.parent),pending=['Queued','Waiting for Mac'].includes(m.status)
 let label=/visibility unconfirmed|absent from public/i.test(m.status)?'Submitted · visibility unconfirmed':m.status
 const manual=m.status==='Manual reply'
 const fallback=manual?'<button data-copy="'+m.id+'">Copy reply</button>'+link(m.url,'Open thread')+'<button data-confirmed="'+m.id+'">Mark sent</button>':pending?'<button data-take="'+m.id+'">Reply manually</button>':''
 if(m.status==='Waiting for Mac')label='Waiting for Mac · unsent'
 return head+'<div class="msg '+m.side+(pending?' pending':'')+'"><div class="bubble">'+(quoted?'<blockquote>'+esc(quoted.body)+'</blockquote>':'')+esc(m.body)+'</div><div class="meta">'+(m.side==='note'?'Research note · not a reply':outgoing?esc(label):'<button data-reply="'+m.id+'">↩ Reply</button>')+fallback+(pending?'<button data-cancel="'+m.id+'">Cancel</button>':'')+'</div></div>'
 }).join('')
 let url=r.messages.at(-1)?.url||r.profile
 const old=$('#history'),keep=r.brief&&old?.dataset.for===r.id?old.scrollTop:null
 panel.innerHTML='<div class="person"><button class="back" aria-label="Back">‹</button>'+avatar(r)+'<div class="details"><b>'+esc(r.name)+'</b><small>'+esc((r.brief?[r.platform,r.brief.trade,r.brief.location]:[r.platform,r.trade,r.location]).filter(Boolean).join(' · '))+'</small></div>'+link(url,'Open '+r.platform)+'<button id="cycleHistory">Reports</button>'+(parent?'<button id="moveLead">'+(r.cold?'Move to '+home(r):'Move to Cold Leads')+'</button>':'')+'</div><div id="history" data-for="'+r.id+'">'+briefCard(r)+history+'</div>'+(parent?'<form class="compose"><div class="quote"><b>Replying to '+esc(r.name)+'</b>'+esc(parent.body)+'</div><div class="sendrow"><textarea placeholder="Write a reply…" aria-label="Write a reply" maxlength="5000"></textarea><button class="primary" disabled>Queue reply ↗</button></div><div class="note">Send and Check copy commands. Paste them into ChatGPT to run them. <span id="error"></span></div></form>':'<div class="linkbar">'+(toContact(r)?'Not contacted yet. '+(firstDM(r)?'<button class="copydm" data-firstdm="'+r.id+'">Copy first message</button> ':''):'No reply recorded yet. ')+link(r.messages[0]?.proof||r.profile,'View source')+'</div>')
 $('.back').onclick=()=>$('main').classList.remove('open')
 let h=$('#history');h.scrollTop=keep??(toContact(r)||(r.brief&&view==='prospects')?0:h.scrollHeight)
 if(!parent)return
 $('#moveLead').onclick=async()=>{
  if(busy)return
  busy=true;$('#moveLead').disabled=true;
  try{
   await post('/stage',{lead:r.id,cold:!r.cold,lastReply:ins.at(-1).id})
   const pending=r.messages.some(m=>['Queued','Waiting for Mac','Sending'].includes(m.status))
   feedback((r.cold?'Moved to '+home(r)+'.':'Moved to Cold Leads.')+(pending?' Existing queued replies are unchanged.':''))
   if(view!=='all')$('main').classList.remove('open')
  }catch(e){feedback(e.message)}
  finally{busy=false;await refresh(true)}
 }
 const t=$('textarea'),draft='trades-draft:'+parent.id;t.value=sessionStorage.getItem(draft)||''
 t.oninput=()=>{sessionStorage.setItem(draft,t.value);$('.primary').disabled=!t.value.trim()||busy;t.style.height='50px';t.style.height=Math.min(140,t.scrollHeight+2)+'px'};t.oninput()
 $('form').onsubmit=async e=>{e.preventDefault();if(busy||!t.value.trim())return;busy=true;t.disabled=true;$('.primary').disabled=true
 try{await post('/queue',{lead:r.id,parent:parent.id,body:t.value});sessionStorage.removeItem(draft);busy=false;await refresh(true)}
 catch(err){busy=false;t.disabled=false;t.oninput();$('#error').textContent=err.message}}
}
async function post(path,data){let res=await fetch('/trades'+path,{method:'POST',headers:{'X-CSRF-Token':document.querySelector('meta[name=csrf]').content,'Content-Type':'application/json'},body:JSON.stringify(data)});if(!res.ok)throw Error(await res.json().catch(()=> 'Refresh and try again.'));return res.json()}
const milestones=['Outreach','First reply','Guide sent','Call offered','Call interest','Call booked','Call held','First paying client','Helped client','Systems built','Second client']
const callLevels={Offered:4,Declined:4,Interested:5,Booked:6,'No show':6,Cancelled:4,Completed:7,Paid:8,'Helped client':9,'Systems built':10}
let progressVersion=0,shownLevel=-1
function showLevels(calls){
 const buyers=rows.filter(ordinary)
 const sent=buyers.flatMap(r=>r.messages.filter(m=>m.side==='out'&&!/queued|pending|waiting|manual reply|cancel|fail|hold|unconfirmed|sending|draft/i.test(m.status)))
 const base=sent.some(m=>m.body.includes('blackmountaintech.ca/education/free-guide-7c42'))?3:buyers.some(answered)?2:sent.length?1:0
 const highest=calls.reduce((n,c)=>Math.max(n,callLevels[c.stage]||0),base)
 // Post-sale stages include payment. Count each buyer once and unlock in order.
 const paid=new Set(calls.filter(c=>callLevels[c.stage]>=8&&c.lead).map(c=>c.lead))
 const level=highest===10&&paid.size>=2?11:highest
 if(level===shownLevel)return
 shownLevel=level
 $('#rank small').textContent='LEVEL '+level+' / '+milestones.length
 $('#rank strong').textContent=milestones[level-1]||'Getting started'
 $('#nextLevel').textContent=milestones[level]?'Next · '+milestones[level]:'All levels reached'
 $('#steps').innerHTML=milestones.map((label,i)=>'<li '+(i+1===level?'aria-current="step"':i<level?'class="done"':'')+'><b>'+(i+1)+'</b>'+label+'</li>').join('')
 $('#levels').hidden=false
}
$('#rank').onclick=()=>$('#calls').click()
async function updateLevels(){
 const version=++progressVersion
 try{
  const response=await fetch('/trades/calls')
  if(!response.ok)return
  const calls=await response.json()
  if(version===progressVersion){showLevels(calls);const changed=JSON.stringify(calls)!==JSON.stringify(callRecords);callRecords=calls;if(changed&&view==='sales')renderSales()}
 }catch{/* Keep the inbox usable if the calendar is offline. */}
}
async function refresh(force=false){
 let responses=await Promise.all([fetch('/trades/api'),fetch('/trades/prospects')]);
 if(responses.some(r=>r.status===401)){location.reload();return}
 if(responses.some(r=>!r.ok))throw Error('Inbox unavailable');
 let [leads,prospects]=await Promise.all(responses.map(r=>r.json()));
 const combined=[...leads,...prospects.map(p=>({id:p.id,name:p.name,platform:'Guide',trade:p.trade,location:'',profile:'',cold:false,prospect:p,messages:[{side:'in',body:'Interested in the paid '+p.trade+' guide',stamp:p.stamp}]}))]
 const raw=JSON.stringify(combined);$('header small').textContent='Trades CRM';if(force||last!==raw){last=raw;rows=combined;render()}
 updateLevels()
}
document.onclick=async e=>{let b=e.target.closest('button');if(!b||busy)return
 if(['tocontact','active','all','cold','prospects','sales','analytics'].includes(b.id)){view=b.id;id=target=$('input').value='';$('main').classList.remove('open');render()}
 if(b.hasAttribute('data-clear')&&salesId){setTicks(salesId,[]);syncTicks()}
 if(b.id==='nowGo')document.querySelector('#script .cs-step.now')?.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'start'})
 if(b.dataset.lead){id=b.dataset.lead;target='';$('main').classList.add('open');render()}
 if(b.dataset.reply){target=b.dataset.reply;render();$('textarea').focus()}
 if(b.dataset.take||b.dataset.confirmed){
  const take=!!b.dataset.take
  if(!confirm(take?'Remove this reply from automatic sending and copy it for manual sending?':'Have you sent this exact reply in the original thread?'))return
  const mid=b.dataset.take||b.dataset.confirmed
  const m=rows.flatMap(r=>r.messages).find(m=>m.id===mid)
  try{
   await post('/manual',{action:take?'take':'confirm',id:mid})
   if(take){try{await navigator.clipboard.writeText(m.body);feedback('Copied. Open thread and paste your reply.')}catch{feedback('Use Copy reply, then Open thread.')}}
  }catch(e){feedback(e.message)}
  await refresh(true)
 }
 if(b.dataset.firstdm){
  try{await navigator.clipboard.writeText(firstDM(rows.find(r=>r.id===b.dataset.firstdm)));feedback('First message copied.')}catch{feedback('Select and copy the message text.')}
 }
 if(b.dataset.copy){
  const m=rows.flatMap(r=>r.messages).find(m=>m.id===b.dataset.copy)
  try{await navigator.clipboard.writeText(m.body);feedback('Reply copied.')}catch{feedback('Select and copy the message text.')}
 }
 if(b.dataset.cancel){try{await post('/cancel',{id:b.dataset.cancel});await refresh(true)}catch(err){alert(err.message)}}
}
$('input').oninput=render
let notice
function feedback(msg){$('#feedback').textContent=msg;clearTimeout(notice);notice=setTimeout(()=>$('#feedback').textContent='',6500)}
refresh().catch(()=>{$('#list').textContent='Unable to load leads. Restart the local CRM.'});setInterval(()=>{if(!busy)refresh().catch(()=>{$('header small').textContent='Offline'})},6000)


// The dialog edits a single buyer's current strategy call, independently of the message queue.
{
 const dialog=$('#callsPanel'),buyer=$('#callBuyer'),stage=$('#callStage'),time=$('#callTime'),note=$('#callNote'),result=$('#callResult')
 let records=[],day=new Date(),people=new Map(),week=false
 const editor=$("#callEditor")
 let previousDay
 const dateBar=$('#pickDate'),hourBar=$('#pickHour')
 function sliders(){
  const picked=time.value?new Date(time.value):day
  const clock=time.value.split('T')[1]||'09:00'
  const [h,m]=clock.split(':').map(Number)
  dateBar.max=new Date(picked.getFullYear(),picked.getMonth()+1,0).getDate()
  dateBar.value=picked.getDate()
  hourBar.value=h*60+m
  const label=picked.toLocaleDateString('en-US',{weekday:'short',month:'short',day:'numeric',year:'numeric'})
  const hour=(h%12||12)+':'+pad(m)+(h<12?' AM':' PM')
  dateBar.setAttribute('aria-valuetext',label)
  hourBar.setAttribute('aria-valuetext',hour)
  $('#pickDateLabel').textContent=label
  $('#pickHourLabel').textContent=hour
  $('#pickCall').hidden=time.disabled
 }
 function choose(d,clock){
  day=d
  if(!time.disabled){
   time.value=local(d).slice(0,11)+(clock||time.value.split('T')[1]||'09:00')
   result.textContent='Save call to confirm changes'
  }
  renderCalendar()
 }
 dateBar.oninput=()=>{const d=time.value?new Date(time.value):day;choose(new Date(d.getFullYear(),d.getMonth(),+dateBar.value))}
 hourBar.oninput=()=>choose(time.value?new Date(time.value):day,pad(Math.floor(hourBar.value/60))+':'+pad(hourBar.value%60))
 time.oninput=()=>{if(time.value){day=new Date(time.value);renderCalendar()}}
 $('#weekMode').onclick=()=>{week=true;renderCalendar()}
 $('#monthMode').onclick=()=>{week=false;renderCalendar()}
 $('#todayCalls').onclick=()=>{day=new Date();renderCalendar()}
 const pad=n=>String(n).padStart(2,'0')
 const local=d=>[d.getFullYear(),pad(d.getMonth()+1),pad(d.getDate())].join('-')+'T'+pad(d.getHours())+':'+pad(d.getMinutes())
 const item=()=>records.find(r=>r.lead===buyer.value)
 function adjust(){
  time.required=stage.value==='Booked'
  time.disabled=['Offered','Interested','Declined'].includes(stage.value)
  sliders()
 }
 function edit(){
  const r=item()
  stage.value=r?.stage||'Booked'
  time.value=r?.scheduled?local(new Date(r.scheduled)):r?'':local(previousDay||day).slice(0,11)+'09:00'
  note.value=r?.note||''
  result.textContent=''
  if(r?.scheduled)day=new Date(r.scheduled)
  adjust();renderCalendar()
 }
 function renderCalendar(){
  const booked=records.filter(r=>r.stage==='Booked')
  $('#callStats').textContent='Current stages · '+[...stage.options].map(o=>o.value+' '+records.filter(r=>r.stage===o.value).length).join(' · ')
  sliders()
  const year=day.getFullYear(),month=day.getMonth(),grid=$('#days')
  const monday=d=>(d.getDay()+6)%7
  const start=week?day.getDate()-monday(day):1
  const end=week?start+6:new Date(year,month+1,0).getDate()
  const short=i=>new Date(year,month,i).toLocaleDateString('en-US',{month:'short',day:'numeric'})
  $('#monthName').textContent=week?short(start)+' – '+short(end)+', '+new Date(year,month,end).getFullYear():day.toLocaleDateString('en-US',{year:'numeric',month:'long'})
  for(const [sel,active] of [['#weekMode',week],['#monthMode',!week]]){
   $(sel).classList.toggle('selected',active)
   $(sel).setAttribute('aria-pressed',active)
  }
  for(const dir of ['prev','next'])$('#'+dir+'Month').setAttribute('aria-label',(dir==='prev'?'Previous ':'Next ')+(week?'week':'month'))
  grid.classList.toggle('week',week)
  grid.innerHTML='Mon Tue Wed Thu Fri Sat Sun'.split(' ').map(s=>'<span>'+s+'</span>').join('')+'<i></i>'.repeat(week?0:monday(new Date(year,month,1)))
  const on=d=>booked.filter(r=>local(new Date(r.scheduled)).slice(0,10)===local(d).slice(0,10))
  booked.sort((a,b)=>Date.parse(a.scheduled)-Date.parse(b.scheduled))
  const hour=r=>new Date(r.scheduled).toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit'})
  $('#agendaDay').textContent=day.toLocaleDateString('en-US',{weekday:'long',month:'short',day:'numeric'})
  for(let i=start;i<=end;i++){
   const d=new Date(year,month,i),b=document.createElement('button'),count=on(d).length
   const number=document.createElement('b')
   number.textContent=d.getDate()
   b.append(number)
   b.classList.toggle('today',d.toDateString()===new Date().toDateString())
   if(count){
    const first=on(d)[0],chip=document.createElement('em')
    chip.textContent='✓ '+hour(first)+' '+(count>1?'+'+(count-1):(people.get(first.lead)||'Call').split(' · ')[0])
    b.append(chip)
   }
   b.title=d.toDateString()+' · '+count+' booked'
   b.setAttribute('aria-label',b.title)
   b.classList.toggle('booked',count>0)
   b.classList.toggle('selected',day.getDate()===i)
   b.onclick=()=>{day=d;renderCalendar()}
   grid.append(b)
  }
  while(grid.children.length%7)grid.append(document.createElement('i'))
  function listing(el,items,empty){
   el.textContent=items.length?'':empty
   for(const r of items){
    const b=document.createElement('button')
    b.textContent=(r.scheduled?new Date(r.scheduled).toLocaleString()+' · ':'')+people.get(r.lead)+' · '+r.stage
    if(el.id==='agenda')b.textContent=hour(r)+'   ·   '+people.get(r.lead)
    b.onclick=()=>openEditor(r.lead)
    el.append(b)
   }
  }
  listing($('#agenda'),on(day),'No calls scheduled')
  listing($('#allCalls'),records,'No calls recorded yet.')
 }
 function move(dir){
  day=week?new Date(day.getFullYear(),day.getMonth(),day.getDate()+dir*7):new Date(day.getFullYear(),day.getMonth()+dir,1)
  renderCalendar()
 }
 $('#prevMonth').onclick=()=>move(-1)
 $('#nextMonth').onclick=()=>move(1)
 $('#closeCalls').onclick=()=>dialog.close()
 function openEditor(lead){
  previousDay=day
  buyer.value=lead
  edit()
  editor.showModal()
 }
 $('#newCall').onclick=()=>openEditor(people.has(id)&&!records.some(r=>r.lead===id)?id:'')
 $('#cancelCall').onclick=()=>editor.close()
 editor.onclose=()=>{day=previousDay;renderCalendar()}
 buyer.onchange=edit
 stage.onchange=()=>{adjust();if(stage.value==='Booked'&&!time.value)choose(day)}
 $('#calls').onclick=async()=>{
  try{
   const response=await fetch('/trades/calls')
   if(!response.ok)throw Error()
   records=await response.json()
   people=new Map(rows.filter(r=>ordinary(r)||r.prospect).map(r=>[r.id,r.name+' · '+r.platform]).sort((a,b)=>a[1].localeCompare(b[1])))
   buyer.replaceChildren(new Option("Select a buyer",""),...Array.from(people,([key,label])=>new Option(label,key)))
   const upcoming=records.filter(r=>r.stage==='Booked'&&new Date(r.scheduled)>=new Date()).sort((a,b)=>Date.parse(a.scheduled)-Date.parse(b.scheduled))[0]
   day=upcoming?new Date(upcoming.scheduled):new Date();week=false
   $('#callZone').textContent=Intl.DateTimeFormat().resolvedOptions().timeZone.replaceAll('_',' ')
   renderCalendar();dialog.showModal()
  }catch{feedback('Could not open calls. Refresh and try again.')}
 }
 $('#editCall').onsubmit=async e=>{
  e.preventDefault()
  const dt=time.disabled||!time.value?null:new Date(time.value)
  if(dt&&local(dt)!==time.value){result.textContent='Invalid local time.';return}
  const data={lead:buyer.value,stage:stage.value,scheduled:dt?dt.toISOString():'',note:note.value,updated:item()?.updated||''}
  $('#saveCall').disabled=true
  try{
   records=await post('/calls',data)
   progressVersion++;showLevels(records)
   if(dt)day=dt
   renderCalendar()
   if(buyer.value===data.lead){previousDay=day;editor.close()}
  }catch(err){result.textContent=err.message}
  finally{$('#saveCall').disabled=false}
 }
}

;(()=>{
 const dlg=$('#cycles'), state=$('#cycleState'), reports=$('#cycleReports')
 let lead='',data=[],seq=0
 const stamp=s=>new Date(s).toLocaleString()
 function draw(){
  let rows=data.filter(r=>!$('#cycleFilter').value||r.phase===$('#cycleFilter').value)
  reports.innerHTML=rows.map(r=>{
   const d=r.details
   return '<article><b>#'+r.cycle+' · '+esc(r.phase)+' · '+esc(r.result)+'</b><small>'+stamp(r.started)+' – '+stamp(r.finished)+'</small>'+
   Object.entries({what:'Outcome',why:'Why',improve:'Improvement',next:'Next step',audit:'Playbook review'}).map(([k,v])=>d[k]?'<p><strong>'+v+'</strong> '+esc(String(d[k]))+'</p>':'').join('')+
   '<small>CRM changes during stage · '+r.events.length+'</small>'+r.events.map(m=>'<div>'+esc(m.name)+' · '+esc(m.status)+'</div>').join('')+'</article>'
  }).join('')||'<p>No matching stage reports yet.</p>'
 }
 const form=$('#stageForm'),audit=$('#stageAudit')
 const fields={what:'What happened?',why:'Why?',improve:'What could improve?',next:'Next step',audit:'Evidence checked and gaps'}
 $('#reportFields').innerHTML=Object.entries(fields).map(([k,v])=>'<label>'+v+'<textarea style="display:block;width:100%;margin:5px 0 10px;padding:8px;border:1px solid #ccd9d2;border-radius:8px" rows="2" maxlength="1200" required name="'+k+'"></textarea></label>').join('')
 let current=null, before=null
 async function update(op='status'){
  let ticket=++seq
  try{
   const s=await post('/cycles',{op,lead,before,token:current?.token,events:current?.events,verified:audit.checked,report:Object.fromEntries(new FormData(form))})
   if(ticket!==seq)return
   if(current?.token!==s.token)form.reset()
   if(JSON.stringify(current?.events)!==JSON.stringify(s.events))audit.checked=false
   current=s
   state.textContent=(s.running?'Awaiting manual work':'Stopped')+' · Cycle '+s.cycle+' · '+s.stage+(s.started?' · Started '+stamp(s.started):'')
   $('#goCycle').disabled=s.running||!!lead
   $('#stopCycle').disabled=!s.running
   form.hidden=!s.running||!!lead
   $('#eventCount').textContent=s.events.length+' CRM changes since stage start'
   $('#eventList').innerHTML=s.events.map(m=>'<div>'+esc(m.name)+' · '+esc(m.status)+'</div>').join('')
   data=s.reports;draw()
   $('#olderCycles').disabled=data.length<30
   $('#newCycles').disabled=!before
  }catch(e){state.textContent=e.message+' Refresh changes to retry.';$('#goCycle').disabled=true}
 }
 function open(l=''){lead=l;before=null;$('#cycleFilter').value='';reports.textContent='';form.hidden=true;$('#goCycle').disabled=true;dlg.querySelector('h2').textContent=l?'Lead reports':'Automation';dlg.showModal();update()}
 $('#cyclesOpen').onclick=()=>open()
 document.addEventListener('click',e=>{if(e.target.id==='cycleHistory')open(id)})
 $('#closeCycle').onclick=()=>dlg.close()
 $('#cycleFilter').onchange=draw
 $('#goCycle').onclick=()=>update('go')
 $('#stopCycle').onclick=()=>update('stop')
 $('#refreshCycle').onclick=()=>update()
 $('#olderCycles').onclick=()=>{before=data.at(-1).id;update()}
 $('#newCycles').onclick=()=>{before=null;update()}
 $('#holdCycle').onclick=()=>{if(form.reportValidity())update('hold')}
 form.onsubmit=e=>{e.preventDefault();before=null;update('finish')}
 $('#briefCycle').onclick=async()=>{
  const task={'Outreach':'45 minutes of new qualified Instagram then Facebook outreach only','Check':'Full Check including cold leads, requests and public replies. No sends','Follow-up':'Review active and cold follow-ups, prepare eligible replies for approval. No sending without separate authorization'}[current.stage]
  const brief='BMT cycle '+current.cycle+' · '+task+'. Read handoff first and apply current guardrails. Use "BMT Trades CRM/cycle_digest.py" --stage first. Stop if inactive or stage/cycle differs. Use --lead ID for history, --index for local matching. Check STOP before each action. After syncing, recheck --stage, reconcile events and submit --report finish via stdin JSON {token,events,verified:true,report:{what,why,improve,next,audit}} using exact returned token and events. Use --report hold for gaps. Stop after this stage.'
  try{await navigator.clipboard.writeText(brief);state.textContent='Brief copied. Paste into your active Codex chat.'}catch{window.prompt('Copy brief',brief)}
 }
})()
