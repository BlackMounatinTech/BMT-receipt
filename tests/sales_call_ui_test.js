'use strict';
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const source = fs.readFileSync('crm_static/sales_call.js', 'utf8');
const clone = value => JSON.parse(JSON.stringify(value));
const flush = () => new Promise(resolve => setImmediate(resolve));
const deferred = () => { let resolve; const promise = new Promise(done => { resolve = done; }); return {promise, resolve}; };
async function until(predicate, message) { for (let i = 0; i < 30 && !predicate(); i++) await flush(); assert(predicate(), message); }
const firstCoach = {opening:{warmth:2, discussed:true, concerns:['budget'], resolved:[], notes:'Compare the fee', responses:{}}};
const secondCoach = {questions:{warmth:3, discussed:true, concerns:['capacity'], resolved:[], notes:'One additional patio', responses:{}}};

function harness({withCoach = true,sessionStore = new Map(),localStore = new Map(),runMode='real',search=''} = {}) {
 if(runMode)sessionStore.set('bmt-sales-run-mode',runMode);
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
 const rev = {1:0, 2:0, 5:0}, meetings = {1:[],2:[],5:[]};
 const state = {failure:null, beforePost:null, posts:[], coach:null, loads:0, marked:0, popups:[], blockPopup:false, archiveReads:[], archiveSummaries:{1:[],2:[],5:[]}, archiveSnapshots:{}, beforeArchiveRead:null};
 const defs = {trades:['Excavation','Concrete','Landscaping','Carpentry'], common:[['goals','Goals?'],['ideal_jobs','Ideal jobs?'],['project_value','Project value?'],['capacity','Capacity?'],['service_area','Service area?'],['lead_quality','Lead quality?']], specific:{Excavation:[['excavation_work','Excavation work?']], Landscaping:[['landscape_work','Landscape work?']]}, follow_up:[['concerns','Concerns?']]};
 const context = {
  Option, URLSearchParams, CustomEvent:class { constructor(type, options) { this.type = type; this.detail = options.detail; } },
  setTimeout:() => 1, clearTimeout() {}, confirm:() => true,
  document:{querySelector:$, querySelectorAll:answerNodes, createElement:() => new Element(), dispatchEvent() {}, addEventListener:(name, callback) => { docHandlers[name] = callback; }},
  window:{BMTCampaign:require('../crm_static/campaign_plan.js'),BMTPresentation:{save:async () => {state.presentationSaves=(state.presentationSaves||0)+1;return true;}}, addEventListener:(name, callback) => { handlers[name] = callback; }, open:(url, target) => {
   if(state.blockPopup)return null;
   const popup={location:{href:url},target,closed:false,messages:[],postMessage(data,origin){this.messages.push({data:clone(data),origin});},close(){this.closed=true;}};state.popups.push(popup);return popup;
  }},
  location:{hash:'#sales-call',search,origin:'https://crm.example'},
  localStorage:{getItem:key => storage.get(key) || null, setItem:(key, value) => { storage.set(key, value); }, removeItem:key => { storage.delete(key); }},
  sessionStorage:{getItem:key => sessionStore.get(key) || null, setItem:(key,value) => {sessionStore.set(key,value);}, removeItem:key => {sessionStore.delete(key);}},
  api:async (path, options) => {
   if (path === '/api/sales-call/ryan-test') return {lead:{id:100, company:'TEST — Ryan AI · Cedar Ridge Concrete', is_test:1, email:'michael@blackmountaintechnologies.ca'}};
   if (path === '/api/sales-call/test') return {lead:{id:99, company:'TEST — Sales Call', is_test:1, email:'michael@blackmountaintechnologies.ca'}};
   if (path === '/api/sales-call/questions') return defs;
   if (path === '/api/leads') return {leads:[{id:1, company:'One', status:'Call booked', call_start_utc:'2030-01-01'}, {id:2, company:'Two', status:'Call booked', call_start_utc:'2030-01-02'}, {id:3, company:'Cold', status:'New', call_start_utc:null}, {id:4, company:'Test', status:'Call booked', call_start_utc:'2030-01-01', is_test:1}, {id:5, company:'Customer', status:'Won', call_start_utc:'2030-01-01'}]};
   const id = Number(path.split('/')[3]);
   if(path.includes('/meetings/discarded')){
    assert.equal(options,undefined,'Loading test answers must use GET only');state.archiveReads.push(path);
    if(state.beforeArchiveRead)await state.beforeArchiveRead(path);
    if(path.endsWith('/meetings/discarded'))return {discarded_meetings:clone(state.archiveSummaries[id]||[])};
    return clone(state.archiveSnapshots[path.split('/').at(-1)]);
   }
   if(id===100)return {lead_id:100,company:'TEST — Ryan AI · Cedar Ridge Concrete',practice_company:'Cedar Ridge Concrete',contact:'Ryan',practice_scenario:'concrete',location:'Sacramento, California',data:clone(server[1]),answers:{},coaching:{},revision:0};
   let meeting=null;
   if (options) {
    const payload = JSON.parse(options.body);
    state.posts.push({id, path, payload:clone(payload)});
    if (state.beforePost) await state.beforePost({id, payload});
    if (state.failure) throw state.failure;
    if (payload.revision !== rev[id]) { const error = Error('These company facts changed elsewhere. Reload before saving.'); error.status = 409; throw error; }
    server[id] = clone(payload.data); if(Object.hasOwn(payload,'answers'))answers[id] = clone(payload.answers);
    if (Object.hasOwn(payload, 'coaching')) coaching[id] = clone(payload.coaching);
    rev[id]++;
    if(path.endsWith('/meetings')){meeting=meetings[id].find(m=>m.id===payload.meeting_id);if(!meeting){meeting={id:payload.meeting_id,number:meetings[id].length+1,saved_at:'2030-01-01T00:00:00Z'};meetings[id].push(meeting);}}
   }
   return {lead_id:id, company:id === 1 ? 'One' : id === 5 ? 'Customer' : 'Two', contact:id === 1 ? 'Fernando' : id === 2 ? 'John' : 'Pat', location:'Arizona', data:clone(server[id]), answers:clone(answers[id]), coaching:clone(coaching[id]), revision:rev[id], ...(meeting?{meeting:clone(meeting)}:{}),meetings:clone(meetings[id])};
  }
 };
 if (withCoach) context.window.BMTSalesCoachUI = {create:callbacks => {
  state.coach = callbacks;
  return {load() { state.loads++; }, markChanged() { state.marked++; }, refreshAll(){state.meetingRefreshes=(state.meetingRefreshes||0)+1;state.refreshedGuidance=clone(callbacks.read());}};
 }};
 vm.runInNewContext(source, context);
 const picker = $('#sales-prospect');
 const answer = key => answerNodes().find(node => node.dataset.salesAnswer === key);
 const editAnswer = (key, value) => { const node = answer(key); assert(node, 'Missing canonical answer ' + key); node.value = value; node.oninput(); };
 const editCoach = value => { assert(state.coach, 'Optional coaching UI was not attached'); state.coach.onChange(clone(value)); };
 const view = () => { assert(state.coach); return clone(state.coach.read()); };
 const select = async id => { picker.value = String(id); return picker.onchange(); };
 const submit = () => context.window.BMTSalesCall.saveMeeting();
 const text = () => $('#sales-opening').children.map(node => node.textContent).join('\n');
 const draft = id => JSON.parse(storage.get('bmt-sales-facts:' + id) || 'null');
 return {$, context, fields, form, picker, storage, sessionStore, handlers, state, server, answers, coaching, rev, meetings, answer, editAnswer, editCoach, view, select, submit, text, draft, docHandlers};
}

