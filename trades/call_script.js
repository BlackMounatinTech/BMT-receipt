// Michael's cheat sheet for the 15 minute call with an Active Prospect. It sits inside their profile, and the phone page (phone.js) uses the same parts.
// Points, not a word for word script. Pure functions with no DOM, so the same file runs in the browser (window.callScript) and in Node for tests.
(function(root,factory){if(typeof module==='object'&&module.exports)module.exports=factory();else root.callScript=factory()})(typeof self!=='undefined'?self:this,function(){
 const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
 const LIMIT=900
 const mmss=s=>{s=Math.max(0,Math.floor(s)||0);return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')}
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

 // A North American number from the call note or the profile. Anything else is ignored rather than guessed.
 function phone(...texts){
  for(const t of texts){const m=String(t||'').match(/(?:^|[^\d])(?:\+?1[ .-]?)?\(?([2-9]\d{2})\)?[ .-]?([2-9]\d{2})[ .-]?(\d{4})(?!\d)/);if(m)return {tel:'+1'+m[1]+m[2]+m[3],show:m[1]+'-'+m[2]+'-'+m[3]}}
  return null
 }
 // Michael's rule of December 30, 2026: how to close when they say they will pay later.
 const LATER={key:'later',say:'“I’ll pay in a day or two.”',ammo:'“No worries. Is it the money, or is there something you’re still not sure about?”\nBring up the problem they told you. “What happens if that’s still the same next week?”\nBefore you hang up, agree on the day and time they pay, and book their first call right after.'}
 const answers=lead=>[...parts(lead).objections.map(o=>({key:o.key,say:o.say,ammo:o.ammo||o.ask.join('\n')})),LATER]
 const SHORT_PRICE='$1,199 Canadian, paid up front. 30 days, three private calls, a launch plan and weekly texts. Then a plan for the next 60 days.'

 // The whole sheet for one person: call buttons, their problem, what to ask, the offer and what to say if they push back.
 function sheet(lead,call,env){
  env=env||{}
  const p=planOf(lead),x=parts(lead),tm=times(call,p,env),b=lead.brief||{},n=phone(call&&call.note,b.timezone),open=new Set(env.open||[])
  const ask=p?[p.check[0],...p.pains.slice(0,2).map(c=>c.ask),p.levers[0].ask]:GENERIC_ASK
  const box=(title,body)=>'<section><h3>'+title+'</h3>'+body+'</section>'
  return '<div class="sheet">'+(env.bare?'':'<p class="when">'+(tm.mine?'<b>'+esc(tm.mine)+'</b>'+(tm.theirs&&!tm.mine.endsWith(tm.theirs.replace(/ [A-Z+\-\d:]+$/,''))?' · '+esc(tm.theirs)+' for them':''):'<b>'+(tm.stage==='Completed'||tm.stage==='No show'?esc(tm.stage):'No time locked in')+'</b>')+'</p>'
   +'<div class="callbtns"><a class="mock" href="'+esc(env.mock||'#')+'" data-mock target="_blank" rel="noopener noreferrer">Mock call</a>'+(n?'<a class="real" href="tel:'+n.tel+'">Call '+n.show+'</a>':'')+'</div>')
   +(b.pain?box('Their problem','<p>'+esc(b.pain)+'</p>'):'')
   +box('Ask','<ol>'+ask.map(t=>'<li>'+esc(t)+'</li>').join('')+'</ol>')
   +(b.help?box('Help them with','<p>'+esc(b.help)+'</p>'):'')
   +box('Offer','<p>'+esc(x.offer.ask)+'</p><p>'+esc(SHORT_PRICE)+'</p>')
   +box('If they say',answers(lead).map(o=>'<details data-keep="'+o.key+'"'+(open.has(o.key)?' open':'')+'><summary>'+esc(o.say)+'</summary><p>'+esc(o.ammo)+'</p></details>').join('')+'<p class="last">Still a no? Mention the one 60 minute call, $399 CAD, then leave it.</p>')
   +'</div>'
 }
 return {esc,LIMIT,OBJECTIONS,mmss,times,parts,phone,answers,sheet,PRICE,SHORT_PRICE,ONE_CALL,GENERIC_OFFER}
})
