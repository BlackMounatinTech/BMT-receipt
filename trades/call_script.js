// Builds Michael's script for the 15 minute call with an Active Prospect: niceties, working through their problem together,
// the coaching ask, the price and objection handling. Pure functions with no DOM, so the same file runs in the browser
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
  const i=at(s);if(i<0)return {index:-1,clock:'0:00',pct:0,over:false,text:'Start the practice call and the script follows along.'}
  return {index:i,clock:mmss(s),pct:Math.min(100,Math.floor(s)/9),over:i===BLOCKS.length,text:i===BLOCKS.length?'Past 15 minutes. Ask before going on.':BLOCKS[i].title+' · '+span(BLOCKS[i])}
 }

 // Fixed lines. The price is the playbook's, section 05. The objections are the CRM call guide's.
 const CHANGED='Has anything changed since we last chatted?'
 const AGREE='Is that what you want to use this call on, or is there something that matters more right now?'
 const GENERIC_OFFER='Do you want continued coaching and support with this?'
 const PRICE='It’s $1,199 Canadian. We work together for 30 days. You get three private half-hour calls, a written launch plan, weekly text support and a written plan for the next 90 days.'
 const ONE_CALL='Also on offer: one 60 minute call on quoting, follow-up, getting clients or advertising, $299 CAD.'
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
 // No saved plan: Michael's flow with generic lines, instructions only and nothing claimed about the person.
 const GENERIC_RAPPORT=['Hey, how’s it going?','How do I say your name?','I’m Michael. Nice to meet you.','How was your Christmas?','Did the family all get together?','How old are you, if you don’t mind me asking?','How long have you been doing your trade?','Okay, sweet. Let’s jump into the problem you’re having. We’ll work through it together and I’ll see if I can give you some knowledge and tips to figure it out.']

 const LABEL={say:'Say',ask:'Ask',do:'Do',ref:'Note'}
 const L=(k,t)=>({k,t})
 const spoken=t=>L(/\?\s*$/.test(t)?'ask':'say',t)
 const sentence=t=>/[.?]$/.test(t)?t:t+'.'
 // A plan from before the call-flow format has no rapport or pain points: show the generic script rather than break.
 const usable=p=>!!p&&Array.isArray(p.rapport)&&Array.isArray(p.pains)&&Array.isArray(p.levers)&&Array.isArray(p.steps)&&Array.isArray(p.check)&&Array.isArray(p.recap)
 const list=a=>Array.isArray(a)?a:[]

 // The five timed blocks as data (also what the tests read).
 function blocks(lead){
  const p=usable(lead&&lead.plan)?lead.plan:null,o=(p&&p.objections)||{}
  const b=[]
  b.push({lines:(p?p.rapport:GENERIC_RAPPORT).map(spoken)})
  b.push({lines:p?[L('say',p.confirm),L('ask',CHANGED),L('ask',AGREE),...p.check.map(t=>L('ask',t))]
   :[L('do','Say their situation back in one sentence, using what they told you (see their profile above).'),L('ask',CHANGED),L('ask',AGREE),L('ask','What are you trying to get to?'),L('ask','What have you already tried?'),L('do','Find the one missing fact that would change your advice, then ask for it.')]})
  b.push(p?{lines:[L('do','Example: '+sentence(p.example))],steps:p.steps,pains:p.pains,levers:p.levers}
   :{lines:[L('do','Pick one real example from their business and work it with their own numbers.'),L('do','Explain your reasoning, the numbers and what stays uncertain.'),L('do','Hit the pain points they told you about, and the things that matter most to them, before you ask.')]})
  b.push({lines:p?[...p.recap.map(t=>L('say',t)),...list(p.owed).map(t=>L('do',t))]
   :[L('do','Recap the next action and what to track to know if it worked.'),L('do','Point them to the guide chapter that fits, and say why.')]})
  b.push({lines:[L('ask',p?p.offer:GENERIC_OFFER)],
   price:[L('say',PRICE+' '+(p?'We’d build it '+sentence(p.build):'We’d build it around …')),...(p?[]:[L('do','Finish that line with what the 30 days would be built around for them.')]),L('ref',ONE_CALL),L('do',ENROL)],
   objections:OBJECTIONS.map(x=>({key:x.key,say:x.say,ask:x.ask,ammo:o[x.key]||''})),
   close:[L('do',DECLINE),L('do',OVER)]})
  return b.map((x,i)=>Object.assign({i,title:BLOCKS[i].title,span:span(BLOCKS[i])},x))
 }

 // How many pain points and levers have been ticked, and what is still open.
 function gate(lead,ticks){
  const p=usable(lead&&lead.plan)?lead.plan:null
  if(!p)return {hit:0,total:0,pains:[0,0],levers:[0,0],open:[],text:''}
  const set=new Set(ticks||[]),rows=[...p.pains.map((c,i)=>['p'+i,c.title]),...p.levers.map((c,i)=>['l'+i,c.title])]
  const n=pre=>[rows.filter(r=>r[0][0]===pre&&set.has(r[0])).length,rows.filter(r=>r[0][0]===pre).length]
  const [ph,pt]=n('p'),[lh,lt]=n('l'),open=rows.filter(r=>!set.has(r[0])).map(r=>r[1])
  return {hit:ph+lh,total:pt+lt,pains:[ph,pt],levers:[lh,lt],open,text:open.length?'Before you ask: pain points '+ph+' of '+pt+', levers '+lh+' of '+lt+'.':'Everything is hit. Go ahead and ask.'}
 }

 const items=lines=>'<ul class="cs-lines">'+lines.map(l=>'<li class="cs-line '+l.k+'"><span class="cs-tag">'+LABEL[l.k]+'</span><span class="cs-text">'+esc(l.t)+'</span></li>').join('')+'</ul>'
 const bullets=(cls,title,a)=>a&&a.length?'<div class="'+cls+'"><h4>'+esc(title)+'</h4><ul>'+a.map(t=>'<li>'+esc(t)+'</li>').join('')+'</ul></div>':''
 const YT=/^https:\/\/www\.youtube\.com\/watch\?v=[A-Za-z0-9_-]{11}$/
 const videos=a=>a&&a.length?'<details class="cs-videos"><summary>Watch before the call ('+a.length+' videos)</summary><ul>'+a.map(v=>'<li>'+(YT.test(v.url)?'<a href="'+esc(v.url)+'" target="_blank" rel="noopener noreferrer">'+esc(v.title)+' ↗</a>':'<b>'+esc(v.title)+'</b>')+'<small>'+esc(v.channel)+'</small><p>'+esc(v.why)+'</p></li>').join('')+'</ul></details>':''
 const checks=(pre,cards,set)=>'<ul class="cs-checks">'+cards.map((c,i)=>{const id=pre+i;return '<li><label class="cs-check"><input type="checkbox" data-tick="'+id+'"'+(set.has(id)?' checked':'')+'><span class="cs-ct"><b>'+esc(c.title)+'</b><span class="cs-ask"><i>Ask</i>'+esc(c.ask)+'</span><span class="cs-ammo"><i>Ammo</i>'+esc(c.ammo)+'</span></span></label></li>'}).join('')+'</ul>'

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
  const p=usable(lead.plan)?lead.plan:null,tm=times(call,p,env),set=new Set((env&&env.ticks)||[]),g=gate(lead,[...set])
  const when=tm.mine?'<div class="cs-times"><b>'+esc(tm.mine)+'</b> your time'+(tm.theirs?'<span>'+esc(tm.theirs)+' their time</span>':'')+'</div>':tm.stage?'<div class="cs-times"><b>'+esc(tm.stage)+'</b></div>':''
  const pre=p?'<div class="cs-pre"><div class="cs-cols">'+bullets('cs-about','About them',p.about)+bullets('cs-tips','Tips for you',p.watch)+'</div>'+bullets('cs-have','Have handy',p.ready)+bullets('cs-open','Still open from your chats',p.owed)+videos(p.videos)+'</div>':''
  const sections=blocks(lead).map(b=>{
   let body=items(b.lines)
   if(b.steps)body+='<ol class="cs-steps">'+b.steps.map(t=>'<li>'+esc(t)+'</li>').join('')+'</ol>'
    +'<h4 class="cs-sub">Pain points to hit <span class="cs-count" data-count="pains">'+g.pains[0]+' of '+g.pains[1]+'</span><button type="button" class="cs-clear" data-clear>Clear ticks</button></h4>'+checks('p',b.pains,set)
    +'<h4 class="cs-sub">Levers to hit <span class="cs-count" data-count="levers">'+g.levers[0]+' of '+g.levers[1]+'</span></h4>'+checks('l',b.levers,set)
   if(b.price){
    const obj='<div class="cs-objs" id="objections">'+b.objections.map(x=>'<details class="cs-obj" name="obj" data-obj="'+x.key+'"><summary>'+esc(x.say)+'</summary>'+items(x.ask.map(t=>L('ask',t)))+(x.ammo?'<p class="cs-ammo-line"><i>Ammo</i>'+esc(x.ammo)+'</p>':'')+'</details>').join('')+'</div>'
    body=(g.total?'<p class="cs-gate'+(g.open.length?'':' done')+'" data-gate>'+esc(g.text)+'</p><p class="cs-gate-open" data-gate-open'+(g.open.length?'':' hidden')+'>'+(g.open.length?'Still open: '+esc(g.open.join(' · ')):'')+'</p>':'')
     +body+'<details class="cs-price"><summary>If they say yes, or ask the price</summary>'+items(b.price)+'</details>'
     +'<h4 class="cs-sub">If they push back</h4>'+obj+items(b.close)
   }
   return '<section class="cs-step" data-step="'+b.i+'"><div class="cs-when"><b>'+esc(b.span)+'</b></div><div class="cs-what"><h3>'+esc(b.title)+'</h3>'+body+'</div></section>'
  }).join('')
  return '<header class="cs-head"><div><h2>Call plan</h2><p>'+esc(lead.name)+' · about 15 minutes · free'+(p?'':' · no tailored plan saved yet')+'</p></div>'+when+'</header>'+pre+sections
 }
 return {esc,BLOCKS,LIMIT,OBJECTIONS,mmss,span,at,status,times,blocks,gate,html,PRICE,ONE_CALL,CHANGED,AGREE,GENERIC_OFFER}
})
