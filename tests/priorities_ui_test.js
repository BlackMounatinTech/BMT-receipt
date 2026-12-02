'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const priorities = require('../crm_static/priorities.js');
const clone = value => JSON.parse(JSON.stringify(value));
const deferred = () => { let resolve, reject; const promise = new Promise((yes,no) => { resolve = yes; reject = no; }); return {promise,resolve,reject}; };
const response = (value, status = 200) => ({ok:status < 400,status,text:async () => JSON.stringify(value)});
let passed = 0;
async function test(name, run) { await run(); passed++; console.log('PASS:', name); }
class Element {
 constructor(tag = 'div') { this.tagName = tag.toUpperCase(); this.children = []; this.dataset = {}; this.attributes = {}; this.value = ''; this.checked = false; this.disabled = false; this.hidden = false; this._text = ''; this.replaceCount = 0; }
 set textContent(value) { this._text = String(value); this.children = []; }
 get textContent() { return this._text + this.children.map(child => child.textContent).join(''); }
 set innerHTML(_) { throw Error('Priorities must render plain text.'); }
 append(...children) { for (const child of children) { child.parentNode = this; this.children.push(child); } }
 replaceChildren(...children) { this.children = []; this._text = ''; this.replaceCount++; this.append(...children); }
 setAttribute(key, value) { this.attributes[key] = String(value); }
 getAttribute(key) { return this.attributes[key] ?? null; }
 reportValidity() { return true; }
 focus() { this.focused = true; }
}
function all(root) { return root.children.flatMap(child => [child, ...all(child)]); }
function dom() {
 const host = new Element('section'), events = {}; host.id = 'vision-priorities';
 const document = {readyState:'complete', createElement:tag => new Element(tag), addEventListener:(type,handler) => { events[type] = handler; },
  querySelector:selector => selector === '#vision-priorities' ? host : selector === 'meta[name=csrf]' ? {content:'test-csrf'} : all(host).find(node => '#' + node.id === selector) || null};
 return {host,document,events};
}
const fixture = () => ({revision:4,settings:{enabled:true,follow_vision:true,target_clients:25,target_date:'2027-01-31',push_time:'04:45',daily_min_calls:150,daily_max_calls:300,daily_focus:'Saved daily focus',weekly_focus:'Saved weekly focus',monthly_focus:'Saved monthly focus'},
 metrics:{paying_clients:2,remaining_clients:23},periods:Object.fromEntries(['today','tomorrow','week','month'].map((key,index) => [key,{label:key,target_calls:100 * (index + 1),actual_calls:12,target_bookings:5,actual_bookings:1,min_calls:150 * (index + 1),max_calls:300 * (index + 1),min_bookings:8,max_bookings:12,upcoming_sales_calls:0,tasks:[{key:'call_goal',text:'Call target',selected_option:'minimum',options:[
  {key:'minimum',text:'[Min] 150 calls — aim for 5–7 bookings',calls:150,bookings_low:5,bookings_high:7},
  {key:'standard',text:'[Standard] 225 calls — aim for 8–10 bookings',calls:225,bookings_low:8,bookings_high:10},
  {key:'maximum',text:'[Max] 300 calls — aim for 10–12 bookings',calls:300,bookings_low:10,bookings_high:12}
 ]}]}])),
 notes_sync:{state:'ready',last_success_at:null,error:null,next_run_at:'2026-12-03T11:45:00Z'}});
function harness(handler) {
 const nodes = dom(), calls = [], server = {data:fixture()};
 const request = async (path, options = {}) => {
  calls.push({path,options}); if (handler) return handler(path,options,server);
  if (path === '/api/priorities') return clone(server.data);
  if (path === '/api/priorities/settings') {
   const payload = JSON.parse(options.body); assert.equal(payload.revision,server.data.revision);
   server.data = {...server.data,revision:server.data.revision + 1,settings:clone(payload.settings)}; return clone(server.data);
  }
  if (path === '/api/priorities/sync') { server.data.notes_sync = {state:'synced',last_success_at:'2026-12-02T14:00:00Z',error:null,result:{added:2,updated:0,skipped:6}}; return clone(server.data); }
  throw Error('Unexpected endpoint: ' + path);
 };
 const ui = priorities.create({document:nodes.document,request});
 return {...nodes,ui,calls,server,get:id => nodes.document.querySelector('#' + id)};
}
function type(input,value) { input.value = value; input.oninput(); }
const countPosts = (h,path) => h.calls.filter(call => call.path === path && call.options.method === 'POST').length;
const optionRows = h => all(h.get('priorities-goals')).filter(node => node.dataset.priorityOption);
const optionRow = (h,key) => optionRows(h).find(node => node.dataset.priorityOption === key);
function inside(node,parent) { for (let current=node; current; current=current.parentNode) if(current===parent)return true; return false; }
function visibleText(node) { if(node.hidden)return ''; const children=node.tagName==='DETAILS'&&!node.open?node.children.filter(child=>child.tagName==='SUMMARY'):node.children; return node._text+children.map(visibleText).join(''); }