let passed = 0;
async function test(name, run) { await run(); passed++; console.log('PASS:', name); }
(async () => {
 await test('Test run is the default and cannot save worksheet or research, while rehearsal remains available',async()=>{
  const h=harness({runMode:null});await flush();await h.select(1);h.editAnswer('goals','Practice only');h.editCoach(firstCoach);
  assert.equal(h.context.window.BMTSalesCall.isTestRun(),true);assert.equal(h.$('#sales-run-mode').value,'test');
  assert.equal(h.$('#sales-meeting-save').disabled,true);assert.equal(h.$('#sales-meeting-save-inline').disabled,true);assert.equal(h.$('#sales-facts-save').disabled,true);
  assert.equal(await h.submit(),false);assert.equal(await h.form.onsubmit({preventDefault(){}}),false);assert.equal(h.state.posts.length,0);
  assert.match(h.$('#sales-meeting-state').textContent,/Test run/);assert.equal(h.answer('goals').value,'Practice only');
  const link=h.$('#sales-ryan-launch a');link.onclick({preventDefault(){},currentTarget:link});assert.equal(h.state.popups.length,1);assert.match(h.state.popups[0].location.href,/lead_id=1/);
  await h.$('#sales-presentation-open').onclick({preventDefault(){}});assert.equal(h.state.presentationSaves||0,0);assert.equal(h.state.posts.length,0);
 });
 await test('switching to Real meeting preserves inputs and enables deliberate save; switching back blocks it',async()=>{
  const h=harness({runMode:null});await flush();await h.select(1);h.editAnswer('goals','Two new projects');h.editCoach(firstCoach);
  h.$('#sales-run-mode').value='real';h.$('#sales-run-mode').onchange();assert.equal(h.state.posts.length,0);assert.equal(h.answer('goals').value,'Two new projects');assert.deepEqual(h.view().coaching,firstCoach);
  assert.equal(h.$('#sales-meeting-save').disabled,false);assert.equal(h.$('#sales-meeting-save-inline').disabled,false);assert.equal(h.$('#sales-facts-save').disabled,false);assert.equal(await h.submit(),true);assert.equal(h.meetings[1].length,1);
  h.$('#sales-run-mode').value='test';h.$('#sales-run-mode').onchange();h.editAnswer('goals','Another practice answer');assert.equal(await h.submit(),false);assert.equal(h.state.posts.length,1);assert.equal(h.answers[1].goals,'Two new projects');
  assert.equal(h.sessionStore.get('bmt-sales-run-mode'),'test');assert.equal(h.draft(1),null);
 });
 await test('explicit URL run type overrides remembered type and only the mode survives reload',async()=>{
  const sessionStore=new Map([['bmt-sales-run-mode','real']]),localStore=new Map([['bmt-sales-prospect','1']]);
  const h=harness({runMode:null,sessionStore,localStore,search:'?run_mode=test'});await until(()=>h.answer('goals'),'Prospect should load');assert.equal(h.context.window.BMTSalesCall.isTestRun(),true);assert.equal(sessionStore.get('bmt-sales-run-mode'),'test');h.editAnswer('goals','Temporary test answer');
  const reloaded=harness({runMode:null,sessionStore,localStore});await until(()=>reloaded.answer('goals'),'Reloaded prospect should load');assert.equal(reloaded.context.window.BMTSalesCall.isTestRun(),true);assert.equal(reloaded.answer('goals').value,'');assert.equal(reloaded.state.posts.length,0);
 });
 await test('Load last test answers uses the discarded archive read-only and starts a fresh in-memory meeting',async()=>{
  const h=harness({runMode:null});await flush();await h.select(1);h.fields.services.value='Current company research';h.form.oninput();
  h.state.archiveSummaries[1]=[{id:'older-test',discarded_at:'2026-12-01T00:00:00Z'},{id:'last-test',discarded_at:'2026-12-03T00:00:00Z'}];
  h.state.archiveSnapshots['last-test']={discarded_meeting:{id:'last-test',number:1},data:{services:'Outdated company research'},answers:{goals:'Recovered practice goal',trade:'Excavation'},coaching:clone(firstCoach)};
  assert.equal(h.$('#sales-load-test-answers').hidden,false);assert.equal(await h.$('#sales-load-test-answers').onclick(),true);
  assert.deepEqual(h.state.archiveReads,['/api/leads/1/sales-call/meetings/discarded','/api/leads/1/sales-call/meetings/discarded/last-test']);
  assert.equal(h.answer('goals').value,'Recovered practice goal');assert.deepEqual(h.view().coaching,firstCoach);assert.equal(h.fields.services.value,'Current company research');
  assert.equal(h.state.posts.length,0);assert.equal(h.meetings[1].length,0);assert.equal(h.context.window.BMTSalesCall.isTestRun(),true);assert.match(h.$('#sales-meeting-state').textContent,/practice only/);
  h.$('#sales-run-mode').value='real';h.$('#sales-run-mode').onchange();assert.equal(h.$('#sales-load-test-answers').hidden,true);
  assert.equal(await h.$('#sales-load-test-answers').onclick(),false);assert.equal(h.state.archiveReads.length,2);assert.equal(h.state.posts.length,0);
  assert.equal(await h.submit(),true);assert.notEqual(h.state.posts[0].payload.meeting_id,'last-test');assert.equal(h.answers[1].goals,'Recovered practice goal');assert.equal(h.meetings[1].length,1);
 });
 await test('discarded test answers never load automatically and an empty archive explains the result',async()=>{
  const sessionStore=new Map([['bmt-sales-run-mode','test']]),localStore=new Map([['bmt-sales-prospect','1']]);
  const h=harness({runMode:null,sessionStore,localStore});await until(()=>h.answer('goals'),'Selected company must reload');
  assert.equal(h.answer('goals').value,'');assert.equal(h.state.archiveReads.length,0);h.editAnswer('goals','Keep this practice answer');
  assert.equal(await h.$('#sales-load-test-answers').onclick(),false);assert.match(h.$('#sales-meeting-state').textContent,/No discarded test answers/);assert.equal(h.answer('goals').value,'Keep this practice answer');assert.equal(h.state.posts.length,0);
  const reloaded=harness({runMode:null,sessionStore,localStore});await until(()=>reloaded.answer('goals'),'Reloaded company must load');assert.equal(reloaded.answer('goals').value,'');assert.equal(reloaded.state.archiveReads.length,0);
 });
 await test('late discarded-answer reads cannot overwrite another selected prospect or a real meeting',async()=>{
  const h=harness({runMode:null});await flush();await h.select(1);
  h.state.archiveSummaries[1]=[{id:'last-test',discarded_at:'2026-12-03T00:00:00Z'}];h.state.archiveSnapshots['last-test']={discarded_meeting:{id:'last-test'},answers:{goals:'Do not leak this answer'},coaching:clone(firstCoach)};
  const gate=deferred();h.state.beforeArchiveRead=path=>path.endsWith('/last-test')?gate.promise:undefined;
  const loading=h.$('#sales-load-test-answers').onclick();await until(()=>h.state.archiveReads.length===2,'Archive snapshot read must start');
  await h.select(2);h.editAnswer('goals','Second prospect current answer');gate.resolve();assert.equal(await loading,false);assert.equal(h.picker.value,'2');assert.equal(h.answer('goals').value,'Second prospect current answer');assert.deepEqual(h.view().coaching,{});assert.equal(h.state.posts.length,0);
  await h.select(1);const realGate=deferred();h.state.beforeArchiveRead=()=>realGate.promise;const switched=h.$('#sales-load-test-answers').onclick();await until(()=>h.state.archiveReads.length===3,'Second archive load must start');
  h.$('#sales-run-mode').value='real';h.$('#sales-run-mode').onchange();realGate.resolve();assert.equal(await switched,false);assert.equal(h.answer('goals').value,'');assert.equal(h.state.archiveReads.length,3);assert.equal(h.state.posts.length,0);
 });
 await test('reload starts blank even with saved answers, coaching, browser drafts and old practice mode',async()=>{
  const localStore=new Map([['bmt-sales-prospect','5'],['bmt-sales-facts:5',JSON.stringify({revision:0,data:{},answers:{goals:'Old cached goal'},coaching:firstCoach})]]),sessionStore=new Map([['bmt-sales-practice-mode','1']]);
  const h=harness({localStore,sessionStore});await until(()=>h.answer('goals'),'Selected company must reload');
  assert.equal(h.picker.value,'5');assert.equal(h.answer('goals').value,'');assert.deepEqual(h.view().coaching,{});assert.equal(h.fields.services.value,'Customer service');assert.equal(h.state.posts.length,0);
  h.editAnswer('goals','Temporary answer');h.editCoach(firstCoach);assert.equal(h.handlers.beforeunload,undefined);
  const refreshed=harness({localStore,sessionStore});await until(()=>refreshed.answer('goals'),'Reload must select company');assert.equal(refreshed.answer('goals').value,'');assert.deepEqual(refreshed.view().coaching,{});assert.equal(refreshed.state.posts.length,0);assert.equal(refreshed.answers[5].goals,'Saved customer goal');
 });
 await test('continuous meeting keeps answers, check-ins and facts across picker, tab and prospect refresh without saving',async()=>{
  const h=harness();await flush();await h.select(1);h.editAnswer('goals','Two extra house pads');h.editCoach(firstCoach);h.fields.services.value='Foundation excavation';h.form.oninput();
  await h.select(2);assert.equal(h.answer('goals').value,'');assert.deepEqual(h.view().coaching,{});h.editAnswer('goals','More patios');h.editCoach(secondCoach);
  await h.select(1);assert.equal(h.answer('goals').value,'Two extra house pads');assert.deepEqual(h.view().coaching,firstCoach);assert.equal(h.fields.services.value,'Foundation excavation');
  h.context.location.hash='#customers';h.handlers.hashchange();h.context.location.hash='#sales-call';h.handlers.hashchange();await until(()=>h.answer('goals')?.value==='Two extra house pads','Tab return must restore memory');
  await h.$('#sales-prospects-refresh').onclick();assert.equal(h.answer('goals').value,'Two extra house pads');assert.deepEqual(h.view().coaching,firstCoach);assert.equal(h.state.posts.length,0);assert.equal(h.draft(1),null);
 });
 await test('Save meeting stores answers and check-ins once, then updates the same numbered meeting',async()=>{
  const h=harness();await flush();await h.select(1);h.editAnswer('goals','Two profitable house pads');h.editCoach(firstCoach);
  assert.equal(await h.$('#sales-meeting-save').onclick(),true);assert.equal(h.state.posts.length,1);assert.equal(h.state.posts[0].path,'/api/leads/1/sales-call/meetings');assert.equal(h.answers[1].goals,'Two profitable house pads');assert.deepEqual(h.coaching[1],firstCoach);assert.equal(h.meetings[1].length,1);assert.match(h.$('#sales-meeting-state').textContent,/Meeting 1 saved/);
  const id=h.state.posts[0].payload.meeting_id;assert(id);assert.equal(await h.submit(),true);assert.equal(h.state.posts.length,1,'Unchanged repeated save must not create a meeting or new request');
  h.editAnswer('goals','Three profitable house pads');assert.equal(await h.submit(),true);assert.equal(h.state.posts[1].payload.meeting_id,id);assert.equal(h.meetings[1].length,1);assert.equal(h.answers[1].goals,'Three profitable house pads');
  await h.$('#sales-new-meeting').onclick();assert.equal(h.answer('goals').value,'');assert.deepEqual(h.view().coaching,{});h.editAnswer('goals','Second meeting goal');await h.submit();assert.notEqual(h.state.posts[2].payload.meeting_id,id);assert.equal(h.meetings[1].length,2);assert.match(h.$('#sales-meeting-state').textContent,/Meeting 2 saved/);
 });
 await test('failed and conflicted saves keep all meeting entries in memory and block outbound save hooks',async()=>{
  const h=harness();await flush();await h.select(1);h.editAnswer('goals','Unsaved goal');h.editCoach(firstCoach);h.state.failure=Error('Save failed');assert.equal(await h.context.window.BMTSalesCall.saveMeeting(1),false);assert.equal(h.answer('goals').value,'Unsaved goal');assert.deepEqual(h.view().coaching,firstCoach);assert.match(h.$('#sales-meeting-state').textContent,/not saved/i);
  await h.select(2);await h.select(1);assert.equal(h.answer('goals').value,'Unsaved goal');h.state.failure=null;h.rev[1]++;assert.equal(await h.submit(),false);assert.equal(h.answer('goals').value,'Unsaved goal');const attempts=h.state.posts.length;assert.equal(await h.submit(),false);assert.equal(h.state.posts.length,attempts,'Conflict must not silently overwrite a newer saved call');
  assert.equal(await h.context.window.BMTSalesCall.saveMeeting(2),false);assert.equal(h.state.posts.length,attempts);assert.deepEqual(h.coaching[1],firstCoach);
 });
 await test('explicit Open saved answers replaces the working view only when requested',async()=>{
  const h=harness();await flush();await h.select(5);assert.equal(h.answer('goals').value,'');h.editAnswer('goals','Current unsaved goal');await h.$('#sales-answers-reload').onclick();assert.equal(h.answer('goals').value,'Saved customer goal');assert.equal(h.state.posts.length,0);
  await h.$('#sales-new-meeting').onclick();assert.equal(h.answer('goals').value,'');assert.deepEqual(h.view().coaching,{});assert.equal(h.fields.services.value,'Customer service');assert.equal(h.state.posts.length,0);
 });
 await test('presentation and rehearsal launch preserve the working meeting without finalizing it',async()=>{
  const h=harness();await flush();await h.select(1);h.editAnswer('goals','More grading');h.editCoach(firstCoach);const link=h.$('#sales-ryan-launch a');assert.match(link.href,/lead_id=1&fresh=1$/);assert.match(link.textContent,/Fernando/);
  link.onclick({preventDefault(){},currentTarget:link});assert.equal(h.state.popups[0].location.href,link.href);assert.equal(h.state.popups[0].target,'_blank');assert.equal(h.state.posts.length,0);
  await h.$('#sales-presentation-open').onclick({preventDefault(){}});assert.equal(h.state.posts.length,0);assert.equal(h.state.popups[1].location.href,'/sales-presentation/1');assert.equal(h.answer('goals').value,'More grading');
  h.state.blockPopup=true;link.onclick({preventDefault(){},currentTarget:link});assert.match(h.$('#sales-prospect-error').textContent,/Allow pop-ups/);
  await h.select(100);assert.match(link.href,/scenario=concrete&fresh=1$/);assert.match(link.textContent,/Ryan · Cedar Ridge Concrete/);await h.select('');assert.equal(h.$('#sales-ryan-launch').hidden,true);
 });
 await test('web presentation receives only current display answers from its trusted opener without saving',async()=>{
  const h=harness();await flush();await h.select(1);
  h.editAnswer('ideal_jobs','Residential grading');h.editAnswer('service_area','Raleigh');h.editAnswer('project_value','12–25k');h.editAnswer('capacity','Two more jobs');h.editAnswer('concerns','PRIVATE DISCOVERY CONCERN');h.editCoach(firstCoach);
  await h.$('#sales-presentation-open').onclick({preventDefault(){}});const popup=h.state.popups[0];
  assert.equal(popup.location.href,'/sales-presentation/1');assert.equal(h.state.posts.length,0);assert.equal(h.state.presentationSaves||0,0);
  const ready={origin:'https://crm.example',source:popup,data:{type:'bmt-presentation-ready'}};
  h.handlers.message({...ready,origin:'https://untrusted.example'});h.handlers.message({...ready,source:{}});h.handlers.message({...ready,data:{type:'unrelated'}});assert.equal(popup.messages.length,0);
  await h.select(2);h.handlers.message(ready);assert.equal(popup.messages.length,1);
  assert.deepEqual(popup.messages[0],{origin:'https://crm.example',data:{type:'bmt-presentation-context',leadId:1,trade:'Excavation',service:'Residential grading',area:'Raleigh',low:'12000',high:'25000',count:'2',contribution:'',adSpend:'900'}});
  assert(!JSON.stringify(popup.messages).includes('PRIVATE'));assert.equal(h.state.posts.length,0);
 });
 await test('About Us refresh prepares current campaign answers and warmth without saving or exposing private notes',async()=>{
  const h=harness({runMode:null});await flush();await h.select(1);
  h.editAnswer('ideal_jobs','Foundation excavation');h.editAnswer('service_area','Raleigh and Cary');h.editAnswer('project_value','$15,000');h.editAnswer('capacity','Two jobs');h.editAnswer('lead_quality','Location, scope and realistic budget');h.editAnswer('concerns','PRIVATE concern');h.editCoach({questions:{warmth:1,concerns:['trust'],notes:'PRIVATE coaching note'}});
  assert.equal(h.$('#sales-meeting-refresh').disabled,false);assert.match(h.$('#sales-meeting-refresh-state').textContent,/After the questions/);
  assert.equal(h.$('#sales-meeting-refresh').onclick(),true);assert.equal(h.state.meetingRefreshes,1);assert.equal(h.state.refreshedGuidance.coaching.questions.warmth,1);
  const prepared=h.context.window.BMTSalesCall.presentationContext();assert.equal(prepared.service,'Foundation excavation');assert(!Object.hasOwn(prepared,'inquiry'));assert(!Object.hasOwn(prepared,'capacity'));assert(!JSON.stringify(prepared).includes('PRIVATE'));assert.equal(h.state.posts.length,0);assert.equal(h.state.presentationSaves||0,0);assert.match(h.$('#sales-meeting-refresh-state').textContent,/ready/);
  await h.$('#sales-presentation-open').onclick({preventDefault(){}});assert.equal(h.state.meetingRefreshes,1,'Opening an already prepared campaign does not refresh again');const popup=h.state.popups[0];h.handlers.message({origin:'https://crm.example',source:popup,data:{type:'bmt-presentation-ready'}});assert.equal(popup.messages[0].data.service,'Foundation excavation');
  h.editCoach({questions:{warmth:3,notes:'Private later update'}});h.editAnswer('concerns','Later private objection');assert.match(h.$('#sales-meeting-refresh-state').textContent,/ready/,'Private follow-up changes do not stale the client campaign');
  h.editAnswer('ideal_jobs','House pads');assert.match(h.$('#sales-meeting-refresh-state').textContent,/Campaign answers changed/);assert.equal(popup.messages.length,1,'An edit never leaks into an already shared page before preparation');
  h.$('#sales-meeting-refresh').onclick();assert.equal(h.state.meetingRefreshes,2);assert.equal(popup.messages.length,2);assert.equal(popup.messages[1].data.service,'House pads');assert.equal(h.state.posts.length,0);assert.equal(h.meetings[1].length,0);
 });
 await test('opening stale or unprepared campaigns refreshes read-only and never sends another prospect into an old window',async()=>{
  const h=harness();await flush();await h.select(1);h.editAnswer('ideal_jobs','Patios');
  await h.$('#sales-presentation-open').onclick({preventDefault(){}});const popup=h.state.popups[0];assert.equal(h.state.meetingRefreshes,1);h.handlers.message({origin:'https://crm.example',source:popup,data:{type:'bmt-presentation-ready'}});
  h.editAnswer('ideal_jobs','Retaining walls');await h.$('#sales-presentation-open').onclick({preventDefault(){}});assert.equal(h.state.meetingRefreshes,2);assert.equal(h.context.window.BMTSalesCall.presentationContext().service,'Retaining walls');
  const oldMessages=popup.messages.length;await h.select(2);h.editAnswer('ideal_jobs','Pavers');h.$('#sales-meeting-refresh').onclick();assert.equal(popup.messages.length,oldMessages);assert.equal(h.context.window.BMTSalesCall.presentationContext().leadId,2);
  await h.select(1);assert.equal(h.context.window.BMTSalesCall.presentationContext().service,'Retaining walls');await h.$('#sales-new-meeting').onclick();assert.equal(h.context.window.BMTSalesCall.presentationContext(),null);assert.match(h.$('#sales-meeting-refresh-state').textContent,/After the questions/);assert.equal(h.state.posts.length,0);
  await h.select('');assert.equal(h.$('#sales-meeting-refresh').disabled,true);assert.equal(h.$('#sales-meeting-refresh').onclick(),false);assert.equal(h.context.window.BMTSalesCall.presentationContext(),null);
 });
 await test('the spoken close uses total marketing cost and clears stale values across meetings',async()=>{
  const h=harness();await flush();await h.select(1);h.context.window.BMTCampaign=require('../crm_static/campaign_plan.js');h.editAnswer('project_value','8 to 20 grand');
  assert.equal(h.$('#sales-meeting-refresh').onclick(),true);
  assert.equal(h.context.window.BMTSalesCall.presentationContext().low,'8000');assert.equal(h.context.window.BMTSalesCall.presentationContext().high,'20000');assert(!Object.hasOwn(h.context.window.BMTSalesCall.presentationContext(),'job_value'));
  const script=h.$('#sales-close-value-script').textContent;assert.match(script,/\$4,500/);assert.match(script,/\$16,000–\$40,000/);assert.match(script,/3\.6×–8\.9×/);assert.match(h.$('#sales-contribution-script').textContent,/after completing those jobs/);
  assert.equal(h.state.posts.length,0);assert.equal(h.meetings[1].length,0);
  h.editAnswer('project_value','');h.$('#sales-meeting-refresh').onclick();assert.doesNotMatch(h.$('#sales-close-value-script').textContent,/16,000|3\.6×/);
  h.editAnswer('project_value','8 to 20 grand');h.$('#sales-meeting-refresh').onclick();await h.select(2);assert.doesNotMatch(h.$('#sales-close-value-script').textContent,/16,000|3\.6×/);assert.equal(h.state.posts.length,0);
 });
 await test('opening moves from current company research into the tailored discovery transition once',async()=>{
  const h=harness();await flush();await h.select(1);
  const transition='That gives me the basics. I’d like to hear it from you, though. Let’s talk about where you want to take the business and which jobs you’d like more of.';
  assert(h.text().endsWith(transition));assert.equal(h.text().split(transition).length-1,1);
  assert(h.text().includes('Correct me if I’ve got any of that wrong.'));assert(h.text().indexOf('Correct me if I’ve got any of that wrong.')<h.text().indexOf(transition));
  assert.doesNotMatch(h.text(),/blowing smoke|Because when I give you our guarantee/);
  await h.select(2);assert.match(h.text(),/you do Pavers around Mesa/);
  assert(h.text().endsWith(transition));assert.equal(h.text().split(transition).length-1,1);assert.equal(h.state.posts.length,0);
 });
 await test('Save company facts leaves meeting answers out of the research-only write',async()=>{
  const h=harness();await flush();await h.select(1);h.editAnswer('goals','Current meeting goal');h.editCoach(firstCoach);h.fields.services.value='Site grading';h.form.oninput();assert.equal(await h.form.onsubmit({preventDefault(){}}),true);
  assert.equal(h.state.posts.length,1);assert.equal(h.state.posts[0].path,'/api/leads/1/sales-call');assert(!Object.hasOwn(h.state.posts[0].payload,'answers'));assert(!Object.hasOwn(h.state.posts[0].payload,'coaching'));assert.equal(h.meetings[1].length,0);assert.equal(h.answer('goals').value,'Current meeting goal');assert.deepEqual(h.view().coaching,firstCoach);
  await h.submit();assert.equal(h.answers[1].goals,'Current meeting goal');assert.equal(h.meetings[1].length,1);
 });
 await test('an in-flight final save includes subsequent edits and shares a stable meeting id',async()=>{
  const h=harness();await flush();await h.select(1);const gate=deferred();let claimed=false;h.state.beforePost=()=>{claimed=true;return gate.promise;};h.editAnswer('goals','First answer');h.editCoach(firstCoach);const saved=h.submit();await until(()=>claimed,'Meeting save should start');h.editAnswer('goals','Latest answer');h.editCoach(secondCoach);gate.resolve();assert.equal(await saved,true);assert.equal(h.answers[1].goals,'Latest answer');assert.deepEqual(h.coaching[1],secondCoach);assert.equal(h.state.posts.length,2);assert.equal(h.state.posts[0].payload.meeting_id,h.state.posts[1].payload.meeting_id);assert.equal(h.meetings[1].length,1);
 });
 await test('optional coach absence and canonical answer allowlist remain supported',async()=>{
  const h=harness({withCoach:false});await flush();await h.select(1);assert.match(h.text(),/Hey Fernando/);assert.match(h.text(),/you do Excavation around Phoenix/);assert.match(h.text(),/go through the costs/);h.editAnswer('goals','More septic projects');assert.equal(await h.submit(),true);assert.equal(h.answers[1].goals,'More septic projects');
  const c=harness();await flush();await c.select(1);assert.equal(c.state.coach.read().discoveryInWorksheet,true);assert.equal(c.state.coach.onAnswer('goals','More grading'),true);assert.equal(c.state.coach.onAnswer('invented_key','Do not save'),false);await c.submit();assert.equal(c.answers[1].goals,'More grading');assert(!Object.hasOwn(c.answers[1],'invented_key'));
 });
 console.log('PASS:',passed,'sales-call UI checks');
})().catch(error=>{console.error(error);process.exitCode=1;});
