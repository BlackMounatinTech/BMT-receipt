// Agents tab: a company chart. Michael at the top, his four agents, and the jobs under each one. Click an agent to see its work.
// Using a draft fills the reply box or copies it. Sending stays with Michael.
const agentsDesk=(()=>{
 const box=$('#agentsDesk'),team=[
  ['outreach','Outreach','Finds new people',[['Lead checker','Checks they fit the rules'],['Message writer','Writes the first message'],['Wording checker','Catches bad wording']]],
  ['followup','Follow-up','Keeps chats going',[['Reply writer','Answers people waiting on you'],['Nudge writer','One nudge if they go quiet'],['Wording checker','Catches bad wording']]],
  ['qualification','Qualification','Finds who is serious',[['Chat reader','Reads the whole chat'],['Step finder','Finds their playbook step'],['Call spotter','Flags who is ready for a call']]],
  ['systems','Systems','Makes it all run better',[['Number counter','Counts replies and calls'],['Fix finder','Picks what to fix next']]]]
 const face=(skin,hair,shirt)=>'<svg viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="24" fill="#e2efe8"/><path d="M8 45c1-10 8-13 16-13s15 3 16 13a24 24 0 0 1-32 0Z" fill="'+shirt+'"/><path d="M20 27h8v7a4 4 0 0 1-8 0Z" fill="'+skin+'"/><circle cx="24" cy="20" r="9" fill="'+skin+'"/><path d="M14.500 20c-1-8 4-12 9.500-12s10.500 4 9.500 12c-2-5-5-6.500-9.500-6.500s-7.500 1.500-9.500 6.500Z" fill="'+hair+'"/><circle cx="20.800" cy="21" r="1.100" fill="#27352f"/><circle cx="27.200" cy="21" r="1.100" fill="#27352f"/><path d="M21 24.500q3 2.500 6 0" fill="none" stroke="#27352f" stroke-width="1.200" stroke-linecap="round"/></svg>'
 const faces={michael:face('#e9bd98','#4a3426','#14644e'),outreach:face('#d9a57c','#2b211c','#3f7f9c'),followup:face('#f0c9a8','#a5673a','#b9773a'),qualification:face('#8d5b3e','#1d1714','#6d5f9c'),systems:face('#e4b48d','#7b7f7d','#5c6f68')}
 let data=null,picked='',sig='',working=false,error=''
 const open=a=>data.items.filter(x=>x.status==='New'&&!x.stale&&(!a||x.agent===a))
 async function send(d){
  if(working)return
  working=true
  try{data=await post('/agents',d);error='';draw();return true}
  catch(e){error=e.message;if(d.op!=='status')feedback(e.message);draw()}
  finally{working=false}
 }
 function item(x){
  const lead=rows.find(r=>r.id===x.lead),note=['systems','qualification'].includes(x.agent)
  const button=(act,text,cls='')=>'<button data-item="'+x.id+'" data-act="'+act+'" class="'+cls+'">'+text+'</button>'
  return '<div class="agentItem"><b>'+esc(x.name||x.title)+'</b>'+(x.name?'<p>'+esc(x.title)+'</p>':'')+(x.why?'<p class="soft">'+esc(x.why)+'</p>':'')+(x.body?'<blockquote>'+esc(x.body)+'</blockquote>':'')
   +'<div class="agentActs">'+(x.agent==='followup'&&x.body&&x.parent&&lead?button('reply','Put in reply box','go'):x.body&&!note?button('copy','Copy','go'):'')+(lead?button('lead','See chat'):'')+link(x.url,'Profile')+button(note?'used':'dismiss',note?'Done':'Dismiss')+'</div></div>'
 }
 function draw(){
  if(!data){box.innerHTML='<p class="empty">'+esc(error||'Loading agents…')+'</p>';return}
  $('#agents span').textContent=open().length
  if(view==='reports')reportsPage.show()
  const next=JSON.stringify([data,picked,error,rows.length])
  if(next===sig)return
  sig=next
  const l=data.loop,top=box.scrollTop,of=k=>data.agents.find(a=>a.agent===k),t=team.find(x=>x[0]===picked)
  const mood=a=>a.running?['work','Working']:a.requested?['work',l.live?'Starting':'Waiting for your Mac']:!a.enabled?['off','Paused']:a.ok===0?['bad','Had a problem']:['ok','Ready']
  let panel=''
  if(t){
   const a=of(picked),list=open(picked)
   panel='<div class="agentPanel"><div class="panelTop"><h2>'+t[1]+'</h2><button data-run="'+picked+'"'+(a.running||a.requested?' disabled':'')+'>Run now</button><button data-switch="'+picked+'">'+(a.enabled?'Pause':'Unpause')+'</button><button data-pick="" aria-label="Close">×</button></div>'
    +(a.ok===0?'<p class="agentError">'+esc(a.detail)+'</p>':'')+(list.map(item).join('')||'<p class="soft">Nothing for you right now.</p>')+'</div>'
  }
  box.innerHTML='<div class="loopBar"><span class="dot '+(!l.live?'bad':l.enabled?'work':'off')+'"></span><p>'+(!l.live?'Your Mac is not connected':l.enabled?'Agents are running on a loop':'Agents are off')+'</p><button data-loop="1" class="'+(l.enabled?'':'go')+'">'+(l.enabled?'Stop':'Start')+'</button></div>'
   +(error?'<p role="alert" class="agentError">'+esc(error)+'</p>':'')
   +'<div class="org"><div class="boss">'+faces.michael+'<div><b>Michael</b><small>Owner. You approve and send everything.</small></div></div><div class="teams">'
   +team.map(([k,name,does,jobs])=>{const a=of(k),m=mood(a),n=open(k).length
    return '<div class="team"><button class="head '+(k===picked?'picked':'')+'" data-pick="'+k+'" aria-expanded="'+(k===picked)+'">'+faces[k]+(n?'<i class="badge">'+n+'</i>':'')+'<b>'+name+'</b><small>'+does+'</small><span class="mood"><span class="dot '+m[0]+'"></span>'+m[1]+'</span></button><ul>'+jobs.map(([j,d])=>'<li><b>'+j+'</b><small>'+d+'</small></li>').join('')+'</ul></div>'}).join('')
   +'</div></div>'+panel
  box.scrollTop=top
 }
 box.onclick=async e=>{
  const b=e.target.closest('button');if(!b)return
  const d=b.dataset
  if(d.loop)return send({op:'loop',on:!data.loop.enabled,every:data.loop.every,changed:data.loop.changed})
  if(d.run)return send({op:'run',agent:d.run})
  if(d.switch)return send({op:'agent',agent:d.switch,on:!data.agents.find(a=>a.agent===d.switch).enabled})
  if('pick' in d){picked=d.pick===picked?'':d.pick;draw();if(picked)$('.agentPanel').scrollIntoView({behavior:'smooth',block:'nearest'});return}
  const x=data.items.find(i=>i.id===d.item);if(!x)return
  if(d.act==='lead')return openChat(x.lead)
  if(d.act==='copy'){try{await navigator.clipboard.writeText(x.body);feedback('Copied.')}catch{feedback('Copy did not work. Select the text and copy it.')}return}
  if(d.act==='reply'){
   // The status check also confirms the chat has not moved on since the page last loaded.
   if(!await send({op:'decide',id:x.id,status:'Used'}))return
   const fresh=data.items.find(i=>i.id===x.id)
   if(!fresh||fresh.stale)return feedback('This chat has moved on. Read the new message first.')
   sessionStorage.setItem('trades-draft:'+fresh.parent,x.body)
   await refresh(true);openChat(x.lead);feedback('Draft is in the reply box. It has not been sent.');return
  }
  send({op:'decide',id:x.id,status:{used:'Used',dismiss:'Dismissed'}[d.act]})
 }
 const poll=()=>send({op:'status'})
 setInterval(()=>{if(view==='agents')poll()},5000);setInterval(()=>{if(view!=='agents'&&!document.hidden)poll()},60000);poll()
 // True when the Follow-up agent read the latest message, or Michael dismissed its draft, and no reply is needed.
 return {show(){draw();poll()},settled:lid=>!!data?.items.some(x=>x.agent==='followup'&&x.lead===lid&&!x.stale&&['Note','Dismissed'].includes(x.status))}
})()
function openChat(lid){const r=rows.find(r=>r.id===lid);if(!r)return;view=toContact(r)?'tocontact':'all';id=lid;target='';$('input').value='';render();$('main').classList.add('open')}
