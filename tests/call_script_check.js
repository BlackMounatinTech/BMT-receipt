// Run by tests/test_trades_script.py. Exits non-zero on the first failed check.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),cs=require('../trades/call_script.js')
const PLAN=JSON.parse(fs.readFileSync(path.join(__dirname,'plan_fixture.json'),'utf8')),clone=o=>JSON.parse(JSON.stringify(o))
const CALL={lead:'abc',stage:'Booked',scheduled:'2026-12-28T20:00:00+00:00',note:'Call 604-555-0142'}
const BRIEF={pain:'Prices are untested.',help:'One example clean.',timezone:'Central',trade:'Cleaning',location:'Memphis'}
const lead=(extra={})=>Object.assign({id:'abc',name:'Test contractor',brief:BRIEF,plan:PLAN},extra)
const text=h=>h.replace(/<[^>]+>/g,' ').replace(/&#39;/g,"'").replace(/&amp;/g,'&').replace(/&quot;/g,'"').replace(/\s+/g,' ')
const env={zone:'America/Creston',mock:'http://127.0.0.1:4318/phone.html?lead=abc'}
assert.equal(cs.mmss(125),'2:05');assert.equal(cs.mmss(NaN),'0:00')

// The parts the phone page and the sheet are built from.
const x=cs.parts(lead());assert.deepEqual(x.points.map(c=>c.title),[...PLAN.pains,...PLAN.levers].map(c=>c.title))
assert.deepEqual(x.objections.map(o=>o.key),['price','think','partner','busy','guide','works','someone'])
assert.equal(x.offer.price,cs.PRICE+' We’d build it around getting your prices right before launch.')
assert.match(cs.PRICE,/\$1,199 Canadian/);assert.match(cs.PRICE,/60 days, so your first 90 days are covered/)

// The sheet: call buttons, problem, a few questions, offer, answers.
const html=cs.sheet(lead(),CALL,env),flat=text(html)
assert.match(flat,/Mon, Dec 28, 1:00 PM · 2:00 PM CST for them/);assert.ok(html.includes('href="tel:+16045550142"'));assert.ok(html.includes('href="'+env.mock+'" data-mock'))
const order=['Their pain points',PLAN.pains[0].title,PLAN.pains[0].ammo,'Question tree','giving you the most trouble right now','If they say','Then ask','Save this for later','Your pitch','Do you want a hand','$1,199 Canadian','Objections','First, bring back what they told you','What it means:','scale of 1 to 10','$399 Canadian','The ideal call',cs.SCRIPT[0].say,cs.SCRIPT[0].they].map(t=>flat.indexOf(t))
assert.ok(order.every((n,i)=>n>=0&&(i===0||n>order[i-1])),'order '+order)
assert.equal((html.match(/<details/g)||[]).length,7);assert.ok(!html.includes(' open>'))
assert.equal((cs.sheet(lead(),CALL,{open:['price','later']}).match(/ open>/g)||[]).length,2)
const own=cs.sheet(lead({plan:{...PLAN,script:[{title:'Say hi',say:'Hey Jas <b>',they:'<i>yo',why:'w'}]}}),CALL,{bare:true});assert.ok(own.includes('Hey Jas &lt;b&gt;')&&own.includes('&lt;i&gt;yo')&&!own.includes('Mock call')&&!own.includes(cs.SCRIPT[1].say))
// Without a plan, a call or a number: general questions, nothing broken.
const bare=text(cs.sheet({id:'abc',name:'x'},null,{}));assert.match(bare,/No time locked in/);assert.match(bare,/giving you the most trouble right now/);assert.ok(!/undefined|null|Call \d|[\u2013\u2014!]/.test(bare))
assert.match(text(cs.sheet(lead({plan:{zone:'x',check:['a']}}),CALL,{})),/giving you the most trouble right now/)
// Saved text is escaped.
const evil='<img src=x onerror=alert(1)> "q"',P=clone(PLAN);P.check=[evil];P.tree=[{pain:evil,ask:evil,why:evil,back:evil,next:[{hear:evil,ask:evil,then:evil}]}];P.pains=[{title:evil,ask:evil,ammo:evil}];P.offer=evil;P.objections={price:evil}
const out=cs.sheet(lead({plan:P,brief:{...BRIEF,pain:evil,help:evil}}),CALL,{mock:'"><img>'});assert.ok(!/<img/i.test(out))
// Times.
assert.deepEqual(cs.times(CALL,PLAN,{zone:'America/Creston'}),{mine:'Mon, Dec 28, 1:00 PM',theirs:'2:00 PM CST',stage:'Booked',suggested:false})
assert.equal(cs.times(CALL,{...PLAN,zone:'Not/AZone'},{zone:'America/Creston'}).theirs,'');assert.equal(cs.times(null,PLAN,{}).mine,'')
// A time we offered shows as suggested until three hours after it passes.
const OFFER={...CALL,stage:'Interested'},near=Date.parse(CALL.scheduled)
assert.equal(cs.times(OFFER,PLAN,{zone:'America/Creston',now:near}).mine,'Mon, Dec 28, 1:00 PM');assert.equal(cs.times(OFFER,PLAN,{zone:'America/Creston',now:near}).suggested,true)
assert.equal(cs.times(OFFER,PLAN,{now:near+4*3600e3}).mine,'');assert.equal(cs.suggested({...OFFER,scheduled:''},near),0)
assert.match(text(cs.sheet(lead(),OFFER,{...env,now:near})),/Suggested time: Mon, Dec 28, 1:00 PM/);assert.ok(!text(cs.sheet(lead(),CALL,env)).includes('Suggested time'))
console.log('call script checks passed')
