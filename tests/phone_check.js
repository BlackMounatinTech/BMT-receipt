// Run by tests/test_trades_phone.py. Exits non-zero on the first failed check.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),p=require('../trades/phone.js')
const plan=JSON.parse(fs.readFileSync(path.join(__dirname,'plan_fixture.json'),'utf8'))
for(const t of ['Call 604-555-0142.','(604) 555-0142','6045550142 (also WhatsApp)','+1 604 555 0142'])assert.equal(p.phone(t).tel,'+16045550142',t)
assert.equal(p.phone('thread 105116324220497',undefined,'Dec 30, 2026 at 7'),null);assert.equal(p.phone('none','604.555.0142').show,'604-555-0142')
const now=Date.parse('2026-12-30T20:00:00Z'),L=(id,x)=>({id,name:id,...x}),C=(lead,stage,scheduled='')=>({lead,stage,scheduled,note:''})
const g=p.people([L('late',{brief:{}}),L('soon',{}),L('old',{}),L('client',{client:true,plan}),L('cold',{cold:true,brief:{}}),L('idea',{plan,brief:{}}),L('planonly',{plan}),L('plain',{})],[C('late','Booked','2026-12-31T02:00:00Z'),C('soon','Booked','2026-12-31T01:00:00Z'),C('old','Booked','2026-12-20T01:00:00Z')],now)
assert.deepEqual(g.booked.map(e=>e.lead.id),['soon','late']);assert.deepEqual(g.rest.map(e=>e.lead.id),['idea'])
for(const lead of [L('a',{plan}),L('b',{})]){
 const c=p.cards(lead),o=p.objections(lead);assert.equal(c.length,5);assert.equal(o.length,8)
 assert.ok(c.every(k=>k.items.length>0&&k.items.length<=5&&k.items.every(i=>i.t)));assert.ok(o.every(x=>x.ammo));assert.ok(c[4].items[0].t.includes('$1,199'))
 assert.ok(!/undefined/.test(JSON.stringify([c,o])))
}
assert.ok(!/[\u2013\u2014!]/.test(JSON.stringify([p.cards(L('b',{})),p.objections(L('b',{}))])))
console.log('phone checks passed')
