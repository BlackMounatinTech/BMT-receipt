const $=q=>document.querySelector(q),esc=s=>String(s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const link=(url,text)=>/^https:\/\//.test(url)?'<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(text)+' ↗</a>':''
let rows=[],view='active',id='',target='',last='',busy=false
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
 updateSend()
 $('#all span').textContent=rows.length;$('#active span').textContent=rows.filter(r=>answered(r)&&!r.cold).length;$('#cold span').textContent=rows.filter(r=>r.cold).length
 for(const tab of ['all','active','cold'])$('#'+tab).classList.toggle('on',view===tab)
 let q=$('input').value.toLowerCase().trim(),shown=rows.filter(r=>(view==='all'||(view==='cold'?r.cold:answered(r)&&!r.cold))&&[r.name,r.platform,r.trade,r.location,...r.messages.map(m=>m.body)].join(' ').toLowerCase().includes(q))
 if(view==='active')shown.sort((a,b)=>activityTime(b)-activityTime(a))
 if(!shown.some(r=>r.id===id)){id=shown[0]?.id||'';target=''}
 $('#list').innerHTML=shown.map(r=>'<button class="contact '+(r.id===id?'chosen':'')+'" data-lead="'+r.id+'">'+avatar(r)+'<div class="details"><b>'+esc(r.name)+'</b><small>'+esc(r.messages.at(-1).side==='out'?'You: ':'')+esc(r.messages.at(-1).body)+'</small></div></button>').join('')||'<div class="empty">No matching leads</div>'
}
function render(){
 list();let r=rows.find(x=>x.id===id),panel=$('article')
 if(!r){panel.innerHTML='<div class="empty"><strong>No conversations here</strong>'+(view==='cold'?'Leads you move here return to Active Leads when a new reply is recorded.':'Leads appear in Active Leads when a reply is recorded.')+'</div>';$('main').classList.remove('open');return}
 let ins=inbound(r),parent=ins.find(m=>m.id===target)||ins.at(-1);target=parent?.id||''
 let prev='',history=r.messages.map(m=>{
 let d=date(m.stamp),head=d!==prev?'<div class="date">'+esc(d)+'</div>':'';prev=d
 let outgoing=m.side==='out',quoted=outgoing&&ins.find(x=>x.id===m.parent),pending=['Queued','Waiting for Mac'].includes(m.status)
 let label=/visibility unconfirmed|absent from public/i.test(m.status)?'Submitted · visibility unconfirmed':m.status
 const manual=m.status==='Manual reply'
 const fallback=manual?'<button data-copy="'+m.id+'">Copy reply</button>'+link(m.url,'Open thread')+'<button data-confirmed="'+m.id+'">Mark sent</button>':pending?'<button data-take="'+m.id+'">Reply manually</button>':''
 if(m.status==='Waiting for Mac'&&sender==='blocked')label='Chrome blocked · unsent'
 return head+'<div class="msg '+m.side+(pending?' pending':'')+'"><div class="bubble">'+(quoted?'<blockquote>'+esc(quoted.body)+'</blockquote>':'')+esc(m.body)+'</div><div class="meta">'+(outgoing?esc(label):'<button data-reply="'+m.id+'">↩ Reply</button>')+fallback+(pending?'<button data-cancel="'+m.id+'">Cancel</button>':'')+'</div></div>'
 }).join('')
 let url=r.messages.at(-1).url||r.profile
 panel.innerHTML='<div class="person"><button class="back" aria-label="Back">‹</button>'+avatar(r)+'<div class="details"><b>'+esc(r.name)+'</b><small>'+esc([r.platform,r.trade,r.location].filter(Boolean).join(' · '))+'</small></div>'+link(url,'Open '+r.platform)+(parent?'<button id="moveLead">'+(r.cold?'Move to Active Leads':'Move to Cold Leads')+'</button>':'')+'</div><div id="history">'+history+'</div>'+(parent?'<form class="compose"><div class="quote"><b>Replying to '+esc(r.name)+'</b>'+esc(parent.body)+'</div><div class="sendrow"><textarea placeholder="Write a reply…" aria-label="Write a reply" maxlength="5000"></textarea><button class="primary" disabled>Queue reply ↗</button></div><div class="note">'+(sender==='blocked'?'Background Chrome access blocked. Queue a reply, then choose Reply manually.':sender==='offline'?'Mac offline. Replies will wait for reconnect.':'Queue each reply, then tap Send at the top.')+' <span id="error"></span></div></form>':'<div class="linkbar">No reply recorded yet. '+link(r.messages[0].proof,'View source')+'</div>')
 $('.back').onclick=()=>$('main').classList.remove('open')
 let h=$('#history');h.scrollTop=h.scrollHeight
 if(!parent)return
 $('#moveLead').onclick=async()=>{
  if(busy)return
  busy=true;$('#moveLead').disabled=true;updateSend()
  try{
   await post('/stage',{lead:r.id,cold:!r.cold,lastReply:ins.at(-1).id})
   const pending=r.messages.some(m=>['Queued','Waiting for Mac','Sending'].includes(m.status))
   feedback((r.cold?'Moved to Active Leads.':'Moved to Cold Leads.')+(pending?' Existing queued replies are unchanged.':''))
   if(view!=='all')$('main').classList.remove('open')
  }catch(e){feedback(e.message)}
  finally{busy=false;await refresh(true)}
 }
 const t=$('textarea'),draft='trades-draft:'+parent.id;t.value=sessionStorage.getItem(draft)||''
 t.oninput=()=>{sessionStorage.setItem(draft,t.value);$('.primary').disabled=!t.value.trim()||busy;t.style.height='50px';t.style.height=Math.min(140,t.scrollHeight+2)+'px'};t.oninput()
 $('form').onsubmit=async e=>{e.preventDefault();if(busy||!t.value.trim())return;busy=true;updateSend();t.disabled=true;$('.primary').disabled=true
 try{await post('/queue',{lead:r.id,parent:parent.id,body:t.value});sessionStorage.removeItem(draft);busy=false;await refresh(true)}
 catch(err){busy=false;updateSend();t.disabled=false;t.oninput();$('#error').textContent=err.message}}
}
async function post(path,data){let res=await fetch('/trades'+path,{method:'POST',headers:{'X-CSRF-Token':document.querySelector('meta[name=csrf]').content,'Content-Type':'application/json'},body:JSON.stringify(data)});if(!res.ok)throw Error(await res.json().catch(()=> 'Refresh and try again.'));return res.json()}
async function refresh(force=false){let res=await fetch('/trades/api');if(res.status===401){location.reload();return}if(!res.ok)throw Error('Inbox unavailable');$('header small').textContent='Trades CRM';let raw=await res.text();if(force||last!==raw){last=raw;rows=JSON.parse(raw);render()}}
document.onclick=async e=>{let b=e.target.closest('button');if(!b||busy)return
 if(['active','all','cold'].includes(b.id)){view=b.id;id=target=$('input').value='';$('main').classList.remove('open');render()}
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
 if(b.dataset.copy){
  const m=rows.flatMap(r=>r.messages).find(m=>m.id===b.dataset.copy)
  try{await navigator.clipboard.writeText(m.body);feedback('Reply copied.')}catch{feedback('Select and copy the message text.')}
 }
 if(b.dataset.cancel){try{await post('/cancel',{id:b.dataset.cancel});await refresh(true)}catch(err){alert(err.message)}}
}
$('input').oninput=render
let dispatching=false,online=false,notice,sender='unknown'
function feedback(msg){$('#feedback').textContent=msg;clearTimeout(notice);notice=setTimeout(()=>$('#feedback').textContent='',6500)}
function updateSend(){
 const msgs=rows.flatMap(r=>r.messages),n=msgs.filter(m=>m.status==='Queued').length,waiting=msgs.filter(m=>m.status==='Waiting for Mac').length,sending=msgs.some(m=>m.status==='Sending')
 const b=$('#sendAll')
 b.disabled=dispatching||!n||busy
 b.innerHTML=dispatching?'Sending…':n?'Send<span>'+n+'</span>':sending?'Sending…':waiting?(sender==='blocked'?'Blocked':'Waiting…'):'Send'
 b.title=n?'Send all '+n+' queued replies':waiting?'Waiting for your Mac':sending?'Processing replies':'No replies queued'
}
async function checkMac(){
 let next='offline'
 try{const response=await fetch('/trades/sender');if(response.ok)next=await response.json()}catch{}
 online=next!=='offline'
 if(sender!==next){
  sender=next
  if(!busy&&rows.length&&!$('textarea:focus'))render()
 }
}
$('#sendAll').onclick=async()=>{
 if(dispatching||busy)return
 const ids=rows.flatMap(r=>r.messages.filter(m=>m.status==='Queued').map(m=>m.id))
 if(!ids.length)return
 dispatching=true;updateSend()
 try{const n=await post('/dispatch',{ids});feedback(n+' '+(n===1?'reply':'replies')+(sender==='blocked'?' waiting. Chrome access is blocked.':online?' released for a browser check.':' waiting for your Mac to connect.'))}
 catch(e){feedback(e.message)}
 finally{dispatching=false;try{await refresh(true)}catch{feedback('Connection lost. Refresh to check status.')}updateSend()}
}
checkMac();setInterval(checkMac,30000)
refresh().catch(()=>{$('#list').textContent='Unable to load leads. Restart the local CRM.'});setInterval(()=>{if(!busy)refresh().catch(()=>{$('header small').textContent='Offline'})},6000)

$('#signout').onclick=async()=>{if(confirm('Sign out of Trades CRM?')){await post('/logout',{});location.reload()}}
