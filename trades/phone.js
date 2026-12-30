// Michael's phone page: pick a person, call them with the call sheet open, do a mock call, or practice objections alone.
// The mock call lives in mock_call.js. This page only reads the CRM. Nothing here is saved to the calendar, so a rehearsal can never look like a real call.
(function(root,factory){if(typeof module==='object'&&module.exports)module.exports=factory(require('./call_script.js'));else{root.phoneCalls=factory(root.callScript);root.phoneCalls.start()}})(typeof self!=='undefined'?self:this,function(cs){
 const esc=cs.esc,list=a=>Array.isArray(a)?a:[]
 // Booked calls first by time, then the other Active Prospects. Finished and missed calls stay out.
 function people(rows,calls,now){
  const byLead=new Map(calls.map(c=>[c.lead,c])),booked=[],rest=[]
  for(const r of rows){
   const call=byLead.get(r.id),live=call&&call.stage==='Booked'&&Date.parse(call.scheduled)>now-3*3600e3
   if(live)booked.push({lead:r,call})
   else if(!r.client&&!r.cold&&r.brief)rest.push({lead:r,call:call&&(cs.suggested(call,now)?call:{...call,scheduled:''})})
  }
  booked.sort((a,b)=>Date.parse(a.call.scheduled)-Date.parse(b.call.scheduled))
  const at=e=>cs.suggested(e.call,now)||Infinity
  rest.sort((a,b)=>at(a)===at(b)?0:at(a)-at(b))
  return {booked,rest}
 }
 const objections=cs.answers,phone=cs.phone
 const spoken=t=>t.replace(/[“”]/g,'')

 function start(){
  const app=document.getElementById('app'),KEY='bmt-phone-call'
  let data=null,s={}
  try{s=JSON.parse(sessionStorage.getItem(KEY))||{}}catch(e){}
  // A link from the CRM can open straight on one person.
  if(/^#[a-zA-Z0-9]{1,64}$/.test(location.hash)){s={id:location.hash.slice(1)};history.replaceState(null,'',location.pathname)}
  const link=/^#key=([\w-]{10,60})$/.exec(location.hash)
  if(link)history.replaceState(null,'',location.pathname)
  const paired=link?mockCall.pair(link[1]).then(()=>'This phone is set up for mock calls.',e=>e.message):null
  let live=null,m={}
  const keep=()=>{try{sessionStorage.setItem(KEY,JSON.stringify(s))}catch(e){}}
  const zone=Intl.DateTimeFormat().resolvedOptions().timeZone
  const speak=t=>{try{speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(spoken(t));u.lang='en-US';speechSynthesis.speak(u)}catch(e){}}
  const hush=()=>{try{speechSynthesis.cancel()}catch(e){}}
  const go=(patch,top=true)=>{hush();s=Object.assign({},s,patch);keep();draw();if(top)scrollTo(0,0)}
  const entry=()=>{const g=people(data.rows,data.calls,Date.now());return [...g.booked,...g.rest].find(e=>e.lead.id===s.id)}
  const note=(e)=>[e.call&&e.call.note,e.lead.brief&&e.lead.brief.timezone]
  const top=label=>'<div class="top"><button data-go="back">‹ '+label+'</button>'+'</div>'

  function home(){
   const g=people(data.rows,data.calls,Date.now()),row=e=>{const t=cs.times(e.call,e.lead.plan,{zone});return '<button class="person" data-id="'+esc(e.lead.id)+'"><b>'+esc(e.lead.name)+'</b>'+(t.mine?'<span class="when">'+(t.suggested?'Suggested time: ':'')+esc(t.mine)+'</span>':'<span>No time locked in</span>')+'</button>'}
   return '<h1>Calls</h1>'+(g.booked.length?'<div class="group">Booked</div>'+g.booked.map(row).join(''):'')+(g.rest.length?'<div class="group">Not booked yet</div>'+g.rest.map(row).join(''):'')+(g.booked.length+g.rest.length?'':'<p class="muted">Nobody here yet. People show up once they agree to a call.</p>')
  }
  function person(e){
   const t=cs.times(e.call,e.lead.plan,{zone}),n=phone(...note(e))
   return top('Calls')+'<h1>'+esc(e.lead.name)+'</h1><p class="muted">'+(t.mine?(t.suggested?'Suggested time: ':'')+esc(t.mine)+' your time'+(t.theirs?'<br>'+esc(t.theirs)+' their time':''):'No time locked in')+'</p>'
    +(n?'<a class="go" href="tel:'+n.tel+'">Call '+n.show+'</a>':'<p class="muted">No phone number saved for them yet.</p>')
    +'<button class="go alt" data-mock>Mock call</button><button class="go alt" data-practice>Practice objections</button>'+cs.sheet(e.lead,null,{bare:true,open:s.open})
  }
  function practice(e){
   const all=objections(e.lead),i=(s.drill||0)%all.length,o=all[i]
   return top('Stop')+'<h1>Practice</h1><p class="muted">'+(i+1)+' of '+all.length+'. Answer out loud, then check yourself.</p><div class="bubble">'+esc(o.say)+'</div>'
    +'<button class="go alt" data-say>Hear them say it</button>'+(s.shown?'<div class="card"><h2>Your answer</h2><div style="white-space:pre-line;font-size:19px">'+esc(o.ammo)+'</div></div>':'')
    +'<div class="bar"><div>'+(s.shown?'<button data-drill="'+(i+1)%all.length+'">Next one</button>':'<button data-show>Show my answer</button>')+'</div></div>'
  }
  // The mock call: a small call screen on top, the cheat sheet under it.
  function mock(e){
   const x=m.review,ul=a=>'<ul>'+a.map(t=>'<li>'+esc(t)+'</li>').join('')+'</ul>'
   if(m.ended)return top('Back')+'<h1>Call ended</h1>'+(m.error?'<p class="bad" role="alert">'+esc(m.error)+'</p>':'')+(x?'<div class="card"><h2>How you did</h2><p>'+esc(x.summary)+'</p></div><div class="card"><h2>Fix on the next one</h2>'+ul(x.improvements)+'</div><div class="card"><h2>Ask this next time</h2><p>'+esc(x.next_question)+'</p></div>':m.enough?'<button class="go" data-review'+(m.reviewing?' disabled':'')+'>'+(m.reviewing?'Checking your call':'How did I do?')+'</button>':'')+'<button class="go alt" data-mock>Call again</button>'
   return '<div class="caller"><b>'+esc(e.lead.name)+'</b><span role="status">'+esc(m.status||'Getting ready')+(m.began?' · <i class="clock" style="font-style:normal"></i>':'')+'</span>'+(m.line?'<p>'+esc(m.line)+'</p>':'')+'</div>'+(m.error?'<p class="bad" role="alert">'+esc(m.error)+'</p>':'')
    +cs.sheet(e.lead,null,{bare:true,open:m.open})
    +'<div class="bar"><div><button data-talk'+(m.talk?'':' disabled')+'>Talk</button><button class="hang" data-hang>Hang up</button></div></div>'
  }
  async function dial(e){
   m={status:'Getting ready',open:[]};s.mode='mock';draw();scrollTo(0,0)
   const c=live=mockCall.begin(e.lead.id,p=>{if(live===c){Object.assign(m,p);draw()}})
   try{await c.start()}catch(err){if(live!==c)return;c.stop();m={ended:true,error:err.message,session:c.session};live=null;draw()}
  }
  function hangUp(){
   const c=live;if(!c)return;live=null;const q=c.stop();m={ended:true,session:q,secs:m.began?Math.round((Date.now()-m.began)/1000):0,enough:q.turns.length>=4};draw()
  }
  async function review(e){
   m.reviewing=true;m.error='';draw();const mine=m
   try{const q=m.session,r=await mockCall.ask('review',{id:q.id,lead:e.lead.id,name:e.lead.name,turns:q.turns,startedAt:q.startedAt,seconds:m.secs},110);mine.review=r.feedback}catch(err){mine.error=err.message}
   mine.reviewing=false;if(m===mine)draw()
  }
  function tick(){const el=document.querySelector('.clock');const t0=m.began;if(!el||!t0)return;const n=(Date.now()-t0)/1000;el.textContent=cs.mmss(n);el.classList.toggle('over',n>=cs.LIMIT)}
  function draw(){const e=s.id&&entry();app.innerHTML=!e?home():s.mode==='practice'?practice(e):s.mode==='mock'?mock(e):person(e);tick()}

  app.onclick=ev=>{
   const b=ev.target.closest('button,a');if(!b)return
   const d=b.dataset,e=s.id&&entry()
   if(d.id)return go({id:d.id,mode:'',open:[]})
   if('mock' in d){dial(e);return}
   if('hang' in d)return hangUp()
   if('talk' in d)return live&&live.talk()
   if('review' in d)return review(e)
   if('practice' in d)return go({mode:'practice',drill:0,shown:false})
   if('show' in d)return go({shown:true},false)
   if('say' in d)return speak(objections(e.lead)[s.drill||0].say)
   if('drill' in d){go({drill:+d.drill,shown:false});return speak(objections(e.lead)[+d.drill].say)}
   if(d.go==='back'){if(s.mode==='mock')m={};if(s.mode)return go({mode:''});return go({id:''})}
  }
  async function load(){
   try{
    const r=await Promise.all([fetch('/trades/api'),fetch('/trades/calls')])
    if(paired){const msg=await paired;s={};setTimeout(()=>{const p=document.createElement('p');p.className='muted';p.setAttribute('role','status');p.textContent=msg;app.prepend(p)})}
   if(r.some(x=>x.status===401)){location.reload();return}
    if(r.some(x=>!x.ok))throw 0
    data={rows:await r[0].json(),calls:await r[1].json()};draw()
   }catch(e){if(!data){app.innerHTML='<h1>Calls</h1><p>Could not load your calls.</p><button class="go">Try again</button>';app.querySelector('button').onclick=()=>location.reload()}}
  }
  // A mock call cannot survive a reload, so start from the person again.
  if(s.mode==='mock')s.mode=''
  addEventListener('pagehide',hangUp)
  app.addEventListener('toggle',ev=>{const k=ev.target.dataset&&ev.target.dataset.keep;const box=s.mode==='mock'?m:s;if(k&&ev.target.isConnected){const o=new Set(box.open);ev.target.open?o.add(k):o.delete(k);box.open=[...o];keep()}},true)
  setInterval(tick,1000);load()
  // Coming back from the phone app: fresh list, same card.
  document.addEventListener('visibilitychange',()=>{if(!document.hidden&&data){tick();if(!s.mode)load()}})
 }
 return {phone,people,objections,start}
})
