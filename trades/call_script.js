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
 // A time we offered that they have not agreed to yet. It drops off three hours after it passes.
 const suggested=(call,now)=>call&&['Offered','Interested'].includes(call.stage)&&Date.parse(call.scheduled)>now-3*3600e3?Date.parse(call.scheduled):0
 function times(call,plan,env){
  const out={mine:'',theirs:'',stage:call?call.stage:'',suggested:!!suggested(call,env&&env.now||Date.now())}
  const t=call&&(call.stage==='Booked'||out.suggested)?Date.parse(call.scheduled):NaN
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
  {key:'price',means:'They might not have the money, or they might not see why it’s worth it yet. Your job is to find out which one.',say:'“That’s a lot of money.”',steps:['“On a scale of 1 to 10, how much do you want this?”','“Why didn’t you say lower?” Let them finish. Their answer is why they should buy.','“Is it that you don’t have it right now, or you’re not sure you’ll make it back?”','Not sure: “What do you make on one job? So how many would pay for this?”','Don’t have it: “When does it come in?” Book the start for that day.']},
  {key:'later',means:'Most people who say this forget, or change their mind. It’s not a no. Find out what they’re really waiting for.',say:'“I’ll pay in a day or two.”',steps:['“No worries. Is it the money, or is there something you’re still not sure about?”','Bring up their problem. “What happens if that’s still the same next week?”','Before you hang up, agree on the day and time they pay, and book the first call right after.']},
  {key:'think',means:'Something is bugging them and they don’t want to say it. Help them say it out loud.',say:'“I need to think about it.”',steps:['“For sure. What part do you want to think about, the money, the time, or if it’ll work for you?”','Talk through that one thing, then ask again.']},
  {key:'partner',means:'They don’t want to decide alone, and that’s fair. Find out if they want it themselves first.',say:'“I need to talk to my partner.”',steps:['“Makes sense. What do you think they’ll say?”','“If they said yes, would you want to do it?”','Yes: “Let’s get all three of us on a call. Does tomorrow work?”']},
  {key:'guide',means:'They think they can do it without you, and maybe they can. Be nice about it and help anyway.',say:'“Let me try it on my own first.”',steps:['“For sure, do that part tonight either way.”','“Which part do you think you’d get stuck on?” Offer to help with that part.']},
  {key:'busy',means:'They think this is more work. Show them it’s meant to save them time.',say:'“I’m too busy right now.”',steps:['“I hear you. Is it going to slow down soon, or get busier?”','“So would it be easier to set this up before that?”']},
  {key:'works',means:'They’re scared of wasting their money. Be honest and never promise they’ll make money.',say:'“How do I know it’ll work for me?”',steps:['“What part are you worried won’t work?”','“I helped my buddy with his excavation company. I showed him how to quote, run ads and set up his socials. It’s the same stuff we’d do with you.”','Don’t promise results. If they ask, they’d be one of the first paid clients.']}
 ]
 const answers=()=>ANSWERS.map(a=>({key:a.key,say:a.say,means:a.means,steps:a.steps,ammo:a.steps.join('\n')}))
 // Used until somebody has an ideal call of their own.
 const SCRIPT=[
  {title:'Say hi',say:'Hey, it’s Michael. How’s your day going?',they:'Good, thanks. How about you?',why:'Start like a friend. People buy from people they like.'},
  {title:'Get into it',say:'Good, thanks. So what’s giving you the most trouble with the business right now?',they:'Honestly, just getting enough work.',why:'Let them tell you the problem in their own words.'},
  {title:'Make it real',say:'What happens if that’s still the same a month from now?',they:'I’d be in a tough spot.',why:'Now they’re telling you why it matters. Don’t cut in.'},
  {title:'Solve one thing',say:'Let’s take your last job and work through it together. How did they find you?',they:'A friend told them about me.',why:'Give them real help for free. One thing is enough.'},
  {title:'Check',say:'Does that help? What’s still on your mind?',they:'Yeah. I still don’t know how to do the rest of it.',why:'Whatever they say here is what they still need help with.'},
  {title:'Offer help',say:'Do you want a hand getting this all locked in?',they:'Yeah, what would that look like?',why:'You asked permission first, so it doesn’t feel like a sales pitch.'},
  {title:'Explain the plan',say:'We do your first call within 7 days, and I build your plan. You get three calls over 30 days, and you can text me when you’re stuck. Then I write your plan for the next 60.',they:'Okay. How much is it?',why:'Tell them what they get before the price.'},
  {title:'Say the price',say:'It’s $1,199 Canadian. You want to get started?',they:'Yeah, let’s do it.',why:'Say it, then stop talking. If they push back, look at the objections above.'},
  {title:'Get it done',say:'Sweet. I’m sending you the link right now. Stay on with me while you do it.',they:'Okay, it went through.',why:'Then book their first call before you hang up.'}
 ]

 // Big questions, and where each answer leads. Used until somebody has a tree of their own.
 const TREE=[
  {pain:'Their biggest problem',ask:'What’s giving you the most trouble right now?',why:'Let them pick the problem. Then find out the reason behind it.',back:'You told me your biggest problem is ____. What’s going to change that if you wait?',next:[
   {hear:'Not enough work',ask:'Why do you think there isn’t enough coming in?',then:'What’s stopped you from fixing that?'},
   {hear:'Not enough time',ask:'What’s eating most of it?',then:'What would you want off your plate first?'},
   {hear:'I don’t know what to charge',ask:'What makes it hard to pick a price?',then:'How do you find out if a price was too low?'}]},
  {pain:'What’s in the way',ask:'What’s stopped you from fixing that so far?',why:'This tells you if they need to learn how, or if they just don’t get the time.',back:'You told me it’s not fixed yet because ____. What would be different if you keep doing it alone?',next:[
   {hear:'I don’t know how',ask:'Where do you get stuck?',then:'If somebody showed you what to do first, would you do it?'},
   {hear:'I don’t have time',ask:'When do you get to work on it?',then:'If you keep going like that, when will it be done?'},
   {hear:'I tried and it didn’t work',ask:'What did you try?',then:'Do you know why it didn’t work?'}]},
  {pain:'What it means if nothing changes',ask:'If this is still the same three months from now, what does that mean for you?',why:'Ask this one last. They tell you why it matters, and then you ask if they want a hand.',back:'You told me if nothing changes, ____. Do you still want to fix that?',next:[
   {hear:'That would be tough',ask:'What would it stop you from doing?',then:'Do you want to fix it on your own, or do you want a hand with it?'},
   {hear:'I’d figure it out',ask:'What’s kept you from figuring it out so far?',then:'Would it go faster if somebody showed you how?'}]}
 ]

 // The whole sheet for one person: call buttons, pain points, the question tree, the pitch and objections explained simply, then the ideal call.
 function sheet(lead,call,env){
  env=env||{}
  const p=planOf(lead),tm=times(call,p,env),b=lead.brief||{},n=phone(call&&call.note,b.timezone),open=new Set(env.open||[])
  const tree=p&&Array.isArray(p.tree)?p.tree:TREE
  const pains=p?p.pains.slice(0,3).map(c=>'<li><b>'+esc(c.title)+'</b>'+esc(c.ammo)+'</li>'):b.pain?['<li>'+esc(b.pain)+'</li>']:[]
  const script=p&&Array.isArray(p.script)?p.script:SCRIPT
  const box=(cls,title,intro,body)=>'<section class="'+cls+'"><h3>'+title+'</h3><p class="intro">'+intro+'</p>'+body+'</section>'
  return '<div class="sheet">'+(env.bare?'':'<p class="when">'+(tm.mine?'<b>'+(tm.suggested?'Suggested time: ':'')+esc(tm.mine)+'</b>'+(tm.theirs&&!tm.mine.endsWith(tm.theirs.replace(/ [A-Z+\-\d:]+$/,''))?' · '+esc(tm.theirs)+' for them':''):'<b>'+(tm.stage==='Completed'||tm.stage==='No show'?esc(tm.stage):'No time locked in')+'</b>')+'</p>'
   +'<div class="callbtns"><a class="mock" href="'+esc(env.mock||'#')+'" data-mock target="_blank" rel="noopener noreferrer">Mock call</a>'+(n?'<a class="real" href="tel:'+n.tel+'">Call '+n.show+'</a>':'')+'</div>')
   +(pains.length?box('pains','Their pain points','This is what’s hurting their business. Bring these up on the call.','<ul>'+pains.join('')+'</ul>'):'')
   +box('tree','Question tree','Each big question is about one of their problems. The branches help you find the reason behind it. Follow the one that sounds closest to what they say, and write down their answer. If it’s not a problem for them, go to the next one.',tree.map((q,i)=>'<div class="root"><b>Big question '+(i+1)+(q.pain?' · '+esc(q.pain):'')+'</b>'+esc(q.ask)+'</div><p class="why">Why: '+esc(q.why)+'</p><ul class="branches">'+q.next.map(n=>'<li><span class="hear">If they say: “'+esc(n.hear)+'”</span><span class="ask">Ask: '+esc(n.ask)+'</span><span class="then">Then ask: '+esc(n.then)+'</span></li>').join('')+'</ul>'+(q.back?'<p class="back"><b>Save this for later</b>“'+esc(q.back)+'”</p>':'')).join(''))
   +box('pitch','Your pitch','Only pitch after you’ve helped them with one thing. Do it in these three steps.',[['Offer help','Ask first. Wait for them to say yes.'],['Explain the plan','Tell them what they get.'],['Say the price','Then stop talking and wait. Don’t be the first one to talk.']].map(([t,tip],i)=>'<div class="step"><b>'+(i+1)+'. '+tip+'</b><p>“'+esc((script.find(c=>c.title===t)||SCRIPT.find(c=>c.title===t)).say)+'”</p></div>').join(''))
   +box('objs','Objections','This is what they might say when they’re not sure about buying. Tap one to see what it means and what to do.',(tree.some(q=>q.back)?'<div class="remind"><b>First, bring back what they told you</b><p>Fill in the blank with their own words. Pick the one that mattered most to them, then wait for their answer.</p><ul>'+tree.filter(q=>q.back).map(q=>'<li>“'+esc(q.back)+'”</li>').join('')+'</ul></div>':'')+answers().map(o=>'<details data-keep="'+o.key+'"'+(open.has(o.key)?' open':'')+'><summary>'+esc(o.say)+'</summary><p><b>What it means:</b> '+esc(o.means)+'</p><p><b>What to do:</b></p><ol>'+o.steps.map(t=>'<li>'+esc(t)+'</li>').join('')+'</ol></details>').join('')+'<p class="last">If it’s still a no, tell them about the one 60 minute call for $399 Canadian. Say it once, then leave it.</p>')
   +box('script','The ideal call','This is how a great call could go. Their answers are made up from what they’ve told you, so the real ones will be different. Don’t read it word for word.',script.map((c,i)=>'<div class="turn"><h4>'+(i+1)+'. '+esc(c.title)+'</h4><p class="you"><i>You</i>'+esc(c.say)+'</p>'+(c.they?'<p class="them"><i>Them</i>'+esc(c.they)+'</p>':'')+(c.why?'<p class="why">Why: '+esc(c.why)+'</p>':'')+'</div>').join(''))
   +'</div>'
 }
 return {esc,LIMIT,OBJECTIONS,mmss,suggested,times,parts,phone,answers,sheet,SCRIPT,PRICE,ONE_CALL,GENERIC_OFFER}
})
