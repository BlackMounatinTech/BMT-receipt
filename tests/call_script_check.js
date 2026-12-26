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

// A plan fills the blocks in Michael's order.
const b=cs.blocks(lead());assert.equal(b.length,5);assert.deepEqual(b.map(x=>x.span),['0:00 to 3:00','3:00 to 5:00','5:00 to 10:00','10:00 to 11:00','11:00 to 15:00'])
assert.deepEqual(b[0].lines.map(l=>l.k),['ask','ask','say','ask','say']);assert.deepEqual(b[0].lines.map(l=>l.t),PLAN.rapport)
assert.deepEqual(b[1].lines.map(l=>l.k),['say','ask','ask','ask','ask']);assert.equal(b[1].lines[0].t,PLAN.confirm);assert.equal(b[1].lines[1].t,cs.CHANGED);assert.equal(b[1].lines[2].t,cs.AGREE);assert.deepEqual(b[1].lines.slice(3).map(l=>l.t),PLAN.check)
assert.equal(b[2].lines[0].t,'Example: One job at the opening price.');assert.deepEqual(b[2].steps,PLAN.steps);assert.equal(b[2].pains.length,2);assert.equal(b[2].levers.length,2)
assert.deepEqual(b[3].lines.map(l=>l.k),['say','say','do']);assert.deepEqual(b[3].lines.slice(0,2).map(l=>l.t),PLAN.recap);assert.equal(b[3].lines[2].t,PLAN.owed[0])
assert.deepEqual(b[4].lines,[{k:'ask',t:PLAN.offer}])
assert.ok(b[4].price[0].t.startsWith(cs.PRICE+' We’d build it around getting your prices right before launch.'));assert.ok(b[4].price.some(l=>/\$299 CAD/.test(l.t)));assert.ok(b[4].price.some(l=>/verified process/.test(l.t)))
assert.deepEqual(b[4].objections.map(o=>o.key),['price','think','partner','busy','guide','works','someone']);assert.ok(b[4].objections.every(o=>o.ask.length===2))
assert.equal(b[4].objections[0].ammo,PLAN.objections.price);assert.equal(b[4].objections[2].ammo,'')
assert.ok(b[4].close.some(l=>/Do not push/.test(l.t)));assert.ok(b[4].close.some(l=>/Ask before going past 15 minutes/.test(l.t)))
// Offer facts match the playbook.
assert.match(cs.PRICE,/\$1,199 Canadian/);assert.match(cs.PRICE,/30 days/);assert.match(cs.PRICE,/three private half-hour calls/);assert.match(cs.PRICE,/written plan for the next 90 days/)

// Whole page: every plan field shows, in call order.
const html=cs.html(lead(),CALL,{zone:'America/Creston'}),flat=text(html)
const every=[...PLAN.about,...PLAN.watch,...PLAN.ready,...PLAN.owed,...PLAN.rapport,PLAN.confirm,...PLAN.check,...PLAN.steps,...PLAN.recap,PLAN.offer,PLAN.build,...PLAN.pains.flatMap(c=>[c.title,c.ask,c.ammo]),...PLAN.levers.flatMap(c=>[c.title,c.ask,c.ammo]),...Object.values(PLAN.objections),PLAN.videos[0].title,PLAN.videos[0].channel,PLAN.videos[0].why,'About them','Tips for you','Have handy','Still open from your chats','Pain points to hit','Levers to hit','If they push back','Test contractor']
for(const t of every)assert.ok(flat.includes(t),'missing: '+t)
const at=t=>flat.indexOf(t);const order=[PLAN.rapport[0],PLAN.confirm,PLAN.check[0],PLAN.steps[0],PLAN.pains[0].title,PLAN.levers[0].title,PLAN.recap[0],PLAN.offer,'If they say yes','If they push back'].map(at)
assert.ok(order.every((n,i)=>n>=0&&(i===0||n>order[i-1])),'call order '+order)
assert.equal((html.match(/class="cs-step"/g)||[]).length,5);assert.equal((html.match(/data-tick="p\d"/g)||[]).length,2);assert.equal((html.match(/data-tick="l\d"/g)||[]).length,2)
assert.equal((html.match(/<details class="cs-obj"/g)||[]).length,7);assert.ok(html.includes('<details class="cs-price">'));assert.ok(html.includes('<details class="cs-videos">'))
assert.match(flat,/Mon, Dec 28, 1:00 PM your time/);assert.match(flat,/2:00 PM CST their time/)
assert.ok(html.includes('href="https://www.youtube.com/watch?v=abcdefghijk"')&&html.includes('rel="noopener noreferrer"'))
// Nothing the app adds uses a dash, an exclamation mark or an emoji.
assert.ok(!/[\u2013\u2014!\u{1F300}-\u{1FAFF}]/u.test(flat),'banned character in generated copy');assert.ok(!/ - /.test(flat),'spaced hyphen')

