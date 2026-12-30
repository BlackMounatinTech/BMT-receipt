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
 // Michael's answers, from his notes of December 26, 2026, and his rule of December 30 for people who want to pay later.
 const ANSWERS=[
  {key:'price',say:'“That’s a lot of money.”',steps:['“On a scale of 1 to 10, how much do you want this?”','“Why didn’t you say lower?” Let them finish. Their answer is why they should buy.','“Is it that you don’t have it right now, or you’re not sure you’ll make it back?”','Not sure: “What do you make on one job? So how many would pay for this?”','Don’t have it: “When does it come in?” Book the start for that day.']},
  {key:'later',say:'“I’ll pay in a day or two.”',steps:['“No worries. Is it the money, or is there something you’re still not sure about?”','Bring up their problem. “What happens if that’s still the same next week?”','Before you hang up, agree on the day and time they pay, and book the first call right after.']},
  {key:'think',say:'“I need to think about it.”',steps:['“For sure. What part do you want to think about, the money, the time, or if it’ll work for you?”','Talk through that one thing, then ask again.']},
  {key:'partner',say:'“I need to talk to my partner.”',steps:['“Makes sense. What do you think they’ll say?”','“If they said yes, would you want to do it?”','Yes: “Let’s get all three of us on a call. Does tomorrow work?”']},
  {key:'guide',say:'“Let me try it on my own first.”',steps:['“For sure, do that part tonight either way.”','“Which part do you think you’d get stuck on?” Offer to help with that part.']},
  {key:'busy',say:'“I’m too busy right now.”',steps:['“I hear you. Is it going to slow down soon, or get busier?”','“So would it be easier to set this up before that?”']},
  {key:'works',say:'“How do I know it’ll work for me?”',steps:['“What part are you worried won’t work?”','“I helped my buddy with his excavation company. I showed him how to quote, run ads and set up his socials. It’s the same stuff we’d do with you.”','Don’t promise results. If they ask, they’d be one of the first paid clients.']}
 ]
 const answers=()=>ANSWERS.map(a=>({key:a.key,say:a.say,ammo:a.steps.join('\n')}))
 // Used until somebody has a script of their own.
 const SCRIPT=[
  {title:'Say hi',say:'Hey, it’s Michael. How’s your day going?'},
  {title:'Get into it',say:'So tell me what’s going on with the business. What’s giving you the most trouble right now?'},
  {title:'Make it real',say:'What happens if that’s still the same a month from now?'},
  {title:'Solve one thing',say:'Let’s take one real job and work through it together. What happened on the last one?'},
  {title:'Check',say:'Does that help? What’s still on your mind after that?'},
  {title:'Offer',say:'Do you want a hand getting this all locked in?'},
  {title:'If they say yes',say:'Sweet. We do your first call within 7 days, and I build your plan. You get three calls over 30 days, and you can text me when you’re stuck. Then I write your plan for the next 60.'},
  {title:'Price',say:'It’s $1,199 Canadian. You want to get started?'}
 ]
 const HINT={'Make it real':'Let them talk. Don’t cut them off.','Offer':'Only if the call went well.','Price':'Now stop talking and wait. If they say yes, send the link and stay on the phone until it’s paid.'}

 // The whole sheet for one person: call buttons, the script, their pain points, the best questions and what to say if they push back.
 function sheet(lead,call,env){
  env=env||{}
  const p=planOf(lead),tm=times(call,p,env),b=lead.brief||{},n=phone(call&&call.note,b.timezone),open=new Set(env.open||[])
  const ask=p?[p.check[0],...p.pains.slice(0,2).map(c=>c.ask),p.levers[0].ask]:GENERIC_ASK
  const pains=p?p.pains.slice(0,3).map(c=>'<li><b>'+esc(c.title)+'</b>'+esc(c.ammo)+'</li>'):b.pain?['<li>'+esc(b.pain)+'</li>']:[]
  const script=p&&Array.isArray(p.script)?p.script:SCRIPT
  const box=(cls,title,body)=>'<section class="'+cls+'"><h3>'+title+'</h3>'+body+'</section>'
  return '<div class="sheet">'+(env.bare?'':'<p class="when">'+(tm.mine?'<b>'+esc(tm.mine)+'</b>'+(tm.theirs&&!tm.mine.endsWith(tm.theirs.replace(/ [A-Z+\-\d:]+$/,''))?' · '+esc(tm.theirs)+' for them':''):'<b>'+(tm.stage==='Completed'||tm.stage==='No show'?esc(tm.stage):'No time locked in')+'</b>')+'</p>'
   +'<div class="callbtns"><a class="mock" href="'+esc(env.mock||'#')+'" data-mock target="_blank" rel="noopener noreferrer">Mock call</a>'+(n?'<a class="real" href="tel:'+n.tel+'">Call '+n.show+'</a>':'')+'</div>')
   +'<div class="cols">'+box('script','Script','<ol>'+script.map(c=>'<li><b>'+esc(c.title)+'</b><p>'+esc(c.say)+'</p>'+(HINT[c.title]?'<small>'+esc(HINT[c.title])+'</small>':'')+'</li>').join('')+'</ol>')
   +'<div>'+(pains.length?box('pains','Pain points to hit','<ul>'+pains.join('')+'</ul>'):'')
   +box('asks','Best questions','<ul>'+ask.map(t=>'<li>'+esc(t)+'</li>').join('')+'</ul>')
   +box('objs','Objections',answers().map(o=>'<details data-keep="'+o.key+'"'+(open.has(o.key)?' open':'')+'><summary>'+esc(o.say)+'</summary><p>'+esc(o.ammo)+'</p></details>').join('')+'<p class="last">Still a no? Mention the one 60 minute call, $399 CAD, then leave it.</p>')
   +'</div></div></div>'
 }
 return {esc,LIMIT,OBJECTIONS,mmss,times,parts,phone,answers,sheet,SCRIPT,PRICE,ONE_CALL,GENERIC_OFFER}
})
