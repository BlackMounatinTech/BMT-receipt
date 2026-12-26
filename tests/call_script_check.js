// Run by tests/test_trades_script.py. Exits non-zero on the first failed check.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),cs=require('../trades/call_script.js')
const PLAN=JSON.parse(fs.readFileSync(path.join(__dirname,'plan_fixture.json'),'utf8'))
const CALL={lead:'abc',stage:'Booked',scheduled:'2026-12-28T20:00:00+00:00'}
const lead=(extra={})=>Object.assign({id:'abc',name:'Test contractor',plan:PLAN},extra)
const text=h=>h.replace(/<[^>]+>/g,' ').replace(/&#39;/g,"'").replace(/&amp;/g,'&').replace(/&quot;/g,'"').replace(/\s+/g,' ')
const clone=o=>JSON.parse(JSON.stringify(o))

// The call clock maps onto Michael's flow: niceties, the problem, working it, wrap up, the offer.
const marks=[[0,0],[179.9,0],[180,1],[299,1],[300,2],[599,2],[600,3],[659,3],[660,4],[899.9,4],[900,5],[4000,5]]
for(const [s,i] of marks)assert.equal(cs.at(s),i,'at('+s+')')
for(const bad of [-1,NaN,undefined,null,'5',Infinity])assert.equal(cs.at(bad),-1,'at('+bad+')')
assert.equal(cs.mmss(125),'2:05');assert.equal(cs.mmss(-4),'0:00');assert.equal(cs.mmss(NaN),'0:00')
assert.equal(cs.status(0).text,'Niceties · 0:00 to 3:00');assert.equal(cs.status(250).index,1);assert.equal(cs.status(250).clock,'4:10')
assert.equal(cs.status(900).over,true);assert.match(cs.status(901).text,/Past 15 minutes/);assert.equal(cs.status(1500).pct,100);assert.equal(cs.status(450).pct,50)
assert.equal(cs.status(undefined).index,-1);assert.equal(cs.status(undefined).over,false)
assert.deepEqual(cs.BLOCKS.map(b=>[b.from,b.to]),[[0,180],[180,300],[300,600],[600,660],[660,900]])
assert.deepEqual(cs.BLOCKS.map(b=>b.title),['Niceties','Into the problem','Work through it together','Wrap up','Coaching offer, price, objections'])

// A plan fills the four parts: info, key points, questions, objections.
const x=cs.parts(lead())
assert.deepEqual(x.info,{about:PLAN.about,chat:[],unsure:PLAN.watch,open:PLAN.owed,ready:PLAN.ready,videos:PLAN.videos})
assert.deepEqual(x.points.map(c=>c.id),['p0','p1','l0','l1']);assert.deepEqual(x.points.map(c=>c.title),[...PLAN.pains,...PLAN.levers].map(c=>c.title));assert.ok(x.points.every(c=>!('ask' in c)))
assert.deepEqual(x.questions.know,['Hey, how\'s it going?','How do I say your name?','How was your Christmas?'])
assert.deepEqual(x.questions.business,[...PLAN.check,...[...PLAN.pains,...PLAN.levers].map(c=>c.ask)])
assert.equal(x.offer.ask,PLAN.offer);assert.equal(x.offer.price,cs.PRICE+' We’d build it around getting your prices right before launch.')
assert.ok(x.offer.notes.some(t=>/\$399 CAD/.test(t)));assert.ok(x.offer.notes.some(t=>/verified process/.test(t)));assert.ok(x.offer.notes.some(t=>/Do not push/.test(t)));assert.ok(x.offer.notes.some(t=>/Ask before going past 15 minutes/.test(t)))
assert.deepEqual(x.objections.map(o=>o.key),['price','think','partner','busy','guide','works','someone']);assert.ok(x.objections.every(o=>o.ask.length===2))
assert.equal(x.objections[0].ammo,PLAN.objections.price);assert.equal(x.objections[2].ammo,'')
// Offer facts match the playbook.
assert.match(cs.PRICE,/\$1,199 Canadian/);assert.match(cs.PRICE,/30 days/);assert.match(cs.PRICE,/three private half-hour calls/);assert.match(cs.PRICE,/written plan for the next 60 days, so your first 90 days are covered/)

// Whole page: the four parts, in Michael's order, with everything they hold.
const html=cs.html(lead(),CALL,{zone:'America/Creston'}),flat=text(html)
assert.deepEqual([...html.matchAll(/data-part="(\w+)"/g)].map(m=>m[1]),['info','points','questions','objections'])
const every=[...PLAN.about,...PLAN.watch,...PLAN.ready,...PLAN.owed,...PLAN.check,PLAN.offer,PLAN.build,...[...PLAN.pains,...PLAN.levers].flatMap(c=>[c.title,c.ask,c.ammo]),...Object.values(PLAN.objections),...PLAN.videos.flatMap(v=>[v.title,v.channel,v.why]),...cs.OBJECTIONS.map(o=>o.say)]
for(const t of every)assert.ok(flat.includes(t),'missing: '+t)
const order=['Info on Test contractor',PLAN.about[0],'Key points to hit',PLAN.pains[0].title,PLAN.levers[0].title,PLAN.offer,'Questions to ask',PLAN.check[0],'Objections to handle',PLAN.objections.price].map(t=>flat.indexOf(t))
assert.ok(order.every((n,i)=>n>=0&&(i===0||n>order[i-1])),'part order '+order)
// It is points, not a script: nothing word for word to read out.
for(const t of [PLAN.confirm,PLAN.recap[0],PLAN.steps[0],PLAN.rapport[4],"I'm Michael."])assert.ok(!flat.includes(t),'script line shown: '+t)
assert.equal((html.match(/data-tick="p\d"/g)||[]).length,2);assert.equal((html.match(/data-tick="l\d"/g)||[]).length,2);assert.equal((html.match(/data-obj="/g)||[]).length,7)
assert.ok(html.includes('<details class="cs-price">'));assert.ok(html.includes('<details class="cs-videos">'))
assert.match(flat,/Mon, Dec 28, 1:00 PM your time/);assert.match(flat,/2:00 PM CST their time/)
assert.ok(html.includes('href="https://www.youtube.com/watch?v=abcdefghijk"')&&html.includes('rel="noopener noreferrer"'))
// Nothing the app adds uses a dash, an exclamation mark or an emoji.
assert.ok(!/[\u2013\u2014!\u{1F300}-\u{1FAFF}]/u.test(flat),'banned character in generated copy');assert.ok(!/ - /.test(flat),'spaced hyphen')

// Ticks and the count.
let g=cs.gate(lead(),[]);assert.deepEqual([g.hit,g.total,g.text,g.open.length],[0,4,'0 of 4 hit',4])
g=cs.gate(lead(),['p0','l1','nonsense']);assert.equal(g.hit,2);assert.deepEqual(g.open,['Travel eats the margin','Fix it before the first customer'])
g=cs.gate(lead(),['p0','p1','l0','l1']);assert.equal(g.text,'4 of 4 hit');assert.deepEqual(g.open,[])
assert.deepEqual(cs.gate({id:'x',name:'x'},['p0']),{hit:0,total:0,open:[],text:''})
const ticked=cs.html(lead(),CALL,{ticks:['p1','l0']});assert.equal((ticked.match(/ checked>/g)||[]).length,2);assert.ok(/data-tick="p1" checked/.test(ticked));assert.ok(/data-count>2 of 4 hit</.test(ticked))

// Without a plan: the same four parts with general points, nothing claimed about the person, nothing to tick.
const bare=cs.html({id:'abc',name:'Test contractor',brief:{pain:'Prices are untested.'}},CALL,{}),bt=text(bare)
assert.match(bt,/No tailored plan saved yet/);assert.equal((bare.match(/data-part="/g)||[]).length,4);assert.ok(!bare.includes('data-tick')&&!bare.includes('data-count')&&!bare.includes('undefined'));assert.ok(!bt.includes('Prices are untested'))
assert.match(bt,/Do you want continued coaching and support with this\?/);assert.equal((bare.match(/data-obj="/g)||[]).length,7);assert.ok(!/[\u2013\u2014!]/.test(bt))
// A plan in an older shape does not break the page.
const old=cs.html(lead({plan:{zone:'America/Chicago',opener:'Hi',confirm:'x',check:['a'],example:'e',steps:['s'],watch:[],ready:[],owed:[],recap:['r'],build:'around x.'}}),CALL,{});assert.match(text(old),/No tailored plan saved yet/)

// Plan text is escaped everywhere. Quotes, tags and entities stay text.
const evil='<img src=x onerror=alert(1)> "q" \'s\' &amp;'
const E=clone(PLAN);for(const k of ['confirm','example','offer','build'])E[k]=evil;for(const k of ['about','watch','ready','owed','rapport','check','steps','recap'])E[k]=[evil,evil,evil,evil,evil].slice(0,PLAN[k].length)
for(const k of ['pains','levers'])E[k]=E[k].map(()=>({title:evil,ask:evil,ammo:evil}));E.objections={price:evil};E.videos=[{title:evil,channel:evil,url:'javascript:alert(1)',why:evil},{title:evil,channel:evil,url:'https://www.youtube.com/watch?v=abcdefghijk" onclick="x',why:evil}]
const out=cs.html(lead({name:evil,plan:E}),CALL,{});assert.ok(!/<img/i.test(out),'raw tag leaked');assert.ok(!/onerror=alert\(1\)>/.test(out));assert.ok((out.match(/&lt;img src=x onerror=alert\(1\)&gt;/g)||[]).length>=25)
assert.ok(!/href="javascript/i.test(out),'unsafe link');assert.ok(!/onclick=/.test(out.replace(/&quot;/g,'')) || !/<a [^>]*onclick=/.test(out));assert.equal((out.match(/<a /g)||[]).length,0,'bad urls must not become links')

// Times: booked calls show both clocks, bad zones and other stages degrade quietly.
assert.deepEqual(cs.times(CALL,PLAN,{zone:'America/Creston'}),{mine:'Mon, Dec 28, 1:00 PM',theirs:'2:00 PM CST',stage:'Booked'})
assert.equal(cs.times(CALL,Object.assign({},PLAN,{zone:'Not/AZone'}),{zone:'America/Creston'}).theirs,'')
assert.equal(cs.times(CALL,PLAN,{zone:'Not/AZone'}).mine,'')
assert.equal(cs.times(Object.assign({},CALL,{stage:'Completed'}),PLAN,{}).mine,'');assert.match(cs.html(lead(),Object.assign({},CALL,{stage:'Completed'}),{}),/<b>Completed<\/b>/)
assert.equal(cs.times(null,PLAN,{}).mine,'');assert.ok(cs.html(lead(),null,{}).includes('cs-head'))
const chat=text(cs.html(lead({plan:Object.assign(clone(PLAN),{chat:['You offered the call.','They said yes.']})}),CALL,{}));assert.match(chat,/What you two have said so far You offered the call\. They said yes\./);assert.ok(!flat.includes('What you two have said'))
// Empty optional lists leave their boxes out.
const quiet=cs.html(lead({plan:Object.assign(clone(PLAN),{watch:[],ready:[],owed:[],videos:[]})}),CALL,{});assert.ok(!quiet.includes('Not sure yet')&&!quiet.includes('Have handy')&&!quiet.includes('Still open from your chats')&&!quiet.includes('cs-videos'))
console.log('call script checks passed')
