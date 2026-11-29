const test=require('node:test'), assert=require('node:assert/strict');
const list=require('../crm_static/outreach_list.js');
const rows=[{id:1,company:'Alpha',last_contacted_at:'2026-11-24',contact_method:'Facebook DM',status:'Contacted'}, {id:2,company:'Beta',last_contacted_at:null,contact_method:'Instagram DM',status:'New'}, {id:3,company:'Gamma',last_contacted_at:'2026-11-26T01:00:00Z',contact_method:'Facebook DM',status:'Follow-up',follow_up:'2026-11-28'}];
test('date-only evidence retains its calendar day and invalid dates do not crash',()=>{
 assert.equal(list.day('2026-11-24'),'2026-11-24');assert.equal(list.day(rows[2].last_contacted_at),'2026-11-25');assert.equal(list.label('bad'),'Date not recorded');assert.equal(list.label('2026-11-24'),'Nov 24, 2026');
});
test('sorts contacts newest or oldest with missing dates always last; does not mutate source',()=>{
 assert.deepEqual(list.select(rows).map(l=>l.id),[3,1,2]);assert.deepEqual(list.select(rows,{sort:'oldest'}).map(l=>l.id),[1,3,2]);assert.deepEqual(rows.map(l=>l.id),[1,2,3]);
});
test('combines platform, status and inclusive date range; unknown date is excluded',()=>{
 assert.deepEqual(list.select(rows,{platform:'Facebook DM',status:'Contacted',from:'2026-11-24',to:'2026-11-24'}).map(l=>l.id),[1]);assert.deepEqual(list.select(rows,{to:'2026-11-24'}).map(l=>l.id),[1]);assert.deepEqual(list.select(rows,{sort:'followup'}).map(l=>l.id),[3,1,2]);
});

test('latest conversation activity takes precedence over original contact date',()=>{
 const a={id:1,company:'A',last_contacted_at:'2026-11-20',last_activity_at:'2026-11-26T20:00:00Z'};
 const b={id:2,company:'B',last_contacted_at:'2026-11-25',last_activity_at:'2026-11-26T19:59:59Z'};
 assert.deepEqual(list.select([b,a]).map(l=>l.id),[1,2]);
});

test('new replies sort first and filing views keep engaged conversations visible',()=>{
 const waiting={id:1,company:'Waiting',conversation_state:'Waiting on them',last_activity_at:'2026-11-28'};
 const old={...waiting,id:2,company:'Old',outreach_archived:true};
 const reply={...waiting,id:3,company:'Reply',new_reply:true,has_human_reply:true,conversation_state:'Needs reply',last_activity_at:'2026-11-20'};
 const engaged={...waiting,id:4,has_human_reply:true};
 assert.deepEqual(list.select([waiting,reply]).map(l=>l.id),[3,1]);
 assert(list.bucket(reply,'replies'));assert(list.bucket(engaged,'replies'));assert(!list.bucket(waiting,'replies'));
 assert(list.bucket(waiting,'Waiting on them'));assert(!list.bucket(old,'Waiting on them'));assert(list.bucket(old,'old'));assert(list.bucket(old,'all'));
 assert(list.bucket({...engaged,dm_call_handoff:{}},'dm'));assert(!list.bucket({...reply,conversation_state:'Closed'},'replies'));
});

test('DM bucket keeps legacy and explicit DM handoffs separate from Warm Leads',()=>{
 const legacy={dm_call_handoff:{summary:'Agreed call'}};
 const dm={dm_call_handoff:{list_id:'dm-leads'}};
 const warm={dm_call_handoff:{list_id:'warm-leads',manually_selected:true}};
 assert(list.bucket(legacy,'dm'));assert(list.bucket(dm,'dm'));assert(!list.bucket(warm,'dm'));
 assert(!list.bucket({},'dm'));assert(list.bucket(warm,'all'));
 assert.equal(list.handoffListId(legacy),'dm-leads');assert.equal(list.handoffListId(warm),'warm-leads');
 assert.equal(list.callListName(list.handoffListId(warm)),'Warm Leads');assert.equal(list.callListName(list.handoffListId(legacy)),'DM leads');
});

// Count distinct contacted companies across all views, retaining archived/booked leads.
test('contacted total ignores filters, drafts and tests and deduplicates companies',()=>{
assert.equal(list.contactedCount([
 {id:1,last_dm_contacted_at:'2026-11-28',outreach_archived:true},
 {id:1,last_contacted_at:'2026-11-28'},
 {id:2,linked_to_system:true,conversation_state:'Meeting booked'},
 {id:3,last_message:{direction:'outbound',state:'sent'}},
 {id:4,last_message:{direction:'outbound',state:'blocked'}},
 {id:5,is_test:true,last_contacted_at:'2026-11-28'},
 {id:6,status:'New'}
]),3);
});