// Ticks and the gate before the ask.
let g=cs.gate(lead(),[]);assert.deepEqual([g.hit,g.total,g.pains,g.levers],[0,4,[0,2],[0,2]]);assert.equal(g.text,'Before you ask: pain points 0 of 2, levers 0 of 2.');assert.equal(g.open.length,4)
g=cs.gate(lead(),['p0','l1','nonsense']);assert.deepEqual([g.hit,g.pains,g.levers],[2,[1,2],[1,2]]);assert.deepEqual(g.open,['Travel eats the margin','Fix it before the first customer'])
g=cs.gate(lead(),['p0','p1','l0','l1']);assert.equal(g.text,'Everything is hit. Go ahead and ask.');assert.deepEqual(g.open,[])
assert.deepEqual(cs.gate({id:'x',name:'x'},['p0']),{hit:0,total:0,pains:[0,0],levers:[0,0],open:[],text:''})
const ticked=cs.html(lead(),CALL,{ticks:['p1','l0']});assert.equal((ticked.match(/ checked>/g)||[]).length,2);assert.ok(/data-tick="p1" checked/.test(ticked));assert.ok(/data-count="pains">1 of 2</.test(ticked));assert.ok(/Still open: Prices are untested · A written plan/.test(text(ticked)))
const done=cs.html(lead(),CALL,{ticks:['p0','p1','l0','l1']});assert.ok(done.includes('Everything is hit.'));assert.ok(done.includes('class="cs-gate done"'));assert.ok(!cs.html(lead(),CALL,{ticks:['p0']}).includes('cs-gate done'));assert.ok(/data-gate-open hidden>/.test(done))

// Without a plan: Michael's flow with generic instructions, nothing claimed about the person, no checklists.
const bare=cs.html({id:'abc',name:'Test contractor',brief:{pain:'Prices are untested.'}},CALL,{}),bt=text(bare)
assert.match(bt,/no tailored plan saved yet/);assert.ok(!bare.includes('cs-pre'));assert.equal((bare.match(/class="cs-step"/g)||[]).length,5);assert.ok(!bare.includes('data-tick'));assert.ok(!bare.includes('data-gate'))
assert.match(bt,/How do I say your name\?/);assert.match(bt,/How old are you/);assert.match(bt,/Do you want continued coaching and support with this\?/);assert.match(bt,/We’d build it around …/);assert.equal((bare.match(/<details class="cs-obj"/g)||[]).length,7);assert.ok(!bare.includes('cs-ammo-line'))
assert.ok(!/[\u2013\u2014!]/.test(bt));assert.equal(cs.blocks({id:'x',name:'x'}).length,5)
// A plan in an older shape does not break the page.
const old=cs.html(lead({plan:{zone:'America/Chicago',opener:'Hi',confirm:'x',check:['a'],example:'e',steps:['s'],watch:[],ready:[],owed:[],recap:['r'],build:'around x.'}}),CALL,{});assert.match(text(old),/no tailored plan saved yet/)

// Plan text is escaped everywhere. Quotes, tags and entities stay text.
const evil='<img src=x onerror=alert(1)> "q" \'s\' &amp;'
const E=clone(PLAN);for(const k of ['confirm','example','offer','build'])E[k]=evil;for(const k of ['about','watch','ready','owed','rapport','check','steps','recap'])E[k]=[evil,evil,evil,evil,evil].slice(0,PLAN[k].length)
for(const k of ['pains','levers'])E[k]=E[k].map(()=>({title:evil,ask:evil,ammo:evil}));E.objections={price:evil};E.videos=[{title:evil,channel:evil,url:'javascript:alert(1)',why:evil},{title:evil,channel:evil,url:'https://www.youtube.com/watch?v=abcdefghijk" onclick="x',why:evil}]
const out=cs.html(lead({name:evil,plan:E}),CALL,{});assert.ok(!/<img/i.test(out),'raw tag leaked');assert.ok(!/onerror=alert\(1\)>/.test(out));assert.ok((out.match(/&lt;img src=x onerror=alert\(1\)&gt;/g)||[]).length>=40)
assert.ok(!/href="javascript/i.test(out),'unsafe link');assert.ok(!/onclick=/.test(out.replace(/&quot;/g,'')) || !/<a [^>]*onclick=/.test(out));assert.equal((out.match(/<a /g)||[]).length,0,'bad urls must not become links')

// Times: booked calls show both clocks, bad zones and other stages degrade quietly.
assert.deepEqual(cs.times(CALL,PLAN,{zone:'America/Creston'}),{mine:'Mon, Dec 28, 1:00 PM',theirs:'2:00 PM CST',stage:'Booked'})
assert.equal(cs.times(CALL,Object.assign({},PLAN,{zone:'Not/AZone'}),{zone:'America/Creston'}).theirs,'')
assert.equal(cs.times(CALL,PLAN,{zone:'Not/AZone'}).mine,'')
assert.equal(cs.times(Object.assign({},CALL,{stage:'Completed'}),PLAN,{}).mine,'');assert.match(cs.html(lead(),Object.assign({},CALL,{stage:'Completed'}),{}),/<b>Completed<\/b>/)
assert.equal(cs.times(null,PLAN,{}).mine,'');assert.ok(cs.html(lead(),null,{}).includes('cs-head'))
// Empty optional lists leave their boxes out.
const quiet=cs.html(lead({plan:Object.assign(clone(PLAN),{watch:[],ready:[],owed:[],videos:[]})}),CALL,{});assert.ok(!quiet.includes('Tips for you')&&!quiet.includes('Have handy')&&!quiet.includes('Still open from your chats')&&!quiet.includes('cs-videos'))
assert.deepEqual(cs.blocks(lead({plan:Object.assign(clone(PLAN),{owed:[]})}))[3].lines.map(l=>l.k),['say','say'])
console.log('call script checks passed')
