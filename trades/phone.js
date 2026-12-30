// Michael's phone page: pick a person, call them with a few big cards, or rehearse the same call alone.
// The mock call lives in mock_call.js. This page only reads the CRM. Nothing here is saved to the calendar, so a rehearsal can never look like a real call.
(function(root,factory){if(typeof module==='object'&&module.exports)module.exports=factory(require('./call_script.js'));else{root.phoneCalls=factory(root.callScript);root.phoneCalls.start()}})(typeof self!=='undefined'?self:this,function(cs){
 const esc=cs.esc,list=a=>Array.isArray(a)?a:[]
 const YES='Send the link while you’re still on the phone. Stay on until it’s paid, then book their first call.'
 // Booked calls first by time, then the other Active Prospects. Finished and missed calls stay out.
 function people(rows,calls,now){
  const byLead=new Map(calls.map(c=>[c.lead,c])),booked=[],rest=[]
  for(const r of rows){
   const call=byLead.get(r.id),live=call&&call.stage==='Booked'&&Date.parse(call.scheduled)>now-3*3600e3
   if(live)booked.push({lead:r,call})
   else if(!r.client&&!r.cold&&r.brief)rest.push({lead:r,call:call&&{...call,scheduled:''}})
  }
  booked.sort((a,b)=>Date.parse(a.call.scheduled)-Date.parse(b.call.scheduled))
  return {booked,rest}
 }
 const first=(a,n)=>list(a).slice(0,n)
 // The call as five short cards.
 function cards(lead){
  const x=cs.parts(lead),p=x.info?lead.plan:null,qs=(a,n)=>first(a,n).map(t=>({t}))
  return [
   {title:'Say hi',items:[...qs(x.questions.know,2),...(p?[{t:p.confirm,s:'Check you’ve got it right'}]:[])]},
   {title:'Find the problem',items:p?[...qs(p.check,2),...first(p.pains,2).map(c=>({t:c.ask,s:c.title}))]:qs(x.questions.business,4)},
   {title:'Work it out together',items:p?[{t:p.example,s:'Use their numbers'},...first(p.levers,3).map(c=>({t:c.ask,s:c.ammo}))]:qs(x.points.map(c=>c.title),4)},
   {title:'Wrap up, then offer',items:[...(p?qs(p.recap,2):[]),{t:x.offer.ask,s:'Ask, then stop talking'}]},
   {title:'Price',items:[{t:x.offer.price,s:'Say it, then stop talking'},{t:YES,s:'If they say yes'}]}
  ]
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
  const top=label=>'<div class="top"><button data-go="back">‹ '+label+'</button>'+(s.began?'<span class="clock" aria-label="Call time"></span>':'')+'</div>'
  const objs=e=>objections(e.lead).map(o=>'<button class="obj" data-obj="'+o.key+'" aria-expanded="'+(s.obj===o.key)+'">'+esc(o.say)+'</button>'+(s.obj===o.key?'<div class="ans">'+esc(o.ammo)+'</div>':'')).join('')

  function home(){
   const g=people(data.rows,data.calls,Date.now()),row=e=>{const t=cs.times(e.call,e.lead.plan,{zone});return '<button class="person" data-id="'+esc(e.lead.id)+'"><b>'+esc(e.lead.name)+'</b>'+(t.mine?'<span class="when">'+esc(t.mine)+'</span>':'<span>No time locked in</span>')+'</button>'}
   return '<h1>Calls</h1>'+(g.booked.length?'<div class="group">Booked</div>'+g.booked.map(row).join(''):'')+(g.rest.length?'<div class="group">Not booked yet</div>'+g.rest.map(row).join(''):'')+(g.booked.length+g.rest.length?'':'<p class="muted">Nobody here yet. People show up once they agree to a call.</p>')
  }
  function person(e){
   const t=cs.times(e.call,e.lead.plan,{zone}),n=phone(...note(e)),b=e.lead.brief||{},p=e.lead.plan
   const need=[b.pain,b.help].filter(Boolean),facts=need.length?need:first(p&&p.about,3)
   return top('Calls')+'<h1>'+esc(e.lead.name)+'</h1><p class="muted">'+(t.mine?esc(t.mine)+' your time'+(t.theirs?'<br>'+esc(t.theirs)+' their time':''):'No time locked in')+'</p>'
    +(facts.length?'<div class="card"><ul>'+facts.map(f=>'<li>'+esc(f)+'</li>').join('')+'</ul></div>':'')
    +(n?'<a class="go" href="tel:'+n.tel+'" data-call>Call '+n.show+'</a>':'<button class="go" data-call>Start the call</button><p class="muted">No phone number saved for them yet.</p>')
    +'<button class="go alt" data-mock>Mock call</button><button class="go alt" data-practice>Practice objections</button>'
  }
  function call(e){
   if(s.push)return top('Back to the call')+'<h1>They said</h1>'+objs(e)
   const c=cards(e.lead),i=Math.min(s.step||0,c.length-1),k=c[i]
   return top('End')+'<div class="dots" aria-hidden="true">'+c.map((_,n)=>'<i class="'+(n<=i?'on':'')+'"></i>').join('')+'</div><div class="card"><h2>'+esc(k.title)+'</h2><ul>'+k.items.map(x=>'<li>'+esc(x.t)+(x.s?'<small>'+esc(x.s)+'</small>':'')+'</li>').join('')+'</ul></div>'
    +'<div class="bar"><div>'+(i?'<button class="small" data-step="'+(i-1)+'">Back</button>':'')+'<button class="push" data-push>They said no</button>'+(i<c.length-1?'<button data-step="'+(i+1)+'">Next</button>':'<button data-go="back">Done</button>')+'</div></div>'
  }
  function practice(e){
   const all=objections(e.lead),i=(s.drill||0)%all.length,o=all[i]
   return top('Stop')+'<h1>Practice</h1><p class="muted">'+(i+1)+' of '+all.length+'. Answer out loud, then check yourself.</p><div class="bubble">'+esc(o.say)+'</div>'
    +'<button class="go alt" data-say>Hear them say it</button>'+(s.shown?'<div class="card"><h2>Your answer</h2><div style="white-space:pre-line;font-size:19px">'+esc(o.ammo)+'</div></div>':'')
    +'<button class="go alt" data-run>Run through the whole call</button><div class="bar"><div>'+(s.shown?'<button data-drill="'+(i+1)%all.length+'">Next one</button>':'<button data-show>Show my answer</button>')+'</div></div>'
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
  function tick(){const el=document.querySelector('.clock');const t0=s.mode==='mock'?m.began:s.began;if(!el||!t0)return;const n=(Date.now()-t0)/1000;el.textContent=cs.mmss(n);el.classList.toggle('over',n>=cs.LIMIT)}
  function draw(){const e=s.id&&entry();app.innerHTML=!e?home():s.mode==='call'?call(e):s.mode==='practice'?practice(e):s.mode==='mock'?mock(e):person(e);tick()}

  app.onclick=ev=>{
   const b=ev.target.closest('button,a');if(!b)return
   const d=b.dataset,e=s.id&&entry()
   if(d.id)return go({id:d.id,mode:'',step:0,push:false,obj:'',began:0})
   if('call' in d)return go({mode:'call',step:0,push:false,obj:'',began:Date.now()})
   if('run' in d)return go({mode:'call',step:0,push:false,obj:'',began:Date.now()})
   if('mock' in d){dial(e);return}
   if('hang' in d)return hangUp()
   if('talk' in d)return live&&live.talk()
   if('review' in d)return review(e)
   if('practice' in d)return go({mode:'practice',drill:0,shown:false,began:0})
   if('step' in d)return go({step:+d.step})
   if('push' in d)return go({push:true,obj:''})
   if('obj' in d)return go({obj:s.obj===d.obj?'':d.obj},false)
   if('show' in d)return go({shown:true},false)
   if('say' in d)return speak(objections(e.lead)[s.drill||0].say)
   if('drill' in d){go({drill:+d.drill,shown:false});return speak(objections(e.lead)[+d.drill].say)}
   if(d.go==='back'){if(s.mode==='call'&&s.push)return go({push:false});if(s.mode==='mock')m={};if(s.mode)return go({mode:'',began:0});return go({id:''})}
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
  app.addEventListener('toggle',ev=>{const k=ev.target.dataset&&ev.target.dataset.keep;if(k&&m.open&&ev.target.isConnected){const o=new Set(m.open);ev.target.open?o.add(k):o.delete(k);m.open=[...o]}},true)
  setInterval(tick,1000);load()
  // Coming back from the phone app: fresh list, same card.
  document.addEventListener('visibilitychange',()=>{if(!document.hidden&&data){tick();if(!s.mode)load()}})
 }
 return {phone,people,cards,objections,start}
})
