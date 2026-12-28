// Agents tab. Shows what the agents on the Mac have written. Using a draft fills the reply box or copies it. Sending stays with Michael.
const agentsDesk=(()=>{
 const box=$('#agentsDesk'),info={
  qualification:['Qualification','Works out which step each person is on and who is ready for a call.'],
  followup:['Follow-up','Writes the next reply for people waiting on you, or one nudge if they went quiet.'],
  outreach:['Outreach','Checks the To Contact list and writes first messages.'],
  systems:['Systems','Reads the numbers and finds what to fix next.']}
 let data=null,filter='',sig='',working=false,error=''
 const ago=t=>{if(!t)return 'Not run yet';const m=Math.max(0,Math.round((Date.now()-Date.parse(t))/6e4));return m<1?'Just now':m<60?m+' min ago':m<1440?Math.round(m/60)+' h ago':Math.round(m/1440)+' d ago'}
 const open=a=>data.items.filter(x=>x.status==='New'&&!x.stale&&(!a||x.agent===a))
 async function send(d){
  if(working)return
  working=true
  try{data=await post('/agents',d);error='';draw();return true}
  catch(e){error=e.message;if(d.op!=='status')feedback(e.message);draw()}
  finally{working=false}
 }
 function item(x){
  const f=x.facts||{},chips=[f.step,f.verdict].filter(Boolean),lead=rows.find(r=>r.id===x.lead)
  const button=(act,text,cls='')=>'<button data-item="'+x.id+'" data-act="'+act+'" class="'+cls+'">'+text+'</button>'
  const live=x.status==='New'&&!x.stale,reply=x.agent==='followup'&&x.body&&x.parent&&lead
  return '<div class="agentItem '+(live?'':'done')+'"><div class="agentTop"><b>'+esc(x.name||info[x.agent][0])+'</b><span>'+esc(info[x.agent][0])+(lead?' · '+esc(lead.platform):'')+' · '+ago(x.created)+'</span>'+(x.stale?'<em>Chat has moved on</em>':x.status!=='New'?'<em>'+({Used:'Used',Dismissed:'Dismissed',Note:x.agent==='qualification'?'Keep going':'No message needed'}[x.status]||esc(x.status))+'</em>':'')+'</div>'
   +'<h3>'+esc(x.title)+'</h3>'+(chips.length?'<div class="chips">'+chips.map(t=>'<i>'+esc(t)+'</i>').join('')+'</div>':'')+(x.why?'<p>'+esc(x.why)+'</p>':'')+(x.body?'<blockquote>'+esc(x.body)+'</blockquote>':'')
   +'<div class="agentActs">'+(live?(reply?button('reply','Put in reply box','go'):'')+(x.body?button('copy','Copy'):'')+button(x.agent==='systems'||x.agent==='qualification'?'used':'dismiss',x.agent==='systems'||x.agent==='qualification'?'Done':'Dismiss'):x.status!=='New'&&x.status!=='Note'&&!x.stale?button('restore','Bring back'):'')+(lead?button('lead','See chat'):'')+link(x.url,'Open')+'</div></div>'
 }
 function draw(){
  if(!data){box.innerHTML='<p class="empty">'+esc(error||'Loading agents…')+'</p>';return}
  const l=data.loop,busyAgent=data.agents.find(a=>a.running)
  $('#agents span').textContent=open().length
  const next=JSON.stringify([data,filter,error,rows.length,Math.floor(Date.now()/6e4)])
  if(next===sig)return
  sig=next
  const top=box.scrollTop,shown=data.items.filter(x=>!filter||x.agent===filter).sort((a,b)=>(b.status==='New'&&!b.stale)-(a.status==='New'&&!a.stale))
  box.innerHTML='<div class="loopBar '+(l.enabled?'on':'')+'"><div><h2>Agents</h2><p>'+(l.enabled?'The loop is on. It runs every '+(l.every<60?l.every+' minutes':l.every===60?'hour':l.every/60+' hours')+'.':'The loop is off.')+' '+(l.live?'Mac connected.':'Mac not connected.')+(l.live&&l.detail?' '+esc(l.detail):'')+'</p></div>'
   +'<label>Every <select id="agentEvery">'+[[30,'30 minutes'],[60,'hour'],[120,'2 hours'],[240,'4 hours']].map(([v,t])=>'<option value="'+v+'"'+(v===l.every?' selected':'')+'>'+t+'</option>').join('')+'</select></label><button data-loop="1" class="'+(l.enabled?'stop':'go')+'">'+(l.enabled?'Stop loop':'Start loop')+'</button></div>'
   +(error?'<p role="alert" class="agentError">'+esc(error)+'</p>':'')
   +'<div class="agentCards">'+data.agents.map(a=>'<div class="agentCard '+(a.running?'running ':'')+(a.enabled?'':'off')+'"><div class="agentTop"><b>'+info[a.agent][0]+'</b><strong>'+open(a.agent).length+'</strong></div><p>'+info[a.agent][1]+'</p><small class="'+(a.ok===0&&!a.running?'bad':'')+'">'+(a.running?'Working now':a.requested?(l.live?'Starting soon':'Waiting for the Mac'):ago(a.finished)+(a.detail?' · '+esc(a.detail):''))+'</small><div class="agentActs"><button data-run="'+a.agent+'"'+(a.requested||a.running?' disabled':'')+'>Run now</button><button data-switch="'+a.agent+'" role="switch" aria-checked="'+a.enabled+'">'+(a.enabled?'In the loop':'Paused')+'</button></div></div>').join('')+'</div>'
   +'<div class="agentFilter">'+[['','All'],...data.agents.map(a=>[a.agent,info[a.agent][0]])].map(([v,t])=>'<button data-filter="'+v+'" class="'+(v===filter?'on':'')+'">'+t+'</button>').join('')+'<span>Agents only write drafts. Nothing sends until you send it.</span></div>'
   +(shown.map(item).join('')||'<p class="empty">Nothing here yet. Press Run now on an agent.</p>')
  box.scrollTop=top
 }
 box.onchange=e=>{if(e.target.id==='agentEvery')send({op:'loop',on:data.loop.enabled,every:+e.target.value,changed:data.loop.changed})}
 box.onclick=async e=>{
  const b=e.target.closest('button');if(!b)return
  const d=b.dataset
  if(d.loop)return send({op:'loop',on:!data.loop.enabled,every:data.loop.every,changed:data.loop.changed})
  if(d.run)return send({op:'run',agent:d.run})
  if(d.switch)return send({op:'agent',agent:d.switch,on:!data.agents.find(a=>a.agent===d.switch).enabled})
  if('filter' in d){filter=d.filter;draw();return}
  const x=data.items.find(i=>i.id===d.item);if(!x)return
  const show=()=>{const r=rows.find(r=>r.id===x.lead);view=toContact(r)?'tocontact':'all';id=x.lead;target='';$('input').value='';render();$('main').classList.add('open')}
  if(d.act==='lead')return show()
  if(d.act==='copy'){try{await navigator.clipboard.writeText(x.body);feedback('Copied.')}catch{feedback('Copy did not work. Select the text and copy it.')}return}
  if(d.act==='reply'){
   // The status check also confirms the chat has not moved on since the page last loaded.
   if(!await send({op:'decide',id:x.id,status:'Used'}))return
   const fresh=data.items.find(i=>i.id===x.id)
   if(!fresh||fresh.stale)return feedback('This chat has moved on. Read the new message first.')
   sessionStorage.setItem('trades-draft:'+fresh.parent,x.body)
   await refresh(true);show();feedback('Draft is in the reply box. It has not been sent.');return
  }
  send({op:'decide',id:x.id,status:{used:'Used',dismiss:'Dismissed',restore:'New'}[d.act]})
 }
 const poll=()=>send({op:'status'})
 setInterval(()=>{if(view==='agents')poll()},5000);setInterval(()=>{if(view!=='agents'&&!document.hidden)poll()},60000);poll()
 return {show(){draw();poll()}}
})()
