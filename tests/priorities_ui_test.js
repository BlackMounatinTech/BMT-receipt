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
const fixture = () => ({revision:4,settings:{enabled:true,follow_vision:true,target_clients:25,target_date:'2027-01-31',push_time:'04:45',daily_min_calls:150,daily_max_calls:500,daily_focus:'',weekly_focus:'',monthly_focus:''},
 metrics:{paying_clients:2,remaining_clients:23},periods:Object.fromEntries(['today','tomorrow','week','month'].map((key,index) => [key,{label:key,target_calls:100 * (index + 1),actual_calls:12,target_bookings:5,actual_bookings:1,min_calls:150 * (index + 1),max_calls:500 * (index + 1),min_bookings:8,max_bookings:25,tasks:[{key:'main',text:'BMT: MIN ' + key + ' calling'},{key:'main_max',text:'BMT: MAX ' + key + ' calling'},{key:'support',text:'BMT: MIN ' + key + ' other'},{key:'support_max',text:'BMT: MAX ' + key + ' other'},{key:'extra',text:'Do not display an unrelated fifth goal'}]}])),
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
const goalCards = h => all(h.get('priorities-goals')).filter(node => node.dataset.priorityGoal);
const goalCard = (h,key) => goalCards(h).find(node => node.dataset.priorityGoal === key);

(async () => {
 await test('initial load shows four goals in two paired priorities, min/max metrics and the daily schedule', async () => {
  const h = harness(); assert.equal(h.get('priorities-sync').disabled,true); assert.equal(h.get('priorities-enabled').disabled,true);
  assert.equal(await h.ui.load(),true);
  assert.match(h.get('priorities-goal').textContent,/2 of 25 paying clients.*Jan 31, 2027/);
  assert.match(h.host.textContent,/Calls: 12 · Min 150 · Max 500/); assert.match(h.host.textContent,/Bookings: 1 recorded · Min 8 · Max 25 expected/);
  assert.match(h.get('priorities-schedule').textContent,/4:45 a.m. Vancouver/);
  assert.equal(h.get('priorities-goals').children.length,2);
  assert.deepEqual(goalCards(h).map(node => node.dataset.priorityGoal),['main','main_max','support','support_max']);
  assert.match(goalCard(h,'main').textContent,/MinBMT: MIN today calling/);
  assert.match(goalCard(h,'main_max').textContent,/MaxBMT: MAX today calling/);
  assert.match(goalCard(h,'support').textContent,/MinBMT: MIN today other/);
  assert.match(goalCard(h,'support_max').textContent,/MaxBMT: MAX today other/);
  assert.match(h.get('priorities-tasks').textContent,/Choose one level for each priority\. The max includes the min\./);
  assert.match(h.host.textContent,/Today\/Tomorrow update daily; week goals weekly; month goals monthly\./);
  assert.doesNotMatch(h.get('priorities-tasks').textContent,/fifth goal/);
  assert.equal(h.calls.length,1); assert.equal(h.calls[0].path,'/api/priorities');
  assert(!all(h.host).some(node => node.type === 'checkbox' && !['enabled','follow_vision'].includes(node.name)));
 });
 await test('period tabs switch local content and Notes destinations with accessible keyboard navigation', async () => {
  const h = harness(); await h.ui.load(); h.get('priorities-tab-week').onclick();
  assert.match(h.get('priorities-tasks').textContent,/BMT: MIN week calling/);
  assert.equal(goalCards(h).length,4);
  const link = all(h.host).find(node => node.className === 'priorities-notes-link'); assert.equal(link.href,'https://bmdw-estimator.onrender.com/notes/lists/week');
  assert.equal(h.get('priorities-tab-week').getAttribute('aria-selected'),'true');
  let prevented = false; h.get('priorities-tab-week').onkeydown({key:'ArrowRight',preventDefault(){ prevented = true; }});
  assert(prevented); assert.equal(h.get('priorities-tab-month').focused,true); assert.equal(link.href,'https://bmdw-estimator.onrender.com/notes/lists/month');
  h.get('priorities-tab-tomorrow').onclick(); assert.equal(link.href,'https://bmdw-estimator.onrender.com/notes/tomorrow');
  assert.equal(h.calls.length,1);
 });
 await test('pairing uses stable task keys rather than response order or optional metadata', async () => {
  const h = harness(); h.server.data.periods.today.tasks = [
   {key:'support_max',text:'BMT: MAX delivery practice',tier:'max',priority:'other'},
   {key:'main_max',text:'BMT: MAX 500 calls'},
   {key:'support',text:'BMT: MIN 20 minutes practice'},
   {key:'main',text:'BMT: MIN 150 calls'}
  ];
  await h.ui.load();
  assert.match(goalCard(h,'main').textContent,/150 calls/); assert.match(goalCard(h,'main_max').textContent,/500 calls/);
  assert.match(goalCard(h,'support').textContent,/20 minutes/); assert.match(goalCard(h,'support_max').textContent,/delivery practice/);
  assert.doesNotMatch(h.get('priorities-tasks').textContent,/650 calls|150 \+ 500/);
 });
 await test('legacy min aliases and missing max goals remain explicit rather than fabricated', async () => {
  const h = harness(), today = h.server.data.periods.today;
  for (const key of ['min_calls','max_calls','min_bookings','max_bookings']) delete today[key];
  today.tasks = today.tasks.filter(task => ['main','support'].includes(task.key));
  delete h.server.data.settings.daily_min_calls; delete h.server.data.settings.daily_max_calls;
  await h.ui.load(); assert.match(h.host.textContent,/Calls: 12 · Min 100 · Max —/); assert.match(h.host.textContent,/Bookings: 1 recorded · Min 5 · Max — expected/);
  assert.match(goalCard(h,'main_max').textContent,/Max priority not available yet/); assert.match(goalCard(h,'support_max').textContent,/Max priority not available yet/);
  assert.equal(h.get('priorities-daily-min-calls').value,150); assert.equal(h.get('priorities-daily-max-calls').value,500);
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
 await test('team scope is labelled as shared while an explicitly individual period is not', async () => {
  const h = harness(); Object.assign(h.server.data.periods.today,{operating_scope:'team',min_calls:5000,max_calls:7000});
  h.server.data.periods.week.operating_scope = 'individual';
  await h.ui.load(); assert.equal(h.get('priorities-scope').hidden,false); assert.match(h.get('priorities-scope').textContent,/team, not one person/);
  const today = all(h.host).find(node => node.dataset.priorityMetric === 'today'); assert.match(today.textContent,/shared team target/);
  h.get('priorities-tab-week').onclick(); assert.equal(h.get('priorities-scope').hidden,true);
  const week = all(h.host).find(node => node.dataset.priorityMetric === 'week'); assert.doesNotMatch(week.children[0].textContent,/shared team/);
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
  const h = harness(); await h.ui.load(); type(h.get('priorities-target-clients'),'30'); type(h.get('priorities-daily-focus'),'Practise one sales conversation');
  h.get('priorities-enabled').checked = false; h.get('priorities-enabled').onchange();
  assert.equal(h.get('priorities-sync').disabled,true); assert.equal(await h.ui.save(),true);
  const payload = JSON.parse(h.calls[1].options.body); assert.equal(payload.revision,4); assert.equal(payload.settings.enabled,false); assert.equal(payload.settings.target_clients,30); assert.equal(payload.settings.daily_focus,'Practise one sales conversation');
  assert.equal(payload.settings.daily_min_calls,150); assert.equal(payload.settings.daily_max_calls,500);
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
  const h = harness(); await h.ui.load(); type(h.get('priorities-daily-min-calls'),'500'); assert.equal(await h.ui.save(),true);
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
  await h.ui.load(); const field = h.get('priorities-daily-focus'); type(field,'Keep this unsaved priority'); fail = true;
  assert.equal(await h.ui.load(),false); assert.equal(h.get('priorities-daily-focus'),field); assert.equal(field.value,'Keep this unsaved priority');
  assert.match(h.get('priorities-goal').textContent,/2 of 25/); assert.match(h.get('priorities-error').textContent,/offline/);
  assert.equal(countPosts(h,'/api/priorities/settings'),0);
 });
 await test('newer server settings never overwrite a dirty draft or silently adopt its revision', async () => {
  const h = harness(); await h.ui.load(); type(h.get('priorities-daily-focus'),'My local draft'); type(h.get('priorities-daily-min-calls'),'225'); type(h.get('priorities-daily-max-calls'),'700');
  h.server.data.revision = 8; h.server.data.settings.daily_focus = 'Other tab saved this'; await h.ui.load();
  assert.equal(h.get('priorities-daily-focus').value,'My local draft'); assert.equal(h.get('priorities-save').disabled,true);
  assert.equal(h.get('priorities-daily-min-calls').value,'225'); assert.equal(h.get('priorities-daily-max-calls').value,'700');
  assert.match(h.get('priorities-state').textContent,/changed elsewhere/); assert.equal(await h.ui.save(),false);
  assert.equal(countPosts(h,'/api/priorities/settings'),0);
  await h.ui.load({replaceSettings:true}); assert.equal(h.get('priorities-daily-focus').value,'Other tab saved this');
  type(h.get('priorities-monthly-focus'),'A new agreed priority'); await h.ui.save();
  assert.equal(JSON.parse(h.calls.at(-1).options.body).revision,8);
 });
 await test('in-flight edits stay in their original input and can save against the confirmed new revision', async () => {
  const pending = deferred(); let first = true;
  const h = harness((path,options,server) => {
   if (path === '/api/priorities') return clone(server.data);
   const payload = JSON.parse(options.body); assert.equal(payload.revision,server.data.revision);
   server.data = {...server.data,revision:server.data.revision + 1,settings:clone(payload.settings)};
   if (first) { first = false; return pending.promise; } return clone(server.data);
  });
  await h.ui.load(); const field = h.get('priorities-daily-focus'); type(field,'First version'); const saving = h.ui.save();
  assert.equal(await h.ui.save(),false); type(field,'Typed while saving'); pending.resolve(clone(h.server.data)); await saving;
  assert.equal(h.get('priorities-daily-focus'),field); assert.equal(field.value,'Typed while saving'); assert.match(h.get('priorities-state').textContent,/New edits are still unsaved/);
  assert.equal(countPosts(h,'/api/priorities/settings'),1); await h.ui.save();
  assert.equal(JSON.parse(h.calls.at(-1).options.body).revision,5); assert.equal(h.server.data.settings.daily_focus,'Typed while saving');
 });
 await test('stale revision failure keeps the draft and blocks repeat saves until reviewed', async () => {
  const h = harness((path,options,server) => { if (path === '/api/priorities') return clone(server.data); const error = Error('Changed in another tab'); error.status = 409; throw error; });
  await h.ui.load(); type(h.get('priorities-weekly-focus'),'Keep the draft'); assert.equal(await h.ui.save(),false);
  assert.equal(h.get('priorities-weekly-focus').value,'Keep the draft'); assert.equal(h.get('priorities-save').disabled,true);
  assert.equal(await h.ui.save(),false); assert.equal(countPosts(h,'/api/priorities/settings'),1);
 });
 await test('an uncertain save is not retried automatically even if it committed before the response failed', async () => {
  const h = harness((path,options,server) => {
   if (path === '/api/priorities') return clone(server.data);
   const payload = JSON.parse(options.body); server.data = {...server.data,revision:5,settings:payload.settings};
   const failure = Error('HTTP 502. Refresh to check before trying again.'); failure.status = 502; failure.uncertain = true; throw failure;
  });
  await h.ui.load(); type(h.get('priorities-daily-focus'),'This may already have saved'); await h.ui.save(); await h.ui.save();
  assert.equal(countPosts(h,'/api/priorities/settings'),1); assert.equal(h.get('priorities-daily-focus').value,'This may already have saved');
  await h.ui.load({replaceSettings:true}); assert.equal(h.get('priorities-save').disabled,true); assert.equal(h.get('priorities-daily-focus').value,'This may already have saved');
 });
 await test('late GET responses cannot replace a more recent refresh', async () => {
  const first = deferred(); let calls = 0;
  const h = harness(() => { if (++calls === 1) return first.promise; const latest = fixture(); latest.revision = 9; latest.settings.target_clients = 50; return latest; });
  const slow = h.ui.load(); await h.ui.load(); first.resolve(fixture()); await slow;
  assert.equal(h.get('priorities-target-clients').value,'50'); assert.match(h.get('priorities-goal').textContent,/2 of 50/);
 });
 await test('sync uses saved settings only, suppresses duplicate clicks and renders the actual returned sync result', async () => {
  const pending = deferred(); const h = harness((path,options,server) => path === '/api/priorities' ? clone(server.data) : pending.promise);
  await h.ui.load(); type(h.get('priorities-daily-focus'),'Not saved'); assert.equal(await h.ui.sync(),false); assert.equal(countPosts(h,'/api/priorities/sync'),0);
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
  h.server.data.periods.today.tasks[0].text = payload; h.server.data.notes_sync.error = payload; h.server.data.settings.daily_focus = payload;
  await h.ui.load(); assert.match(h.get('priorities-goal').textContent,/0 of 25/); assert.match(h.host.textContent,/Calls: 0 · Min 150 · Max 500/); assert.match(h.host.textContent,/Calls: — · Min 450 · Max 1,500/);
  assert(h.get('priorities-tasks').textContent.includes(payload)); assert.equal(h.get('priorities-daily-focus').value,payload);
  assert(!all(h.host).some(node => ['IMG','SCRIPT'].includes(node.tagName)));
 });
 await test('invalid settings do not send a POST and keep input available for correction', async () => {
  const h = harness(); await h.ui.load(); type(h.get('priorities-daily-focus'),'x'.repeat(161));
  assert.equal(await h.ui.save(),false); assert.equal(countPosts(h,'/api/priorities/settings'),0); assert.match(h.get('priorities-error').textContent,/focus lengths/);
  assert.equal(h.get('priorities-daily-focus').value.length,161);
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
