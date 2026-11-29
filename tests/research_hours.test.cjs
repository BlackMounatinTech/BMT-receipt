const test=require('node:test'),assert=require('node:assert/strict');
const hours=require('../crm_static/research.js');
test('hours accept natural and 24-hour clocks including split and overnight periods',()=>{
 assert.deepEqual(hours.periods('7 AM–5 PM'),[[420,1020]]);
 assert.deepEqual(hours.periods('07:00-12:00, 1 PM to 5 PM'),[[420,720],[780,1020]]);
 assert.deepEqual(hours.periods('10 PM–2 AM'),[[1320,120]]);
 assert.deepEqual(hours.periods('12:00-24:00'),[[720,1440]]);
 assert.equal(hours.clock(1440),'24:00');
});
test('invalid clocks and ambiguous full-day ranges are rejected',()=>{
 for(const text of ['25:00–26:00','7:60–8:00','0 PM–5 PM','7 AM–7 AM','9 AM',''])assert.throws(()=>hours.periods(text));
 assert.throws(()=>hours.periods('24:00–01:00'));
});
