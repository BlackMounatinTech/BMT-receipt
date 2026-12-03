'use strict';
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const source = fs.readFileSync('crm_static/sales_call.js', 'utf8');
const clone = value => JSON.parse(JSON.stringify(value));
const flush = () => new Promise(resolve => setImmediate(resolve));
const deferred = () => { let resolve; const promise = new Promise(done => { resolve = done; }); return {promise, resolve}; };
async function until(predicate, message) { for (let i = 0; i < 30 && !predicate(); i++) await flush(); assert(predicate(), message); }
const firstCoach = {opening:{warmth:2, discussed:true, concerns:['budget'], resolved:[], notes:'Compare the fee', responses:{}}};
const secondCoach = {questions:{warmth:3, discussed:true, concerns:['capacity'], resolved:[], notes:'One additional patio', responses:{}}};

function harness({withCoach = true,sessionStore = new Map(),localStore = new Map()} = {}) {
 const ids = {}, storage = localStore, handlers = {}, docHandlers = {};
 class Element {
  constructor() { this.value = ''; this.children = []; this.hidden = false; this.dataset = {}; this.attributes = {}; }
  replaceChildren(...children) { this.children = children; }
  append(...children) { this.children.push(...children); }
  add(child) { this.children.push(child); }
  setAttribute(key, value) { this.attributes[key] = String(value); }
  getAttribute(key) { return this.attributes[key] ?? null; }
  removeAttribute(key) { delete this.attributes[key]; }
 }
 class Option { constructor(text, value) { this.text = text; this.value = String(value); } }
 const $ = selector => ids[selector] || (ids[selector] = new Element());
 function answerNodes() {
  const all = new Set();
  function visit(node) { if (!node || all.has(node)) return; all.add(node); for (const child of node.children || []) visit(child); }
  Object.values(ids).forEach(visit);
  return [...all].filter(node => node.dataset?.salesAnswer);
 }
 const fields = Object.fromEntries(['services','service_areas','google_reviews','project_photos','sources'].map(key => [key, new Element()]));
 const form = $('#sales-facts-form');
 form.elements = {namedItem:key => fields[key]};
 form.reset = () => Object.values(fields).forEach(field => { field.value = ''; });
 const server = {
  1:{services:'Excavation', service_areas:'Phoenix', google_reviews:'', project_photos:'', sources:''},
  2:{services:'Pavers', service_areas:'Mesa', google_reviews:'4.8 stars from 20 reviews', project_photos:'Before-and-after photos verified', sources:''},
  5:{services:'Customer service', service_areas:'Mesa', google_reviews:'', project_photos:'', sources:''}
 };
 const answers = {1:{}, 2:{}, 5:{goals:'Saved customer goal'}}, coaching = {1:clone(firstCoach), 2:clone(secondCoach), 5:{}};
 const rev = {1:0, 2:0, 5:0};
 const state = {failure:null, beforePost:null, posts:[], coach:null, loads:0, marked:0, popups:[], blockPopup:false};
 const defs = {trades:['Excavation','Concrete','Landscaping','Carpentry'], common:[['goals','Goals?']], specific:{Excavation:[['excavation_work','Excavation work?']], Landscaping:[['landscape_work','Landscape work?']]}, follow_up:[['concerns','Concerns?']]};
 const context = {
  Option, CustomEvent:class { constructor(type, options) { this.type = type; this.detail = options.detail; } },
  setTimeout:() => 1, clearTimeout() {}, confirm:() => true,
  document:{querySelector:$, querySelectorAll:answerNodes, createElement:() => new Element(), dispatchEvent() {}, addEventListener:(name, callback) => { docHandlers[name] = callback; }},
  window:{BMTPresentation:{save:async () => {state.presentationSaves=(state.presentationSaves||0)+1;return true;}}, addEventListener:(name, callback) => { handlers[name] = callback; }, open:(url, target) => {
   if(state.blockPopup)return null;
   const popup={location:{href:url},target,closed:false,close(){this.closed=true;}};state.popups.push(popup);return popup;
  }},
  location:{hash:'#sales-call'},
  localStorage:{getItem:key => storage.get(key) || null, setItem:(key, value) => { storage.set(key, value); }, removeItem:key => { storage.delete(key); }},
  sessionStorage:{getItem:key => sessionStore.get(key) || null, setItem:(key,value) => {sessionStore.set(key,value);}, removeItem:key => {sessionStore.delete(key);}},
  api:async (path, options) => {
   if (path === '/api/sales-call/ryan-test') return {lead:{id:100, company:'TEST — Ryan AI · Cedar Ridge Concrete', is_test:1, email:'michael@blackmountaintechnologies.ca'}};
   if (path === '/api/sales-call/test') return {lead:{id:99, company:'TEST — Sales Call', is_test:1, email:'michael@blackmountaintechnologies.ca'}};
   if (path === '/api/sales-call/questions') return defs;
   if (path === '/api/leads') return {leads:[{id:1, company:'One', status:'Call booked', call_start_utc:'2030-01-01'}, {id:2, company:'Two', status:'Call booked', call_start_utc:'2030-01-02'}, {id:3, company:'Cold', status:'New', call_start_utc:null}, {id:4, company:'Test', status:'Call booked', call_start_utc:'2030-01-01', is_test:1}, {id:5, company:'Customer', status:'Won', call_start_utc:'2030-01-01'}]};
   const id = Number(path.split('/')[3]);
   if(id===100)return {lead_id:100,company:'TEST — Ryan AI · Cedar Ridge Concrete',practice_company:'Cedar Ridge Concrete',contact:'Ryan',practice_scenario:'concrete',location:'Sacramento, California',data:clone(server[1]),answers:{},coaching:{},revision:0};
   if (options) {
    const payload = JSON.parse(options.body);
    state.posts.push({id, payload:clone(payload)});
    if (state.beforePost) await state.beforePost({id, payload});
    if (state.failure) throw state.failure;
    if (payload.revision !== rev[id]) { const error = Error('These company facts changed elsewhere. Reload before saving.'); error.status = 409; throw error; }
    server[id] = clone(payload.data); answers[id] = clone(payload.answers);
    if (Object.hasOwn(payload, 'coaching')) coaching[id] = clone(payload.coaching);
    rev[id]++;
   }
   return {lead_id:id, company:id === 1 ? 'One' : id === 5 ? 'Customer' : 'Two', contact:id === 1 ? 'Fernando' : id === 2 ? 'John' : 'Pat', location:'Arizona', data:clone(server[id]), answers:clone(answers[id]), coaching:clone(coaching[id]), revision:rev[id]};
  }
 };
 if (withCoach) context.window.BMTSalesCoachUI = {create:callbacks => {
  state.coach = callbacks;
  return {load() { state.loads++; }, markChanged() { state.marked++; }};
 }};
 vm.runInNewContext(source, context);
 const picker = $('#sales-prospect');
 const answer = key => answerNodes().find(node => node.dataset.salesAnswer === key);
 const editAnswer = (key, value) => { const node = answer(key); assert(node, 'Missing canonical answer ' + key); node.value = value; node.oninput(); };
 const editCoach = value => { assert(state.coach, 'Optional coaching UI was not attached'); state.coach.onChange(clone(value)); };
 const view = () => { assert(state.coach); return clone(state.coach.read()); };
 const select = async id => { picker.value = String(id); return picker.onchange(); };
 const submit = async () => { form.onsubmit({preventDefault() {}}); await flush(); await flush(); };
 const text = () => $('#sales-opening').children.map(node => node.textContent).join('\n');
 const draft = id => JSON.parse(storage.get('bmt-sales-facts:' + id) || 'null');
 return {$, context, fields, form, picker, storage, sessionStore, handlers, state, server, answers, coaching, rev, answer, editAnswer, editCoach, view, select, submit, text, draft, docHandlers};
}

