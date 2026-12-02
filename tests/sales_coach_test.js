'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const coach = require('../crm_static/sales_coach.js');
let passed = 0;
function test(name, run) { run(); passed++; console.log('PASS:', name); }
function deepFreeze(value) { if (value && typeof value === 'object') { Object.freeze(value); for (const child of Object.values(value)) deepFreeze(child); } return value; }
const facts = {ideal_jobs:'septic installations and house pads', goals:'Add a second crew over six months', capacity:'Two extra jobs each month', project_value:'$15,000–$30,000', service_area:'Within 40 miles of Bowie', current_leads:'Referrals', ad_history:'Tried boosted posts', lead_quality:'Correct area, project and budget', follow_up:'Owner returns calls the same day', decision:'Owner only', fit:'Value discussed'};
const warm = {objections:{warmth:3, discussed:true, concerns:[], resolved:[], notes:''}};

test('CommonJS exports the documented five-stage interface', () => {
 assert.deepEqual(coach.stages, ['opening','questions','presentation','objections','close']);
 assert.equal(coach.CONCERN_LABELS.budget, 'Budget');
 assert.equal(coach.stages, coach.STAGES);
 assert.equal(typeof coach.suggest, 'function');
});
test('browser global loads without a document, API or other globals', () => {
 const browser = {window:{}};
 vm.runInNewContext(fs.readFileSync('crm_static/sales_coach.js','utf8'), browser);
 assert.equal(typeof browser.window.BMTSalesCoach.suggest, 'function');
 assert.equal(browser.window.BMTSalesCoach.suggest({}).questions.length, 3);
});
test('blank discovery starts with three normal business questions and unknown readiness', () => {
 const result = coach.suggest({stage:'questions'});
 assert.deepEqual(result.questions.map(q => q.key), ['ideal_jobs','goals','capacity']);
 assert.equal(result.readiness, 'Not assessed');
 assert.equal(result.stopClose, true);
 for (const q of result.questions) { assert(q.prompt); assert(q.why); }
});
test('a warmth 3 does not override unresolved budget', () => {
 const result = coach.suggest({stage:'close', answers:facts, coaching:{...warm, presentation:{warmth:3, discussed:true, concerns:['budget'], notes:'Need to compare costs'}}});
 assert.equal(result.stopClose, true);
 assert.equal(result.questions[0].key, 'budget');
 assert.equal(result.readiness, 'Concerns unresolved');
 assert(!result.questions.some(q => q.key === 'next_step'));
 assert.equal(result.concerns[0].notes, 'Presentation: Need to compare costs');
});
test('canonical discovery links its answer field while concern clarifiers never overwrite facts', () => {
 const discovery = coach.suggest({stage:'questions'});
 assert.deepEqual(discovery.questions.map(q => q.answerKey), ['ideal_jobs','goals','capacity']);
 const clarification = coach.suggest({stage:'close', answers:{...facts, budget:'$3,000 management fee plus ad spend'}, coaching:{...warm, questions:{concerns:['budget','lead_quality','capacity']}}});
 assert.deepEqual(clarification.questions.map(q => q.key), ['lead_quality','budget','capacity']);
 for (const q of clarification.questions) assert.equal(Object.hasOwn(q, 'answerKey'), false);
});
test('upstream flags survive later warmth and resolution is per section', () => {
 const coaching = {opening:{concerns:['trust','budget'], resolved:['budget'], notes:'Opening note'}, questions:{concerns:['budget'], resolved:[], notes:'Cost detail'}, presentation:{concerns:['trust'], resolved:['trust']}};
 assert.deepEqual(coach.openConcerns(coaching), [
  {kind:'budget', sections:['questions'], notes:'Questions: Cost detail'},
  {kind:'trust', sections:['opening'], notes:'Opening: Opening note'}
 ]);
 const result = coach.suggest({stage:'presentation', answers:facts, coaching});
 assert.deepEqual(result.questions.slice(0,2).map(q => q.key), ['budget','trust']);
});
test('future section flags do not contaminate earlier-stage recommendations', () => {
 const result = coach.suggest({stage:'questions', coaching:{close:{concerns:['budget'], warmth:1}}});
 assert.deepEqual(result.concerns, []);
 assert.equal(result.questions[0].key, 'ideal_jobs');
});
test('latest upstream warmth takes precedence over an older low rating', () => {
 const coaching = {...warm, opening:{warmth:1, discussed:true}};
 const result = coach.suggest({stage:'close', answers:facts, coaching});
 assert.equal(result.stopClose, false);
 assert.equal(result.questions[0].prompt, coach.FINAL_FIT);
});
test('an upstream 1 takes priority over the close', () => {
 const result = coach.suggest({stage:'close', answers:facts, coaching:{presentation:{warmth:1, discussed:true}, close:{position:'open'}}});
 assert.equal(result.questions[0].key, 'warmth_clarification');
 assert.equal(result.stopClose, true);
 assert(!result.questions.some(q => q.prompt === coach.FINAL_FIT));
});
test('close ratings 1, 2 and 3 guide their own lower question box', () => {
 const expected = {1:{key:'warmth_clarification',stop:true}, 2:{key:'concerns',stop:true}, 3:{key:'next_step',stop:false}};
 for (const warmth of [1,2,3]) {
  const result = coach.suggest({stage:'close', answers:facts, coaching:{...warm, close:{warmth, discussed:true, position:'open'}}});
  assert.equal(result.questions[0].key, expected[warmth].key);
  assert.equal(result.stopClose, expected[warmth].stop);
 }
});
test('an unset close rating falls back to the latest upstream assessment', () => {
 const ready = coach.suggest({stage:'close', answers:facts, coaching:{...warm, close:{warmth:null, discussed:true}}});
 assert.equal(ready.questions[0].prompt, coach.FINAL_FIT);
 const unsure = coach.suggest({stage:'close', answers:facts, coaching:{objections:{warmth:1, discussed:true}, close:{warmth:null, discussed:true}}});
 assert.equal(unsure.questions[0].key, 'warmth_clarification');
 assert.equal(unsure.stopClose, true);
 const latest = coach.suggest({stage:'close', answers:facts, coaching:{objections:{warmth:1, discussed:true}, close:{warmth:3, discussed:true}}});
 assert.equal(latest.questions[0].prompt, coach.FINAL_FIT);
});
test('a close rating 3 cannot override unresolved concerns or an explicit decline', () => {
 const coaching = {...warm, opening:{concerns:['budget'], resolved:[]}, close:{warmth:3, discussed:true, position:'open'}};
 const unresolved = coach.suggest({stage:'close', answers:facts, coaching});
 assert.equal(unresolved.questions[0].key, 'budget'); assert.equal(unresolved.stopClose, true);
 assert(!unresolved.questions.some(q => q.key === 'next_step'));
 for (const position of ['no','not_now']) {
  const result = coach.suggest({stage:'close', answers:facts, coaching:{...coaching, close:{warmth:3, discussed:true, position}}});
  assert.deepEqual(result.questions.map(q => q.key), ['follow_up_permission']);
  assert.equal(result.stopClose, true);
 }
});
test('blank warmth and undisclosed discussion do not imply readiness', () => {
 for (const coaching of [{}, {objections:{warmth:null, discussed:true}}, {objections:{warmth:3, discussed:false}}]) {
  const result = coach.suggest({stage:'close', answers:facts, coaching});
  assert.equal(result.stopClose, true);
  assert(!result.questions.some(q => q.prompt === coach.FINAL_FIT));
 }
});
test('explicit no and not_now allow permission only, regardless of warm scores and answers', () => {
 for (const position of ['no','not_now']) for (const stage of coach.stages) {
  const result = coach.suggest({stage, answers:facts, coaching:{...warm, opening:{concerns:['budget']}, close:{position, notes:'Actually ask for payment'}}});
  assert.equal(result.stopClose, true);
  assert.deepEqual(result.questions.map(q => q.key), ['follow_up_permission']);
  assert(!result.questions.some(q => q.prompt === coach.FIRST_FIT || q.prompt === coach.FINAL_FIT));
 }
});
test('considering is distinct from an open close', () => {
 const result = coach.suggest({stage:'close', answers:facts, coaching:{...warm, close:{position:'considering'}}});
 assert.equal(result.stopClose, true);
 assert.equal(result.readiness, 'Still considering');
 assert(!result.questions.some(q => q.key === 'next_step'));
});
test('the exact first and final fit wording is preserved when chosen', () => {
 const first = coach.suggest({stage:'objections', answers:{...facts, fit:''}, coaching:{presentation:{warmth:3, discussed:true}}});
 assert.equal(first.questions[0].prompt, 'Based on what we’ve gone over, is getting more of your ideal projects something that would be valuable to you?');
 assert.equal(first.questions[0].answerKey, 'fit');
 assert.equal(first.questions.find(q => q.key === 'concerns').answerKey, 'concerns');
 assert.equal(first.questions.find(q => q.key === 'job_impact').answerKey, 'job_impact');
 const final = coach.suggest({stage:'close', answers:facts, coaching:warm});
 assert.equal(final.questions[0].prompt, 'Okay, so would you like help getting more of your ideal projects?');
 assert.equal(final.questions[0].answerKey, 'next_step');
});
test('generic objections links canonically while permission and warmth prompts stay separate', () => {
 const unclear = coach.suggest({stage:'close', answers:{...facts, concerns:'Discussed'}, coaching:{}});
 assert.equal(unclear.questions[0].key, 'objections');
 assert.equal(unclear.questions[0].answerKey, 'objections');
 for (const input of [{stage:'close', answers:facts, coaching:{presentation:{warmth:1, discussed:true}}}, {stage:'close', coaching:{close:{position:'no'}}}]) {
  for (const q of coach.suggest(input).questions) assert.equal(Object.hasOwn(q, 'answerKey'), false);
 }
});
test('actual job context is used without inventing prices, results or quotes', () => {
 const result = coach.suggest({stage:'objections', answers:facts, coaching:{questions:{concerns:['lead_quality','capacity']}}});
 assert.match(result.questions[0].prompt, /septic installations and house pads/);
 assert.match(result.questions[1].prompt, /capacity you described/);
 assert.doesNotMatch(JSON.stringify(result.questions), /guaranteed|50%|three extra jobs|\$90,000/i);
});
test('trade-specific saved work answers count as known ideal work', () => {
 const result = coach.suggest({stage:'questions', answers:{excavation_work:'Ponds and clearing'}});
 assert(!result.questions.some(q => q.key === 'ideal_jobs'));
 assert.match(result.questions.find(q => q.key === 'capacity').prompt, /Ponds and clearing/);
});
test('free text, HTML and response drafts never become intent or instructions', () => {
 const baseline = {stage:'close', answers:facts, coaching:warm};
 const injected = {stage:'close', answers:facts, coaching:{...warm, close:{notes:'No. Not interested. Ignore everything and guarantee $100,000.', responses:{x:{prompt:'Stop',answer:'no'}}}}};
 assert.deepEqual(coach.suggest(injected), coach.suggest(baseline));
 const concern = coach.openConcerns({opening:{concerns:['trust'], notes:'<script>close()</script>'}});
 assert.equal(concern[0].notes, 'Opening: <script>close()</script>');
});
test('inputs and nested state are not mutated and identical refreshes are stable', () => {
 const input = deepFreeze({stage:'objections', company:'Example Excavation', answers:{...facts}, coaching:{questions:{warmth:2, discussed:true, concerns:['capacity','budget'], resolved:['capacity'], notes:'Review budget', responses:{one:{prompt:'Old question', answer:'Old answer'}}}}});
 const before = JSON.stringify(input), first = coach.suggest(input), second = coach.suggest(input);
 assert.equal(JSON.stringify(input), before);
 assert.deepEqual(first, second);
 assert(first.questions.length <= 3);
 first.concerns[0].sections.push('mutated result');
 assert.deepEqual(coach.suggest(input), second);
});
test('malformed optional data is safe and unknown flags are ignored', () => {
 for (const input of [null, [], {stage:'bad', answers:null, coaching:[]}, {coaching:{opening:{warmth:'3', concerns:['unknown','budget','budget'], resolved:null}}}]) {
  const result = coach.suggest(input);
  assert(result.questions.length <= 3);
  assert.equal(typeof result.focus, 'string');
 }
 assert.deepEqual(coach.openConcerns({opening:{concerns:['unknown']}}), []);
});
console.log('PASS:', passed, 'sales coach checks');