(async () => {
 await test('default panel shows one calling goal with exactly three server-provided options and no extra planning text', async () => {
  const h = harness(); assert.equal(h.get('priorities-sync').disabled,true); assert.equal(h.get('priorities-enabled').disabled,true);
  assert.equal(await h.ui.load(),true);
  assert.match(h.get('priorities-goal').textContent,/2 of 25 paying clients.*Jan 31, 2027/);
  assert.match(h.host.textContent,/Calls: 12 · Min 150 · Max 300/); assert.match(h.host.textContent,/Bookings: 1 recorded · Min 8 · Max 12 expected/);
  assert.match(h.get('priorities-schedule').textContent,/4:45 a.m. Vancouver/);
  assert.equal(h.get('priorities-goals').dataset.priorityGoal,'call_goal');
  assert.deepEqual(optionRows(h).map(node=>node.dataset.priorityOption),['minimum','standard','maximum']);
  assert.equal(optionRow(h,'minimum').textContent,'[Min] 150 calls — aim for 5–7 bookings');
  assert.equal(optionRow(h,'standard').textContent,'[Standard] 225 calls — aim for 8–10 bookings');
  assert.equal(optionRow(h,'maximum').textContent,'[Max] 300 calls — aim for 10–12 bookings');
  assert.equal(h.get('priorities-instruction').textContent,'Choose one calling level for the day. You only need to complete one calling option.');
  assert.equal(h.get('priorities-next-priority').hidden,true);assert.equal(h.get('priorities-next-priority-text').textContent,'');
  assert.doesNotMatch(h.get('priorities-tasks').textContent,/client|2027|hours|forecast|team|other priority/i);
  assert.equal(h.get('priorities-planning').open,false); assert(inside(h.get('priorities-goal'),h.get('priorities-planning')));
  assert.doesNotMatch(visibleText(h.host),/paying clients|pipeline expectations|US\$125,000|shared team/i);
  assert.match(h.host.textContent,/Today\/Tomorrow update daily; week goals weekly; month goals monthly\./);
  assert(!all(h.get('priorities-tasks')).some(node=>['INPUT','SELECT','BUTTON'].includes(node.tagName)));
  assert.equal(h.calls.length,1); assert.equal(h.calls[0].path,'/api/priorities');
  assert(!all(h.host).some(node => node.type === 'checkbox' && !['enabled','follow_vision'].includes(node.name)));
 });
 await test('period tabs switch local content and Notes destinations with accessible keyboard navigation', async () => {
  const h = harness(); await h.ui.load(); h.get('priorities-tab-week').onclick();
  assert.equal(optionRows(h).length,3);
  assert.equal(h.get('priorities-instruction').textContent,'Choose one calling level for this period. You only need to complete one calling option.');
  const link = all(h.host).find(node => node.className === 'priorities-notes-link'); assert.equal(link.href,'https://bmdw-estimator.onrender.com/notes/lists/week');
  assert.equal(h.get('priorities-tab-week').getAttribute('aria-selected'),'true');
  let prevented = false; h.get('priorities-tab-week').onkeydown({key:'ArrowRight',preventDefault(){ prevented = true; }});
  assert(prevented); assert.equal(h.get('priorities-tab-month').focused,true); assert.equal(link.href,'https://bmdw-estimator.onrender.com/notes/lists/month');
  h.get('priorities-tab-tomorrow').onclick(); assert.equal(link.href,'https://bmdw-estimator.onrender.com/notes/tomorrow');
  assert.equal(h.calls.length,1);
 });
 await test('a supplied high-impact action is a separate plain Next priority, not a fourth calling option',async()=>{
  const h=harness();h.server.data.periods.today.tasks.push({key:'priority_action',text:'Practise the pricing conversation for 20 minutes.'});await h.ui.load();
  assert.equal(optionRows(h).length,3);assert.equal(h.get('priorities-next-priority').hidden,false);
  assert.equal(h.get('priorities-next-priority').children[0].textContent,'Next priority');
  assert.equal(h.get('priorities-next-priority-text').textContent,'Practise the pricing conversation for 20 minutes.');
  assert.equal(h.get('priorities-next-priority').parentNode,h.get('priorities-tasks'));
  assert(!inside(h.get('priorities-next-priority'),h.get('priorities-goals')));
  assert(!all(h.get('priorities-next-priority')).some(node=>['INPUT','SELECT','BUTTON'].includes(node.tagName)));
  assert.match(h.get('priorities-instruction').textContent,/Choose one calling level.*Then complete the next priority/);
  assert.equal(h.calls.length,1);
 });
 await test('an action alone does not manufacture calling options and remains useful independently',async()=>{
  const h=harness();h.server.data.periods.today.tasks=[{key:'priority_action',text:'Prepare the actual booked sales meeting.'}];await h.ui.load();
  assert.equal(optionRows(h).length,0);assert.match(h.get('priorities-goals').textContent,/No call options available yet/);
  assert.equal(h.get('priorities-next-priority-text').textContent,'Prepare the actual booked sales meeting.');assert.equal(h.get('priorities-next-priority').hidden,false);
  assert.doesNotMatch(h.get('priorities-goals').textContent,/150|225|300/);
 });
 await test('missing or blank actions leave no visible empty section and switching periods clears the earlier action',async()=>{
  const h=harness();h.server.data.periods.today.tasks.push({key:'priority_action',text:'One saved action'});h.server.data.periods.week.tasks.push({key:'priority_action',text:'  '});await h.ui.load();
  assert.equal(h.get('priorities-next-priority').hidden,false);h.get('priorities-tab-week').onclick();
  assert.equal(h.get('priorities-next-priority').hidden,true);assert.equal(h.get('priorities-next-priority-text').textContent,'');
  assert.doesNotMatch(visibleText(h.host),/Next priority|One saved action/);
 });
 await test('priority action text is literal and cannot introduce HTML or task controls',async()=>{
  const h=harness(),text='<img src=x onerror="steal()"> Keep the exact task text.';h.server.data.periods.today.tasks.push({key:'priority_action',text});await h.ui.load();
  assert.equal(h.get('priorities-next-priority-text').textContent,text);
  assert(!all(h.get('priorities-next-priority')).some(node=>['IMG','SCRIPT','INPUT','SELECT'].includes(node.tagName)));
 });
 await test('option order follows stable keys and all text remains verbatim without a CRM selection write', async () => {
  const h = harness(), goal=h.server.data.periods.today.tasks[0]; goal.options.reverse();goal.selected_option='standard';
  goal.options.find(row=>row.key==='standard').text='[Standard] Exact saved wording, unchanged.';
  h.server.data.periods.today.tasks.push({key:'support',text:'Do not display the removed other priority'});
  await h.ui.load(); assert.deepEqual(optionRows(h).map(row=>row.dataset.priorityOption),['minimum','standard','maximum']);
  assert.equal(optionRow(h,'standard').textContent,'[Standard] Exact saved wording, unchanged.');
  assert.doesNotMatch(h.get('priorities-tasks').textContent,/removed other priority/);
  assert.equal(h.calls.length,1);assert(!all(h.get('priorities-tasks')).some(node=>node.checked||node.tagName==='SELECT'));
  assert.equal(all(h.host).find(node=>node.className==='priorities-notes-link').textContent,'Choose one in Mickey’s Notes');
 });
 await test('missing goals or options never manufacture the three example call levels', async () => {
  for(const tasks of [[],[{key:'main',text:'Legacy calling task'}],[{key:'call_goal',text:'Call goal'}]]){
   const h=harness();h.server.data.periods.today.tasks=tasks;await h.ui.load();
   assert.equal(optionRows(h).length,0);assert.match(h.get('priorities-tasks').textContent,/No call options available yet/);
   assert.doesNotMatch(h.get('priorities-tasks').textContent,/150|225|300|Legacy calling/);
  }
  const h=harness();h.server.data.periods.today.tasks[0].options.splice(1);await h.ui.load();assert.equal(optionRows(h).length,1);
 });
 await test('legacy metric aliases stay in collapsed planning and absent configured max defaults to 300', async () => {
  const h = harness(), today = h.server.data.periods.today;
  for (const key of ['min_calls','max_calls','min_bookings','max_bookings']) delete today[key];
  delete h.server.data.settings.daily_min_calls; delete h.server.data.settings.daily_max_calls;
  await h.ui.load(); assert.match(h.host.textContent,/Calls: 12 · Min 100 · Max —/); assert.match(h.host.textContent,/Bookings: 1 recorded · Min 5 · Max — expected/);
  assert.equal(String(h.get('priorities-daily-min-calls').value),'150'); assert.equal(String(h.get('priorities-daily-max-calls').value),'300');
  assert(inside(all(h.host).find(node=>node.dataset.priorityMetric==='today'),h.get('priorities-planning')));
 });
 await test('a configured max is preserved without changing the server-provided one-goal options',async()=>{
  const h=harness();h.server.data.settings.daily_max_calls=500;await h.ui.load();
  assert.equal(h.get('priorities-daily-max-calls').value,'500');assert.match(optionRow(h,'maximum').textContent,/300 calls/);
  assert.doesNotMatch(h.get('priorities-tasks').textContent,/500 calls/);
  type(h.get('priorities-day-hours'),'12');await h.ui.save();assert.equal(JSON.parse(h.calls.at(-1).options.body).settings.daily_max_calls,500);
 });
 await test('expected min/max bookings retain fractions and are distinct from recorded bookings', async () => {
  const h = harness(); Object.assign(h.server.data.periods.today,{min_bookings:7.5,max_bookings:25}); await h.ui.load();
  const today = all(h.host).find(node => node.dataset.priorityMetric === 'today');
  assert.match(today.textContent,/Bookings: 1 recorded · Min 7.5 · Max 25 expected/);
 });
 await test('selected-period plan timestamps are compact, conditional and never borrowed from a fresh GET', async () => {
  const h = harness(); h.server.data.generated_at = '2026-12-03T14:00:00Z';
  Object.assign(h.server.data.periods.today,{generated_at:'2026-12-02T11:45:00Z',next_refresh_at:'2026-12-03T11:45:00Z'});
  Object.assign(h.server.data.periods.week,{generated_at:'2026-11-30T11:45:00Z',next_refresh_at:'2026-12-07T11:45:00Z'});
  await h.ui.load(); assert.equal(h.get('priorities-plan-state').hidden,false);
  assert.match(h.get('priorities-plan-state').textContent,/Plan generated: Dec 2.*4:45 AM Vancouver.*Next refresh: Dec 3/);
  h.get('priorities-tab-week').onclick(); assert.match(h.get('priorities-plan-state').textContent,/Plan generated: Nov 30.*Next refresh: Dec 7/);
  h.get('priorities-tab-month').onclick(); assert.equal(h.get('priorities-plan-state').hidden,true); assert.equal(h.get('priorities-plan-state').textContent,'');
 });
 await test('team explanations remain inside collapsed Planning details', async () => {
  const h = harness(); Object.assign(h.server.data.periods.today,{operating_scope:'team',min_calls:5000,max_calls:7000});
  h.server.data.periods.week.operating_scope = 'individual';
  await h.ui.load(); assert.equal(h.get('priorities-scope').hidden,false); assert.match(h.get('priorities-scope').textContent,/team, not one person/);
  assert(inside(h.get('priorities-scope'),h.get('priorities-planning')));assert.doesNotMatch(visibleText(h.host),/shared team|5,000|7,000/);
  const today = all(h.host).find(node => node.dataset.priorityMetric === 'today'); assert.match(today.textContent,/shared team target/);
  h.get('priorities-tab-week').onclick(); assert.equal(h.get('priorities-scope').hidden,true);
  const week = all(h.host).find(node => node.dataset.priorityMetric === 'week'); assert.doesNotMatch(week.children[0].textContent,/shared team/);
 });
 await test('weekly roadmap requirement is explained beside the server-calculated quota in Planning details', async () => {
  const h = harness(); Object.assign(h.server.data.periods.week,{required_calls:4200,min_calls:4200,max_calls:5250});
  await h.ui.load(); h.get('priorities-tab-week').onclick();
  const week = all(h.host).find(node => node.dataset.priorityMetric === 'week');
  assert.match(week.textContent,/Min 4,200 · Max 5,250/);
  assert.match(h.get('priorities-workload').textContent,/require at least 4,200 calls this period; the minimum option includes that requirement/);
  assert(inside(h.get('priorities-workload'),h.get('priorities-planning')));
  assert.doesNotMatch(visibleText(h.host),/require at least 4,200/);
 });
 await test('only actual upcoming sales meetings are shown, with no invented daily meeting-hours allocation', async()=>{
  const h=harness();h.server.data.periods.today.workload={available_hours:10,meetings_hours:2,calling_hours:6};await h.ui.load();
  assert.equal(h.get('priorities-meetings').hidden,true);assert.equal(h.get('priorities-meetings').textContent,'');
  assert.doesNotMatch(h.get('priorities-workload').textContent,/2h scheduled meetings/);
  h.server.data.periods.today.upcoming_sales_calls=1;await h.ui.load();assert.equal(h.get('priorities-meetings').hidden,false);
  assert.equal(h.get('priorities-meetings').textContent,'1 upcoming sales meeting in this period.');
 });
 await test('full monthly roadmap and downstream pipeline expectations render without collapsing into a daily close promise', async () => {
  const h=harness();h.server.data.roadmap={months:[{label:'May 2027',target_clients:500,gross_new_clients:182,dials:16200,bookings:810,held:607,hires:['Hire delivery leadership before capacity is exceeded.'],staffing:{sales_callers:5,client_success:.25},financial:{execution_dials:16412,payroll:482310,cash_collected:1457378,operating_cash_out:912913,net_after_owner:539466,new_paid_hires:'Media buyer +5.75'}}]};
  Object.assign(h.server.data.periods.tomorrow,{target_calls:250,expected_bookings:12.5,expected_held:9.375,expected_wins:2.8125,workload:{available_hours:14,calling_hours:8,meetings_hours:2,follow_up_hours:.75,onboarding_hours:1,prep_hours:.5,review_hours:.5,break_hours:1.25}});
  await h.ui.load();h.get('priorities-tab-tomorrow').onclick();
  assert.match(h.get('priorities-annual').textContent,/May 2027/);assert.match(h.get('priorities-annual').textContent,/16,412/);assert.match(h.get('priorities-annual').textContent,/sales callers: 5 FTE/);
  assert.match(h.get('priorities-annual').textContent,/client success: 0.25 FTE/);assert.match(h.get('priorities-annual').textContent,/\$482,310/);
  assert.match(h.get('priorities-workload').textContent,/14 hours available/);assert.match(h.get('priorities-workload').textContent,/12.5 bookings/);assert.match(h.get('priorities-workload').textContent,/eventual paid deals/);assert.match(h.get('priorities-workload').textContent,/occur later/);
 });
 await test('settings save sends the exact revision, validated fields and real boolean without auto-syncing', async () => {
  const h = harness(); await h.ui.load(); type(h.get('priorities-target-clients'),'30'); type(h.get('priorities-availability-date'),'2026-12-04');
  h.get('priorities-enabled').checked = false; h.get('priorities-enabled').onchange();
  assert.equal(h.get('priorities-sync').disabled,true); assert.equal(await h.ui.save(),true);
  const payload = JSON.parse(h.calls[1].options.body); assert.equal(payload.revision,4); assert.equal(payload.settings.enabled,false); assert.equal(payload.settings.target_clients,30); assert.equal(payload.settings.availability_date,'2026-12-04');
  assert.equal(payload.settings.daily_min_calls,150); assert.equal(payload.settings.daily_max_calls,300);
  for(const key of ['daily_focus','weekly_focus','monthly_focus'])assert.equal(payload.settings[key],fixture().settings[key]);
  for(const id of ['priorities-daily-focus','priorities-weekly-focus','priorities-monthly-focus'])assert.equal(h.get(id),null);
  assert.match(h.get('priorities-schedule').textContent,/paused/); assert.match(h.get('priorities-goal').textContent,/2 of 30/);
  assert.equal(countPosts(h,'/api/priorities/sync'),0); assert.equal(h.get('priorities-save').disabled,true);
 });
 await test('daily min/max settings persist as integers and preserve existing availability settings', async () => {
  const h = harness(); await h.ui.load(); type(h.get('priorities-daily-min-calls'),'200'); type(h.get('priorities-daily-max-calls'),'650');
  type(h.get('priorities-day-hours'),'12'); type(h.get('priorities-availability-hours'),'14'); await h.ui.save();
  const settings = JSON.parse(h.calls.at(-1).options.body).settings;
  assert.equal(settings.daily_min_calls,200); assert.equal(settings.daily_max_calls,650); assert.equal(settings.day_hours,12); assert.equal(settings.availability_hours,14);
  assert.equal(h.get('priorities-daily-min-calls').value,'200'); assert.equal(h.get('priorities-daily-max-calls').value,'650');
 });
 await test('invalid daily min/max numbers never post, including a max below min', async () => {
  for (const [min,max] of [['0','500'],['150','149'],['1.5','500'],['150','100001'],['','500']]) {
   const h = harness(); await h.ui.load(); type(h.get('priorities-daily-min-calls'),min); type(h.get('priorities-daily-max-calls'),max);
   assert.equal(await h.ui.save(),false); assert.equal(countPosts(h,'/api/priorities/settings'),0); assert.match(h.get('priorities-error').textContent,/whole daily call levels/);
  }
  const h = harness(); await h.ui.load(); type(h.get('priorities-daily-min-calls'),'300'); assert.equal(await h.ui.save(),true);
 });
 await test('effective Vision milestones drive the displayed goal while manual values remain preserved', async () => {
  const h = harness(); h.server.data.effective_goal = {target_clients:40,target_date:'2027-02-28',label:'February 2027'};
  await h.ui.load(); assert.match(h.get('priorities-goal').textContent,/2 of 40.*Feb 28, 2027.*February 2027/);
  assert.equal(h.get('priorities-follow-vision').checked,true);
  assert.equal(h.get('priorities-target-clients').value,'25'); assert.equal(h.get('priorities-target-clients').disabled,true);
  assert.equal(h.get('priorities-target-date').value,'2027-01-31'); assert.equal(h.get('priorities-target-date').disabled,true);
  h.get('priorities-follow-vision').checked = false; h.get('priorities-follow-vision').onchange();
  assert.equal(h.get('priorities-target-clients').disabled,false); assert.equal(h.get('priorities-target-date').disabled,false);
  assert.equal(h.get('priorities-target-clients').value,'25');
  type(h.get('priorities-target-clients'),'35'); await h.ui.save();
  assert.equal(JSON.parse(h.calls.at(-1).options.body).settings.follow_vision,false);
 });
 await test('editing either manual goal field explicitly leaves Vision mode and sends a real boolean', async () => {
  for (const [id,value] of [['priorities-target-clients','31'],['priorities-target-date','2027-03-31']]) {
   const h = harness(); await h.ui.load(); type(h.get(id),value);
   assert.equal(h.get('priorities-follow-vision').checked,false); assert.equal(h.get('priorities-target-clients').disabled,false);
   await h.ui.save(); assert.equal(JSON.parse(h.calls.at(-1).options.body).settings.follow_vision,false);
  }
 });
 await test('refresh failure preserves both the saved display and the current settings draft', async () => {
  let fail = false; const h = harness((path,options,server) => { if (fail) throw Error('Temporary offline error'); return clone(server.data); });
  await h.ui.load(); const field = h.get('priorities-daily-min-calls'); type(field,'175'); fail = true;
  assert.equal(await h.ui.load(),false); assert.equal(h.get('priorities-daily-min-calls'),field); assert.equal(field.value,'175');
  assert.match(h.get('priorities-goal').textContent,/2 of 25/); assert.match(h.get('priorities-error').textContent,/offline/);
  assert.equal(countPosts(h,'/api/priorities/settings'),0);
 });
 await test('newer server settings never overwrite a dirty draft or silently adopt its revision', async () => {
  const h = harness(); await h.ui.load(); type(h.get('priorities-daily-min-calls'),'225'); type(h.get('priorities-daily-max-calls'),'700');
  h.server.data.revision = 8; h.server.data.settings.daily_focus = 'Other tab saved this'; await h.ui.load();
  assert.equal(h.get('priorities-save').disabled,true);
  assert.equal(h.get('priorities-daily-min-calls').value,'225'); assert.equal(h.get('priorities-daily-max-calls').value,'700');
  assert.match(h.get('priorities-state').textContent,/changed elsewhere/); assert.equal(await h.ui.save(),false);
  assert.equal(countPosts(h,'/api/priorities/settings'),0);
  await h.ui.load({replaceSettings:true});
  type(h.get('priorities-availability-hours'),'15'); await h.ui.save();
  assert.equal(JSON.parse(h.calls.at(-1).options.body).revision,8);
  assert.equal(JSON.parse(h.calls.at(-1).options.body).settings.daily_focus,'Other tab saved this');
 });
 await test('in-flight edits stay in their original input and can save against the confirmed new revision', async () => {
  const pending = deferred(); let first = true;
  const h = harness((path,options,server) => {
   if (path === '/api/priorities') return clone(server.data);
   const payload = JSON.parse(options.body); assert.equal(payload.revision,server.data.revision);
   server.data = {...server.data,revision:server.data.revision + 1,settings:clone(payload.settings)};
   if (first) { first = false; return pending.promise; } return clone(server.data);
  });
  await h.ui.load(); const field = h.get('priorities-daily-min-calls'); type(field,'175'); const saving = h.ui.save();
  assert.equal(await h.ui.save(),false); type(field,'200'); pending.resolve(clone(h.server.data)); await saving;
  assert.equal(h.get('priorities-daily-min-calls'),field); assert.equal(field.value,'200'); assert.match(h.get('priorities-state').textContent,/New edits are still unsaved/);
  assert.equal(countPosts(h,'/api/priorities/settings'),1); await h.ui.save();
  assert.equal(JSON.parse(h.calls.at(-1).options.body).revision,5); assert.equal(h.server.data.settings.daily_min_calls,200);
 });
 await test('stale revision failure keeps the draft and blocks repeat saves until reviewed', async () => {
  const h = harness((path,options,server) => { if (path === '/api/priorities') return clone(server.data); const error = Error('Changed in another tab'); error.status = 409; throw error; });
  await h.ui.load(); type(h.get('priorities-daily-max-calls'),'350'); assert.equal(await h.ui.save(),false);
  assert.equal(h.get('priorities-daily-max-calls').value,'350'); assert.equal(h.get('priorities-save').disabled,true);
  assert.equal(await h.ui.save(),false); assert.equal(countPosts(h,'/api/priorities/settings'),1);
 });
 await test('an uncertain save is not retried automatically even if it committed before the response failed', async () => {
  const h = harness((path,options,server) => {
   if (path === '/api/priorities') return clone(server.data);
   const payload = JSON.parse(options.body); server.data = {...server.data,revision:5,settings:payload.settings};
   const failure = Error('HTTP 502. Refresh to check before trying again.'); failure.status = 502; failure.uncertain = true; throw failure;
  });
  await h.ui.load(); type(h.get('priorities-daily-min-calls'),'175'); await h.ui.save(); await h.ui.save();
  assert.equal(countPosts(h,'/api/priorities/settings'),1); assert.equal(h.get('priorities-daily-min-calls').value,'175');
  await h.ui.load({replaceSettings:true}); assert.equal(h.get('priorities-save').disabled,true); assert.equal(h.get('priorities-daily-min-calls').value,'175');
 });
 await test('late GET responses cannot replace a more recent refresh', async () => {
  const first = deferred(); let calls = 0;
  const h = harness(() => { if (++calls === 1) return first.promise; const latest = fixture(); latest.revision = 9; latest.settings.target_clients = 50; return latest; });
  const slow = h.ui.load(); await h.ui.load(); first.resolve(fixture()); await slow;
  assert.equal(h.get('priorities-target-clients').value,'50'); assert.match(h.get('priorities-goal').textContent,/2 of 50/);
 });
 await test('sync uses saved settings only, suppresses duplicate clicks and renders the actual returned sync result', async () => {
  const pending = deferred(); const h = harness((path,options,server) => path === '/api/priorities' ? clone(server.data) : pending.promise);
  await h.ui.load(); type(h.get('priorities-daily-min-calls'),'175'); assert.equal(await h.ui.sync(),false); assert.equal(countPosts(h,'/api/priorities/sync'),0);
  await h.ui.load({replaceSettings:true}); const syncing = h.ui.sync(); assert.equal(await h.ui.sync(),false);
  const result = fixture(); result.notes_sync = {state:'synced',last_success_at:'2026-12-02T14:00:00Z',result:{added:2,updated:1,skipped:5},error:null}; pending.resolve(result); assert.equal(await syncing,true);
  assert.equal(countPosts(h,'/api/priorities/sync'),1); assert.equal(h.calls.at(-1).options.body,'{}'); assert.match(h.get('priorities-notes-state').textContent,/Added: 2.*Updated: 1.*Skipped: 5/);
  assert.match(h.get('priorities-state').textContent,/Synced to Mickey’s Notes/);
 });
 await test('syncing, waiting and paused results are never presented as a new confirmed successful sync', async () => {
  for (const state of ['syncing','waiting','paused','synced']) {
   const h = harness((path,options,server) => { const result = clone(server.data); result.notes_sync = {state,last_success_at:'2026-12-01T14:00:00Z',error:null}; return result; });
   await h.ui.load(); await h.ui.sync();
   assert.doesNotMatch(h.get('priorities-state').textContent,/Synced to Mickey’s Notes/);
   if (state === 'syncing') assert.equal(h.get('priorities-state').textContent,'Sync in progress.');
  }
 });
 await test('Notes sync errors remain visible and are not described as a successful push', async () => {
  const h = harness((path,options,server) => { const result = clone(server.data); if (path.endsWith('/sync')) result.notes_sync = {state:'failed',error:'Notes was unavailable'}; return result; });
  await h.ui.load(); assert.equal(await h.ui.sync(),false); assert.match(h.get('priorities-notes-state').textContent,/Notes was unavailable/);
  assert.doesNotMatch(h.get('priorities-state').textContent,/Saved priorities synced/);
  assert.equal(h.get('priorities-target-clients').value,'25');
 });
 await test('zero values are real progress while unknown values remain unknown and external text stays literal', async () => {
  const payload = '<img src=x onerror="steal()">'; const h = harness();
  h.server.data.metrics.paying_clients = 0; h.server.data.periods.today.actual_calls = 0; delete h.server.data.periods.week.actual_calls;
  h.server.data.periods.today.tasks[0].options[0].text = payload; h.server.data.notes_sync.error = payload; h.server.data.settings.daily_focus = payload;
  await h.ui.load(); assert.match(h.get('priorities-goal').textContent,/0 of 25/); assert.match(h.host.textContent,/Calls: 0 · Min 150 · Max 300/); assert.match(h.host.textContent,/Calls: — · Min 450 · Max 900/);
  assert(h.get('priorities-tasks').textContent.includes(payload)); assert.equal(h.get('priorities-daily-focus'),null);
  type(h.get('priorities-day-hours'),'12');await h.ui.save();assert.equal(JSON.parse(h.calls.at(-1).options.body).settings.daily_focus,payload);
  assert(!all(h.host).some(node => ['IMG','SCRIPT'].includes(node.tagName)));
 });
 await test('invalid settings do not send a POST and keep input available for correction', async () => {
  const h = harness(); await h.ui.load(); type(h.get('priorities-push-time'),'24:00');
  assert.equal(await h.ui.save(),false); assert.equal(countPosts(h,'/api/priorities/settings'),0); assert.match(h.get('priorities-error').textContent,/daily sync time/);
  assert.equal(h.get('priorities-push-time').value,'24:00');
 });
 await test('fallback request sends CSRF and surfaces stale/non-JSON/network errors without retries', async () => {
  const document = {querySelector:() => ({content:'real-test-token'})}; let called = 0;
  const value = await priorities.requestJSON('/api/priorities/sync',{method:'POST',body:'{}'},{document,fetch:async (path,options) => { called++; assert.equal(path,'/api/priorities/sync'); assert.equal(options.headers['X-CSRF-Token'],'real-test-token'); assert.equal(options.headers['Content-Type'],'application/json'); return response({ok:true}); }});
  assert.deepEqual(value,{ok:true}); assert.equal(called,1);
  await assert.rejects(priorities.requestJSON('/settings',{method:'POST'},{document,fetch:async () => response({error:'Newer settings exist'},409)}),error => error.status === 409 && !error.uncertain && /Newer settings/.test(error.message));
  for (const method of ['GET','POST']) {
   let attempts = 0;
   await assert.rejects(priorities.requestJSON('/test',{method},{document,fetch:async () => { attempts++; return {ok:false,status:502,text:async () => '<!doctype html>Restarting'}; }}),error => error.status === 502 && error.uncertain === (method === 'POST') && /temporarily unavailable/.test(error.message));
   assert.equal(attempts,1);
  }
  await assert.rejects(priorities.requestJSON('/test',{method:'POST'},{document,fetch:async () => { throw Error('Disconnected'); }}),error => error.uncertain && /may already have completed/.test(error.message));
 });
 await test('browser binding is idempotent and initialises after DOM readiness with the normal CSRF request', async () => {
  const d = dom(); d.document.readyState = 'loading'; let calls = 0; const handlers = {};
  const window = {document:d.document,location:{hash:'#vision'},addEventListener:(name,handler) => { handlers[name] = handler; },fetch:async () => { calls++; return response(fixture()); }};
  vm.runInNewContext(fs.readFileSync('crm_static/priorities.js','utf8'),{window}); assert.equal(calls,0); d.events.DOMContentLoaded();
  await new Promise(resolve => setImmediate(resolve)); const first = window.BMTPriorities.bind(d.document); assert.equal(first,window.BMTPriorities.bind(d.document)); assert.equal(calls,1);
  handlers.hashchange(); await new Promise(resolve => setImmediate(resolve)); assert.equal(calls,2);
 });
 await test('destroyed views ignore pending reads', async () => {
  const pending = deferred(), h = harness(() => pending.promise); const loading = h.ui.load(); h.ui.destroy(); pending.resolve(fixture()); await loading;
  assert.equal(h.get('priorities-goal').textContent,'Loading your goal…');
 });
 console.log('PASS:',passed,'priorities UI checks');
})().catch(error => { console.error(error); process.exitCode = 1; });
