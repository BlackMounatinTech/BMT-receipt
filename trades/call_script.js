// Builds Michael's call plan for the 15 minute call with an Active Prospect: info on them, key points to hit, questions to
// ask and objections to handle. It is points, not a word for word script. The call clock keeps his flow. Pure functions with no DOM, so the same file runs in the browser
// (window.callScript) and in Node for tests.
(function(root,factory){if(typeof module==='object'&&module.exports)module.exports=factory();else root.callScript=factory()})(typeof self!=='undefined'?self:this,function(){
 const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
 // Seconds from pickup. Michael's flow: small talk, then the problem, then the offer.
 const BLOCKS=[
  {from:0,to:180,title:'Niceties'},
  {from:180,to:300,title:'Into the problem'},
  {from:300,to:600,title:'Work through it together'},
  {from:600,to:660,title:'Wrap up'},
  {from:660,to:900,title:'Coaching offer, price, objections'}
 ]
 const LIMIT=900
 const mmss=s=>{s=Math.max(0,Math.floor(s)||0);return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')}
 const span=b=>mmss(b.from)+' to '+mmss(b.to)
 // Which block a call clock reading falls in: 0 to 4, BLOCKS.length once past 15 minutes, -1 when there is no call clock.
 const at=s=>{if(typeof s!=='number'||!Number.isFinite(s)||s<0)return -1;const i=BLOCKS.findIndex(b=>s<b.to);return i<0?BLOCKS.length:i}
 const status=s=>{
  const i=at(s);if(i<0)return {index:-1,clock:'0:00',pct:0,over:false,text:'Start the practice call and the clock follows along.'}
  return {index:i,clock:mmss(s),pct:Math.min(100,Math.floor(s)/9),over:i===BLOCKS.length,text:i===BLOCKS.length?'Past 15 minutes. Ask before going on.':BLOCKS[i].title+' · '+span(BLOCKS[i])}
 }

 // Fixed lines. The price is the playbook's, section 05, with Michael's 60 day plan of December 26, 2026 (30 days together, then 60, 90 in total). The objections are the CRM call guide's.
 const GENERIC_OFFER='Do you want continued coaching and support with this?'
 const PRICE='It’s $1,199 Canadian. We work together for 30 days. You get three private half-hour calls, a written launch plan and weekly text support. Then you get a written plan for the next 60 days, so your first 90 days are covered.'
 const ONE_CALL='Also on offer: one 60 minute call on quoting, follow-up, getting clients or advertising, $399 CAD.'
 const ENROL='If they want to go ahead, confirm fit, scope and price. Take payment only through a verified process.'
 const DECLINE='If they decline, finish with the helpful action you agreed on. Do not push.'
 const OVER='Ask before going past 15 minutes.'
 const OBJECTIONS=[
  {key:'price',say:'“It’s too expensive.”',ask:['Is it more than you can spend right now, or are you unsure what you’d get back?','What would have to change in your business for it to be worth the cost?']},
  {key:'think',say:'“I need to think about it.”',ask:['What part would you like to think over?','Is there anything I can clear up before we wrap up?']},
  {key:'partner',say:'“I need to talk to my partner.”',ask:['What do you think they’ll want to know?','Would a short summary help you talk it through together?']},
  {key:'busy',say:'“I’m too busy right now.”',ask:['What’s taking up most of your time at the moment?','Would you like to pick a better time to talk, or leave it with you?']},
  {key:'guide',say:'“I’ll try the free guide first.”',ask:['Which part are you going to try first?','How will you know if it’s working?']},
  {key:'works',say:'“I’m not sure this will work for me.”',ask:['What’s different about your situation that you’re concerned about?','Would it help to walk through a real example from your business?']},
  {key:'someone',say:'“I’ve already got someone helping me.”',ask:['What’s been most helpful so far?','Is there anything you still need a hand with, or are you covered?']}
 ]
 // No saved plan: general points and questions, nothing claimed about the person.
 const GENERIC_POINTS=['Know their situation before giving any advice','Work one real example with their own numbers','Hit the problem they told you about, and what matters most to them','Agree on one next action and how they will know it worked']
 const GENERIC_ASK=['What are you trying to get to?','What have you already tried?','What’s getting in the way right now?','What would a good month look like for you?']
 const GENERIC_KNOW=['How do I say your name?','How long have you been doing your trade?']

 const sentence=t=>/[.?]$/.test(t)?t:t+'.'
 // A plan in an older shape shows the general version rather than break.
 const usable=p=>!!p&&['about','rapport','pains','levers','check'].every(k=>Array.isArray(p[k]))
 const list=a=>Array.isArray(a)?a:[]
 const planOf=lead=>usable(lead&&lead.plan)?lead.plan:null

 // The four parts as data (also what the tests read): info on them, key points, questions, objections.
 function parts(lead){
  const p=planOf(lead),o=(p&&p.objections)||{}
  return {
   info:p?{about:p.about,chat:list(p.chat),unsure:list(p.watch),open:list(p.owed),ready:list(p.ready),videos:list(p.videos)}:null,
   points:p?[...p.pains.map((c,i)=>({id:'p'+i,title:c.title,ammo:c.ammo})),...p.levers.map((c,i)=>({id:'l'+i,title:c.title,ammo:c.ammo}))]:GENERIC_POINTS.map(t=>({id:'',title:t,ammo:''})),
   offer:{ask:p&&p.offer||GENERIC_OFFER,price:PRICE+(p&&p.build?' We’d build it '+sentence(p.build):''),notes:[ONE_CALL,ENROL,DECLINE,OVER]},
   questions:{know:p?p.rapport.filter(t=>/\?\s*$/.test(t)):GENERIC_KNOW,business:p?[...p.check,...p.pains.map(c=>c.ask),...p.levers.map(c=>c.ask)]:GENERIC_ASK},
   objections:OBJECTIONS.map(x=>({key:x.key,say:x.say,ask:x.ask,ammo:o[x.key]||''}))
  }
 }

 // How many key points have been ticked, and what is still open.
 function gate(lead,ticks){
  if(!planOf(lead))return {hit:0,total:0,open:[],text:''}
  const set=new Set(ticks||[]),pts=parts(lead).points,open=pts.filter(x=>!set.has(x.id)).map(x=>x.title),hit=pts.length-open.length
  return {hit,total:pts.length,open,text:hit+' of '+pts.length+' hit'}
 }

 const bullets=(title,a)=>a&&a.length?'<div>'+(title?'<h4>'+esc(title)+'</h4>':'')+'<ul>'+a.map(t=>'<li>'+esc(t)+'</li>').join('')+'</ul></div>':''
 const YT=/^https:\/\/www\.youtube\.com\/watch\?v=[A-Za-z0-9_-]{11}$/
 const videos=a=>a&&a.length?'<details class="cs-videos"><summary>Watch before the call ('+a.length+' videos)</summary><ul>'+a.map(v=>'<li>'+(YT.test(v.url)?'<a href="'+esc(v.url)+'" target="_blank" rel="noopener noreferrer">'+esc(v.title)+' ↗</a>':'<b>'+esc(v.title)+'</b>')+'<small>'+esc(v.channel)+'</small><p>'+esc(v.why)+'</p></li>').join('')+'</ul></details>':''

 // Call time for Michael and for them. Returns '' parts it cannot work out.
 function times(call,plan,env){
  const out={mine:'',theirs:'',stage:call?call.stage:''}
  const t=call&&call.stage==='Booked'?Date.parse(call.scheduled):NaN
  if(!Number.isFinite(t))return out
  const d=new Date(t),zone=env&&env.zone
  try{out.mine=d.toLocaleString('en-US',Object.assign({weekday:'short',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'},zone?{timeZone:zone}:{}))}catch(e){}
  try{if(plan&&plan.zone)out.theirs=d.toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit',timeZone:plan.zone,timeZoneName:'short'})}catch(e){}
  return out
 }

 function html(lead,call,env){
  const p=planOf(lead),x=parts(lead),tm=times(call,p,env),set=new Set((env&&env.ticks)||[]),g=gate(lead,[...set])
  const when=tm.mine?'<div class="cs-times"><b>'+esc(tm.mine)+'</b> your time'+(tm.theirs?'<span>'+esc(tm.theirs)+' their time</span>':'')+'</div>':tm.stage?'<div class="cs-times"><b>'+esc(tm.stage)+'</b></div>':''
  const part=(k,title,body,extra)=>'<section class="cs-part" data-part="'+k+'"><h3>'+esc(title)+(extra||'')+'</h3>'+body+'</section>'
  const info=x.info?'<div class="cs-pre">'+bullets('',x.info.about)+bullets('What you two have said so far',x.info.chat)+bullets('Not sure yet, find out',x.info.unsure)+bullets('Still open from your chats',x.info.open)+bullets('Have handy',x.info.ready)+videos(x.info.videos)+'</div>':'<p class="cs-none">No tailored plan saved yet. Their profile is above.</p>'
  const text=c=>'<span class="cs-ct"><b>'+esc(c.title)+'</b>'+(c.ammo?'<span>'+esc(c.ammo)+'</span>':'')+'</span>'
  const points='<ul class="cs-checks">'+x.points.map(c=>'<li>'+(c.id?'<label class="cs-check"><input type="checkbox" data-tick="'+c.id+'"'+(set.has(c.id)?' checked':'')+'>'+text(c)+'</label>':'<div class="cs-check plain">'+text(c)+'</div>')+'</li>').join('')+'</ul>'
   +'<div class="cs-offer"><b>Then ask</b><p>'+esc(x.offer.ask)+'</p><details class="cs-price"><summary>Price, if they want it</summary><p>'+esc(x.offer.price)+'</p><ul>'+x.offer.notes.map(t=>'<li>'+esc(t)+'</li>').join('')+'</ul></details></div>'
  const questions='<div class="cs-qs">'+bullets('Getting to know them',x.questions.know)+bullets('The business',x.questions.business)+'</div>'
  const objections='<dl class="cs-objs" id="objections">'+x.objections.map(b=>'<div data-obj="'+b.key+'"><dt>'+esc(b.say)+'</dt><dd>'+esc(b.ammo||b.ask.join(' '))+'</dd></div>').join('')+'</dl>'
  return '<header class="cs-head"><div><h2>Call plan</h2><p>'+esc(lead.name)+' · about 15 minutes · free</p></div>'+when+'</header>'
   +part('info','Info on '+lead.name,info)
   +part('points','Key points to hit',points,g.total?' <span class="cs-count" data-count>'+esc(g.text)+'</span><button type="button" class="cs-clear" data-clear>Clear ticks</button>':'')
   +part('questions','Questions to ask',questions)
   +part('objections','Objections to handle',objections)
 }
 return {esc,BLOCKS,LIMIT,OBJECTIONS,mmss,span,at,status,times,parts,gate,html,PRICE,ONE_CALL,GENERIC_OFFER}
})