let passed = 0;
async function test(name, run) { await run(); passed++; console.log('PASS:', name); }
(async () => {
 await test('fresh practice drops saved answers and check-ins without changing the saved call', async () => {
  const h=harness();await flush();h.answers[1]={goals:'Saved goal',excavation_work:'site prep, grading, foundations'};
  h.coaching[1]={questions:{...secondCoach.questions,responses:{q_ideal_jobs_previous:{prompt:'What work?',answer:'site prep, grading, foundations'}}}};
  await h.select(1);const saved=clone({answers:h.answers[1],coaching:h.coaching[1],data:h.server[1],revision:h.rev[1]});
  await h.$('#sales-fresh-practice').onclick();assert.equal(h.answer('goals').value,'');assert.equal(h.answer('excavation_work').value,'');assert.deepEqual(h.view().coaching,{});assert.equal(h.$('#sales-trade').value,'Excavation');assert.equal(h.fields.services.value,'Excavation');
  assert.equal(h.$('#sales-practice-notice').hidden,false);assert.equal(h.$('#sales-return-saved').hidden,false);assert.equal(h.sessionStore.get('bmt-sales-practice-mode'),'1');assert.match(h.$('#sales-ryan-launch a').href,/&fresh=1$/);
  h.editAnswer('goals','Practice only goal');h.editAnswer('excavation_work','Practice only job');h.editCoach({questions:{warmth:3,responses:{q_practice:{prompt:'Goal?',answer:'Practice only goal'}}}});await h.submit();h.handlers.beforeunload();
  assert.equal(h.state.posts.length,0);assert.equal(h.draft(1),null);assert.deepEqual({answers:h.answers[1],coaching:h.coaching[1],data:h.server[1],revision:h.rev[1]},saved);
  const link=h.$('#sales-ryan-launch a');await link.onclick({preventDefault(){},currentTarget:link});assert.match(h.state.popups[0].location.href,/&fresh=1$/);assert.equal(h.state.posts.length,0);
  const presentationSaves=h.state.presentationSaves||0;await h.select(2);assert.equal(h.answer('goals').value,'');assert.deepEqual(h.view().coaching,{});assert.equal(h.state.presentationSaves||0,presentationSaves);
  await h.select(1);h.editAnswer('goals','Another practice goal');await h.$('#sales-fresh-practice').onclick();assert.equal(h.answer('goals').value,'');assert.deepEqual(h.view().coaching,{});
  await h.$('#sales-return-saved').onclick();assert.equal(h.answer('goals').value,'Saved goal');assert.equal(h.answer('excavation_work').value,'site prep, grading, foundations');assert.deepEqual(h.view().coaching,saved.coaching);assert.equal(h.sessionStore.has('bmt-sales-practice-mode'),false);assert.equal(h.$('#sales-practice-notice').hidden,true);
 });
 await test('refresh in fresh practice keeps only its mode marker and restores no practice or saved answers', async () => {
  const h=harness();await flush();await h.select(5);await h.$('#sales-fresh-practice').onclick();h.editAnswer('goals','Temporary test goal');h.editCoach(firstCoach);h.handlers.beforeunload();
  h.storage.set('bmt-sales-facts:5',JSON.stringify({revision:0,data:h.server[5],answers:{goals:'Old cached draft'},coaching:secondCoach}));
  const refreshed=harness({sessionStore:h.sessionStore,localStore:h.storage});await until(()=>refreshed.answer('goals'),'Practice prospect should reload');
  assert.equal(refreshed.picker.value,'5');assert.equal(refreshed.answer('goals').value,'');assert.deepEqual(refreshed.view().coaching,{});assert.equal(refreshed.state.posts.length,0);assert.equal(refreshed.answers[5].goals,'Saved customer goal');assert.equal(refreshed.draft(5).answers.goals,'Old cached draft','A fresh run must not delete a real local draft');
 });
 await test('starting fresh waits for the latest real save and preserves failed real drafts', async () => {
  const h=harness();await flush();await h.select(1);h.editAnswer('goals','Real goal before practice');const gate=deferred();let claimed=false;h.state.beforePost=()=>{claimed=true;return gate.promise;};h.form.onsubmit({preventDefault(){}});
  await until(()=>claimed,'Save should start');const fresh=h.$('#sales-fresh-practice').onclick();assert.equal(h.sessionStore.has('bmt-sales-practice-mode'),false);h.editAnswer('goals','Latest real goal');gate.resolve();await fresh;
  assert.equal(h.answers[1].goals,'Latest real goal');assert.equal(h.answer('goals').value,'');assert.equal(h.sessionStore.get('bmt-sales-practice-mode'),'1');
  const failed=harness();await flush();await failed.select(1);failed.editAnswer('goals','Real unsaved answer');failed.state.failure=Error('Save failed');assert.equal(await failed.$('#sales-fresh-practice').onclick(),false);assert.equal(failed.sessionStore.has('bmt-sales-practice-mode'),false);assert.equal(failed.answer('goals').value,'Real unsaved answer');assert.equal(failed.draft(1).answers.goals,'Real unsaved answer');
 });
 await test('practice follows the selected prospect and saves pending answers before opening its call', async () => {
  const h=harness();await flush();await h.select(1);
  const link=h.$('#sales-ryan-launch a');
  assert.equal(h.$('#sales-ryan-launch').hidden,false);assert.equal(link.href,'http://127.0.0.1:4318/?call=1&lead_id=1');assert.match(link.textContent,/Fernando · One/);
  assert.match(h.$('#sales-ryan-launch small').textContent,/simulated conversation/);
  h.editAnswer('goals','More grading projects');const gate=deferred();h.state.beforePost=()=>gate.promise;
  const opened=link.onclick({preventDefault(){},currentTarget:link});
  assert.equal(h.state.popups.length,1,'Popup must open synchronously before saving');assert.equal(h.state.popups[0].location.href,'about:blank');
  gate.resolve();await opened;
  assert.equal(h.answers[1].goals,'More grading projects');assert.equal(h.state.popups[0].location.href,'http://127.0.0.1:4318/?call=1&lead_id=1');assert.equal(h.state.popups[0].target,'_blank','An existing active call must not be navigated away');
  await h.select(2);assert.equal(link.href,'http://127.0.0.1:4318/?call=1&lead_id=2');assert.match(link.textContent,/John · Two/);
  await h.select(100);assert.equal(link.href,'http://127.0.0.1:4318/?call=1&scenario=concrete');assert.match(link.textContent,/Ryan · Cedar Ridge Concrete/);assert.match(h.$('#sales-ryan-launch small').textContent,/Fictional practice buyer/);
  await h.select('');assert.equal(h.$('#sales-ryan-launch').hidden,true);
 });
 await test('practice closes its blank popup if the selected prospect cannot be saved', async () => {
  const h=harness();await flush();await h.select(1);h.editAnswer('goals','Unsaved goal');h.state.failure=Error('Save failed');
  const link=h.$('#sales-ryan-launch a');await link.onclick({preventDefault(){},currentTarget:link});
  assert.equal(h.state.popups[0].closed,true);assert.equal(h.state.popups[0].location.href,'about:blank');assert.match(h.$('#sales-prospect-error').textContent,/Save failed/);
  h.state.blockPopup=true;await link.onclick({preventDefault(){},currentTarget:link});assert.match(h.$('#sales-prospect-error').textContent,/Allow pop-ups/);
 });
 await test('existing worksheet works without the optional coaching UI', async () => {
  const h = harness({withCoach:false}); await flush();
  assert.deepEqual(h.picker.children.map(option => option.value), ['', '100', '99', '5', '1', '2']);
  await h.select(1); assert.match(h.text(), /Hey Fernando, how’s it going/); assert.match(h.text(), /good fit for us to work with/); assert.match(h.text(), /details at the end, including the management fee/); assert.equal(h.fields.services.value, 'Excavation');
  assert.match(h.text(), /myself and my company and our success/); assert.doesNotMatch(h.text(), /my companies/); assert.match(h.text(), /what our advertising looks like and what your advertising would look like/); assert.match(h.text(), /How does that sound\? Do you have any questions\?/);
  assert.match(h.text(), /company, One/); assert.match(h.text(), /located in Arizona/); assert.match(h.text(), /services include Excavation/); assert.match(h.text(), /service areas: Phoenix/); assert.match(h.text(), /not checked/); assert.doesNotMatch(h.text(), /definitely have/);
  assert.equal(h.$('#sales-trade-heading').textContent, 'Details about their excavation jobs');
  const exampleChanged = h.docHandlers['crm-presentation-example-changed'];
  exampleChanged({detail:{id:1, settings:{job_low:8000, job_high:12000, basis:'confirmed'}}});
  assert.match(h.$('#sales-opportunity-recap').textContent, /\$24,000 to \$36,000 USD/); assert.match(h.$('#sales-opportunity-recap').textContent, /job values you confirmed/);
  exampleChanged({detail:{id:2, settings:{job_low:5000, job_high:10000, basis:'illustrative'}}});
  assert.match(h.$('#sales-opportunity-recap').textContent, /\$24,000 to \$36,000 USD/);
  h.editAnswer('goals', 'More septic jobs'); h.fields.services.value = 'Foundation excavation'; h.form.oninput();
  await h.select(2); assert.match(h.text(), /Hey John, how’s it going/); assert.equal(h.fields.services.value, 'Pavers'); assert.equal(h.answers[1].goals, 'More septic jobs'); assert.equal(h.fields.project_photos.value, 'Before-and-after photos verified'); assert.doesNotMatch(h.text(), /Foundation excavation/);
  assert.match(h.text(), /services include Pavers/); assert.match(h.text(), /4.8 stars from 20 reviews on Google/); assert.match(h.text(), /definitely have some before-and-after photos/); assert.match(h.text(), /Correct me if I got any of that wrong/);
  assert.doesNotMatch(h.$('#sales-opportunity-recap').textContent, /\$24,000/);
  exampleChanged({detail:{id:2, settings:{job_low:5000, job_high:10000, basis:'illustrative'}}}); assert.match(h.$('#sales-opportunity-recap').textContent, /illustrative job values/); assert.match(h.$('#sales-opportunity-recap').textContent, /\$15,000 to \$30,000 USD/);
  assert.equal(h.$('#sales-trade').value, 'Landscaping'); assert(h.answer('landscape_work'));
  await h.select(1); assert.equal(h.fields.services.value, 'Foundation excavation'); assert.equal(h.answer('goals').value, 'More septic jobs');
  h.fields.services.value = 'Septic excavation'; h.form.oninput(); h.state.failure = Error('Save failed'); await h.submit();
  assert.match(h.$('#sales-prospect-error').textContent, /Save failed/); assert(h.draft(1));
  await h.select(2); assert.equal(h.picker.value, '1');
  h.state.failure = null; await h.submit(); assert.equal(h.server[1].services, 'Septic excavation'); assert.equal(h.server[2].services, 'Pavers'); assert.equal(h.draft(1), null);
  h.context.location.hash = '#customers'; h.storage.delete('bmt-sales-prospect');
  assert.equal(await h.context.window.BMTSalesCall.open(5), true); assert.equal(h.picker.value, '5'); assert.equal(h.context.location.hash, '#sales-call'); assert.match(h.$('#sales-prospect-summary').textContent, /Customer/); assert.equal(h.answer('goals').value, 'Saved customer goal');
 });
 await test('coaching is included in local recovery drafts, POSTs and per-prospect readback', async () => {
  const h = harness(); await flush(); await h.select(1); assert.equal(h.view().leadId, 1); assert.deepEqual(h.view().coaching, firstCoach);
  const changed = {opening:{...firstCoach.opening, warmth:1, notes:'Needs proof before deciding', responses:{trust:{prompt:'What would you like to verify?', answer:'Actual reporting examples'}}}, close:{position:'considering'}};
  h.editAnswer('goals', 'Two profitable house pads'); h.editCoach(changed);
  assert.deepEqual(h.draft(1).coaching, changed); assert.equal(h.draft(1).answers.goals, 'Two profitable house pads');
  await h.select(2); assert.deepEqual(h.state.posts[0].payload.coaching, changed); assert.deepEqual(h.coaching[1], changed); assert.equal(h.draft(1), null);
  assert.equal(h.view().leadId, 2); assert.deepEqual(h.view().coaching, secondCoach);
  const other = {questions:{...secondCoach.questions, notes:'Second company only'}}; h.editCoach(other); await h.select(1);
  assert.deepEqual(h.view().coaching, changed); assert.deepEqual(h.coaching[2], other); assert.equal(h.answer('goals').value, 'Two profitable house pads');
  assert(h.state.loads >= 3, 'Coaching UI is reloaded on prospect selection');
 });
 await test('legacy local draft without coaching preserves the current server coaching', async () => {
  const h = harness(); await flush();
  h.storage.set('bmt-sales-facts:1', JSON.stringify({revision:0, data:h.server[1], answers:{trade:'Excavation', goals:'Recovered legacy goal'}}));
  await h.select(1); assert.equal(h.answer('goals').value, 'Recovered legacy goal'); assert.deepEqual(h.view().coaching, firstCoach);
  await h.submit(); assert.equal(h.answers[1].goals, 'Recovered legacy goal'); assert.deepEqual(h.coaching[1], firstCoach); assert.deepEqual(h.state.posts[0].payload.coaching, firstCoach);
 });
 await test('older-revision legacy draft keeps server coaching and cannot overwrite a newer worksheet', async () => {
  const h = harness(); await flush();
  const current = {opening:{...firstCoach.opening, warmth:3, notes:'Newer server check-in'}};
  h.coaching[1] = clone(current); h.answers[1] = {goals:'Current saved goal'}; h.rev[1] = 1;
  h.storage.set('bmt-sales-facts:1', JSON.stringify({revision:0, data:h.server[1], answers:{trade:'Excavation', goals:'Old local goal'}}));
  await h.select(1); assert.equal(h.answer('goals').value, 'Old local goal'); assert.deepEqual(h.view().coaching, current);
  await h.select(2); assert.equal(h.picker.value, '1'); assert.equal(h.state.posts.length, 0); assert.deepEqual(h.coaching[1], current);
  assert.equal(h.draft(1).answers.goals, 'Old local goal');
  h.$('#sales-answers-reload').onclick(); await until(() => h.answer('goals')?.value === 'Current saved goal', 'Reload must replace the explicitly discarded older draft');
  assert.deepEqual(h.view().coaching, current); assert.equal(h.draft(1), null);
 });
 await test('canonical coaching answers sync only known worksheet keys', async () => {
  const h = harness(); await flush(); await h.select(1);
  assert.equal(h.state.coach.onAnswer('goals', 'Three additional site-preparation jobs'), true);
  assert.equal(h.answer('goals').value, 'Three additional site-preparation jobs');
  assert.equal(h.state.coach.onAnswer('invented_key', 'Must not become a worksheet answer'), false);
  h.editCoach(h.view().coaching); await h.submit();
  assert.equal(h.answers[1].goals, 'Three additional site-preparation jobs'); assert(!Object.hasOwn(h.answers[1], 'invented_key'));
 });
 await test('switch waits through repeated in-flight edits until latest answers and coaching are saved', async () => {
  const h = harness(); await flush(); await h.select(1);
  const first = deferred(), second = deferred(); let claimed = 0, finished = false;
  h.state.beforePost = async ({id}) => { if (id !== 1) return; claimed++; if (claimed === 1) await first.promise; if (claimed === 2) await second.promise; };
  h.editAnswer('goals', 'First answer'); h.editCoach({opening:{...firstCoach.opening, notes:'First check-in'}});
  const switching = h.select(2).then(result => { finished = true; return result; });
  await until(() => claimed === 1, 'Initial save must start before navigation');
  h.editAnswer('goals', 'Second answer typed during save'); h.editCoach({opening:{...firstCoach.opening, notes:'Second check-in'}}); first.resolve();
  await until(() => claimed === 2, 'Navigation must flush edits made during the first save');
  assert.equal(finished, false, 'Cannot switch while the second save is pending'); assert.equal(h.view().leadId, 1);
  h.editAnswer('goals', 'Latest answer typed during second save'); const latest = {opening:{...firstCoach.opening, warmth:3, notes:'Latest check-in', responses:{budget:{prompt:'What is still unclear?', answer:'Ad spend is separate'}}}};
  h.editCoach(latest); second.resolve(); await switching;
  assert.equal(h.picker.value, '2'); assert.equal(h.answers[1].goals, 'Latest answer typed during second save'); assert.deepEqual(h.coaching[1], latest); assert.equal(h.rev[1], 3); assert.equal(h.draft(1), null);
  assert.deepEqual(h.coaching[2], secondCoach); assert.deepEqual(h.view().coaching, secondCoach);
 });
 await test('failed in-flight save keeps full draft and blocks switch without silently retrying', async () => {
  const h = harness(); await flush(); await h.select(1);
  const gate = deferred(); let claimed = false;
  h.state.beforePost = async () => { claimed = true; await gate.promise; };
  const local = {opening:{...firstCoach.opening, warmth:1, notes:'Unsent concern'}};
  h.editAnswer('goals', 'Unsaved goal'); h.editCoach(local); h.form.onsubmit({preventDefault() {}});
  await until(() => claimed, 'Save must be in flight'); const switching = h.select(2);
  h.state.failure = Error('Save failed'); gate.resolve(); await switching;
  assert.equal(h.picker.value, '1'); assert.equal(h.state.posts.length, 1, 'A failed save must not be silently retried by a waiting switch');
  assert.equal(h.draft(1).answers.goals, 'Unsaved goal'); assert.deepEqual(h.draft(1).coaching, local); assert.deepEqual(h.coaching[1], firstCoach); assert.deepEqual(h.coaching[2], secondCoach);
  assert.match(h.$('#sales-answer-state').textContent, /Not saved|Draft/i);
 });
 await test('409 preserves coaching draft and blocks navigation until explicit reload', async () => {
  const h = harness(); await flush(); await h.select(1);
  const external = {opening:{...firstCoach.opening, notes:'Updated in another session'}};
  h.coaching[1] = clone(external); h.answers[1] = {goals:'Other session goal'}; h.rev[1]++;
  const local = {opening:{...firstCoach.opening, notes:'Local unresolved concern'}}; h.editAnswer('goals', 'Local goal'); h.editCoach(local);
  await h.select(2); assert.equal(h.picker.value, '1'); assert.match(h.$('#sales-prospect-error').textContent, /changed elsewhere|older|Reload/i);
  assert.deepEqual(h.draft(1).coaching, local); assert.equal(h.draft(1).revision, 0); assert.deepEqual(h.coaching[1], external);
  const attempts = h.state.posts.length; h.editAnswer('goals', 'Latest local goal'); await h.select(2);
  assert.equal(h.state.posts.length, attempts, 'Conflict must remain stale rather than retry the old revision'); assert.equal(h.draft(1).answers.goals, 'Latest local goal');
  h.$('#sales-answers-reload').onclick(); await until(() => h.answer('goals')?.value === 'Other session goal', 'Explicit reload must load the current server answers');
  assert.deepEqual(h.view().coaching, external); assert.equal(h.draft(1), null); await h.select(2); assert.equal(h.picker.value, '2');
 });
 console.log('PASS:', passed, 'sales-call UI checks');
})().catch(error => { console.error(error); process.exitCode = 1; });
