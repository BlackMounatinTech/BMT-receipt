'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const coach = require('../crm_static/sales_coach.js');
let passed = 0;
function test(name, run) { run(); passed++; console.log('PASS:', name); }
function deepFreeze(value) { if (value && typeof value === 'object') { Object.freeze(value); for (const child of Object.values(value)) deepFreeze(child); } return value; }
const facts = {ideal_jobs:'septic installations and house pads', goals:'Add a second crew over six months', capacity:'Two extra jobs each month', project_value:'$15,000–$30,000', service_area:'Within 40 miles of Bowie', current_leads:'Referrals', ad_history:'Tried boosted posts', lead_quality:'Correct area, project and budget', follow_up:'Owner returns calls the same day', materials:'Project photos and reviews available', declined_work:'No out-of-area small repairs', decision:'Owner only', fit:'Value discussed'};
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
test('blank discovery starts with three normal business questions about the missing facts', () => {
 const result = coach.suggest({stage:'questions'});
 assert.deepEqual(result.questions.map(q => q.key), ['ideal_jobs','goals','capacity']);
 assert.equal(result.readiness, 'Discovery incomplete');
 assert.equal(result.stopClose, true);
 for (const q of result.questions) { assert(q.prompt); assert(q.why); }
});
test('a warmth 3 does not override unresolved budget', () => {
 const result = coach.suggest({stage:'close', answers:facts, coaching:{...warm, presentation:{warmth:3, discussed:true, concerns:['budget'], notes:'Need to compare costs'}}});
 assert.equal(result.stopClose, true);
 assert.equal(result.questions[0].key, 'budget_margin');
 assert.equal(result.readiness, 'Concerns unresolved');
 assert(!result.questions.some(q => q.key === 'next_step'));
 assert.equal(result.concerns[0].notes, 'Presentation: Need to compare costs');
});
test('canonical discovery links its answer field while concern clarifiers never overwrite facts', () => {
 const discovery = coach.suggest({stage:'questions'});
 assert.deepEqual(discovery.questions.map(q => q.answerKey), ['ideal_jobs','goals','capacity']);
 const clarification = coach.suggest({stage:'close', answers:{...facts, budget:'$3,000 management fee plus ad spend'}, coaching:{...warm, questions:{concerns:['budget','lead_quality','capacity']}}});
 assert.deepEqual(clarification.questions.map(q => q.key), ['lead_quality','budget_margin']);
 assert.deepEqual(clarification.concerns.map(c => c.kind), ['lead_quality','budget','capacity']);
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
 const expected = {1:{key:'warmth_clarification',stop:true}, 2:{key:'next_step',stop:false}, 3:{key:'next_step',stop:false}};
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
 assert.equal(unresolved.questions[0].key, 'budget_margin'); assert.equal(unresolved.stopClose, true);
 assert(!unresolved.questions.some(q => q.key === 'next_step'));
 for (const position of ['no','not_now']) {
  const result = coach.suggest({stage:'close', answers:facts, coaching:{...coaching, close:{warmth:3, discussed:true, position}}});
  assert.deepEqual(result.questions.map(q => q.key), ['follow_up_permission']);
  assert.equal(result.stopClose, true);
 }
});
test('blank optional warmth or discussed fields do not add a clarification gate', () => {
 for (const coaching of [{}, {objections:{warmth:null, discussed:true}}, {objections:{warmth:3, discussed:false}}]) {
  const result = coach.suggest({stage:'close', answers:facts, coaching});
  assert.equal(result.stopClose, false);
  assert.equal(result.questions[0].prompt, coach.FINAL_FIT);
  assert(!result.questions.some(q => ['warmth_clarification','objections'].includes(q.key)));
  assert.equal(Object.hasOwn(result,'status'),false);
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
test('discussion starts with one operational question and advances without asking for presentation approval', () => {
 const first = coach.suggest({stage:'objections', answers:{...facts, fit:''}, coaching:{presentation:{warmth:3, discussed:true}}});
 assert.equal(first.questions[0].prompt, coach.FIRST_FIT);
 assert.equal(first.questions[0].answerKey, 'fit');
 assert.deepEqual(first.questions.map(q => q.key), ['fit']);
 const answered = coach.suggest({stage:'objections', answers:{...facts, fit:'Asked how the enquiries will reach us'}});
 assert.deepEqual(answered.questions.map(q => q.key), ['concerns']);
 assert.equal(answered.questions[0].answerKey, 'concerns');
 assert.doesNotMatch([...first.questions,...answered.questions].map(q=>q.prompt).join('\n'), /how does.*sound|do you think.*good|approve/i);
 const complete = coach.suggest({stage:'objections', answers:{...facts, concerns:'Questions answered'}});
 assert.deepEqual(complete.questions, []);
 const final = coach.suggest({stage:'close', answers:facts, coaching:warm});
 assert.equal(final.questions[0].prompt, coach.FINAL_FIT);
 assert.equal(final.questions[0].answerKey, 'next_step');
});
test('generic objections links canonically while permission and warmth prompts stay separate', () => {
 const unclear = coach.suggest({stage:'close', answers:{...facts, concerns:'Discussed'}, coaching:{close:{position:'considering'}}});
 assert.equal(unclear.questions[0].key, 'objections');
 assert.equal(unclear.questions[0].answerKey, 'objections');
 for (const input of [{stage:'close', answers:facts, coaching:{presentation:{warmth:1, discussed:true}}}, {stage:'close', coaching:{close:{position:'no'}}}]) {
  for (const q of coach.suggest(input).questions) assert.equal(Object.hasOwn(q, 'answerKey'), false);
 }
});
test('actual job context is used without inventing prices, results or quotes', () => {
 const result = coach.suggest({stage:'objections', answers:facts, coaching:{questions:{concerns:['lead_quality','capacity']}}});
 assert.match(result.questions[0].prompt, /septic installations and house pads/);
 assert.match(result.questions[1].prompt, /Two extra jobs each month/);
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

test('recorded adaptive discovery answers suppress the same question in this and later stages', () => {
 const coaching = {questions:{responses:{q_ideal_jobs_abc:{prompt:'Original ideal-work question',answer:'Retaining walls'},q_goals_def:{prompt:'Original goal question',answer:'Add a crew'},q_capacity_xyz:{prompt:'Original capacity question',answer:'Two projects'}}}};
 for (const stage of ['questions','presentation','close']) {
  const result = coach.suggest({stage, coaching});
  assert(!result.questions.some(q => ['ideal_jobs','goals','capacity'].includes(q.key)));
  if (stage === 'questions') {
   assert.equal(result.questions[0].key, 'project_value');
   assert.match(result.questions[0].prompt, /Retaining walls/);
  } else if (stage === 'presentation') assert.deepEqual(result.questions, []);
  else assert.deepEqual(result.questions.map(q => q.key), ['next_step']);
 }
 assert.equal(coach.suggest({stage:'questions', coaching:{questions:{responses:{q_ideal_jobs_abc:{prompt:'Question',answer:'  '}}}}}).questions[0].key,'ideal_jobs');
});
test('an answered nonfinancial concern gets one contextual clarification, not its original prompt across stages', () => {
 const coaching = {...warm, questions:{concerns:['trust'],responses:{q_trust_abc:{prompt:'Original evidence question',answer:'I want to see the reporting process'}}}};
 for (const stage of ['questions','presentation','objections','close']) {
  const result = coach.suggest({stage, answers:facts, coaching});
  assert.equal(result.questions[0].key,'trust_clarification');
  assert.match(result.questions[0].prompt,/I want to see the reporting process/);
  assert.notEqual(result.questions[0].prompt,'Original evidence question');
  assert.equal(result.stopClose,true);
  assert.equal(result.concerns[0].kind,'trust');
 }
 coaching.close={responses:{q_trust_clarification_abc:{prompt:'Follow-up',answer:'Still need an example report'}}};
 const result=coach.suggest({stage:'close',answers:facts,coaching});
 assert(!result.questions.some(q=>q.key==='trust'||q.key==='trust_clarification'));
 assert.equal(result.stopClose,true);assert.equal(result.concerns[0].kind,'trust');
 assert.match(result.focus,/mark them answered only if confirmed/);
});
test('fully resolved topics do not reappear as generic fit or lead-quality questions', () => {
 const coaching={questions:{concerns:['fit','lead_quality'],resolved:['fit','lead_quality']}};
 for (const stage of ['questions','presentation','objections']) {
  const result=coach.suggest({stage,answers:{...facts,fit:'',lead_quality:''},coaching});
  assert(!result.questions.some(q=>q.key==='fit'||q.key==='lead_quality'));
  assert.deepEqual(result.concerns,[]);
 }
 const reopened=coach.suggest({stage:'close',answers:facts,coaching:{...warm,...coaching,objections:{...warm.objections,concerns:['fit'],resolved:[]}}});
 assert.equal(reopened.questions[0].key,'fit');assert.equal(reopened.stopClose,true);
});
test('answered next-step questions are not repeated and ambiguous answers never become consent', () => {
 for (const answers of [{...facts,next_step:'I need to think about it'},facts]) {
  const coaching=answers.next_step?warm:{...warm,close:{responses:{q_next_step_abc:{prompt:coach.FINAL_FIT,answer:'Maybe; send information'}}}};
  const result=coach.suggest({stage:'close',answers,coaching});
  assert.equal(result.questions.length,0);assert.equal(result.stopClose,true);
  assert.equal(result.readiness,'Answer recorded');assert.match(result.focus,/without repeating|without assuming/);
 }
 const open=coach.suggest({stage:'close',answers:{...facts,fit:''},coaching:{...warm,close:{position:'open'}}});
 assert(!open.questions.some(q=>q.prompt===coach.FIRST_FIT));
 assert.equal(open.questions[0].key,'next_step');assert.equal(open.questions[0].prompt,coach.FINAL_FIT);assert.equal(open.stopClose,false);
 assert.equal(Object.hasOwn(open,'payment'),false);assert.equal(Object.hasOwn(open,'status'),false);
});
test('answered permission and low-warmth clarifications do not repeat or relax safeguards', () => {
 const declined=coach.suggest({stage:'close',coaching:{close:{position:'no',responses:{q_follow_up_permission_abc:{prompt:'Follow up?',answer:'No follow up'}}}}});
 assert.equal(declined.questions.length,0);assert.equal(declined.stopClose,true);
 const coaching={objections:{warmth:1,discussed:true,responses:{q_warmth_clarification_abc:{prompt:'What needs clarity?',answer:'The qualification process'}}}};
 const clarify=coach.suggest({stage:'close',answers:facts,coaching});
 assert.equal(clarify.questions[0].key,'warmth_follow_up');assert.match(clarify.questions[0].prompt,/qualification process/);assert.equal(clarify.stopClose,true);
});
test('leaving all five check-ins blank adds no extra question after the business answers are recorded', () => {
 const blank=Object.fromEntries(coach.STAGES.map(stage=>[stage,{warmth:null,discussed:false,concerns:[],resolved:[],notes:'',responses:{}}]));
 const result=coach.suggest({stage:'close',answers:{...facts,concerns:'No further questions',objections:'Discussed',next_step:'Send me the details to review'},coaching:blank});
 assert.equal(result.questions.length,0);assert.equal(result.readiness,'Answer recorded');
 assert.doesNotMatch(result.focus,/rate|check-in|current position above|complete a/i);
 assert.equal(Object.hasOwn(result,'payment'),false);assert.equal(Object.hasOwn(result,'booking'),false);
});
test('the production worksheet is the single discovery queue, including when answers are still blank', () => {
 const input = {stage:'questions', discoveryInWorksheet:true};
 const blank = coach.suggest(input);
 assert.deepEqual(blank.questions, []);
 assert.equal(blank.readiness, 'Discovery incomplete');
 const partial = coach.suggest({...input, answers:{ideal_jobs:'House pads',goals:'More consistent work'}});
 assert.deepEqual(partial.questions, []);
 const concern = coach.suggest({...input, coaching:{opening:{concerns:['budget']}}});
 assert.deepEqual(concern.questions.map(q => q.key), ['budget']);
 assert(!concern.questions.some(q => q.answerKey));
});
test('opening and presentation do not repeat the discovery worksheet even when its answers are missing', () => {
 for (const answers of [{}, {ideal_jobs:'Site preparation'}, facts]) {
  for (const stage of ['opening','presentation']) {
   const result = coach.suggest({stage, answers});
   assert.deepEqual(result.questions, []);
   assert.doesNotMatch(result.focus, /confirm the missing business facts/i);
  }
 }
 const flagged = coach.suggest({stage:'presentation', coaching:{questions:{concerns:['budget']}}});
 assert.deepEqual(flagged.questions.map(q => q.key), ['budget']);
 assert.equal(flagged.stopClose, true);
});
test('trade-specific adaptive answers satisfy the same preferred-project topic', () => {
 for (const key of ['excavation_work','landscape_work','carpentry_work','concrete_work']) {
  const coaching = {questions:{responses:{['q_'+key+'_legacy']:{prompt:'Earlier trade question',answer:'Larger site preparation jobs'}}}};
  const result = coach.suggest({stage:'questions', coaching});
  assert(!result.questions.some(q => q.key === 'ideal_jobs'));
  assert.match(result.questions.find(q => q.key === 'capacity').prompt, /Larger site preparation jobs/);
 }
});
test('close asks for a decision instead of restarting discovery or asking about ideal projects again', () => {
 for (const answers of [{}, {ideal_jobs:'House pads'}, facts]) {
  const result = coach.suggest({stage:'close', answers});
  assert.deepEqual(result.questions.map(q => q.key), ['next_step']);
  assert.equal(result.questions[0].prompt, coach.FINAL_FIT);
  assert.equal(result.stopClose, false);
 }
 const considering = coach.suggest({stage:'close', coaching:{close:{position:'considering'}}});
 assert.deepEqual(considering.questions.map(q => q.key), ['objections']);
 assert.equal(considering.stopClose, true);
 assert(!considering.questions.some(q => q.prompt === coach.FIRST_FIT));
});
test('completed worksheet gets at most one final discovery check, never the original questions', () => {
 const result = coach.suggest({stage:'questions', discoveryInWorksheet:true, answers:facts});
 assert.deepEqual(result.questions.map(q => q.key), ['discovery_confirmation']);
 const answered = coach.suggest({stage:'questions', discoveryInWorksheet:true, answers:facts, coaching:{questions:{responses:{q_discovery_confirmation_done:{prompt:result.questions[0].prompt,answer:'Nothing else'}}}}});
 assert.deepEqual(answered.questions, []);
});
test('late concerns replace generic discussion and never restart missing discovery', () => {
 for (const kind of ['lead_quality','capacity','decision']) for (const stage of ['objections','close']) {
  const result=coach.suggest({stage,coaching:{questions:{concerns:[kind]}}});
  assert.deepEqual(result.questions.map(q=>q.key),[kind]);
  assert(result.questions.every(q=>!q.answerKey));
  assert.doesNotMatch(result.questions[0].prompt,/how much additional work|how many additional projects|who else.*involved|what.*service area|before deciding whether the job is worth/i);
  assert.equal(result.stopClose,true);
 }
});
test('actual concern notes drive a bounded clarification and unresolved topics stay queued', () => {
 const coaching={presentation:{concerns:['budget','trust','timing'],notes:'I cannot tell what the management fee covers'}};
 const initial=coach.suggest({stage:'objections',answers:facts,coaching});
 assert.equal(initial.questions.length,2);assert.equal(initial.concerns.length,3);
 assert.equal(initial.questions[0].key,'budget_margin');
 assert.match(initial.questions[0].why,/cannot tell what the management fee covers/);
 assert(!initial.questions.some(q=>q.prompt===coach.FIRST_FIT||q.key==='concerns'));
 coaching.objections={responses:{q_budget_margin_saved:{prompt:initial.questions[0].prompt,answer:'About $5,000 left after project costs'}}};
 const followup=coach.suggest({stage:'close',answers:facts,coaching});
 assert.equal(followup.questions[0].key,'budget_scenario');
 assert.match(followup.questions[0].prompt,/\$5,000 left after project costs/);
 assert.equal(followup.stopClose,true);
 coaching.presentation.resolved=['budget','trust'];
 const remaining=coach.suggest({stage:'close',answers:facts,coaching});
 assert.deepEqual(remaining.questions.map(q=>q.key),['timing']);
 assert.deepEqual(remaining.concerns.map(c=>c.kind),['timing']);
});
test('an open position gives one start invitation and an answer still never becomes consent', () => {
 const input={stage:'close',answers:facts,coaching:{close:{position:'open',warmth:3}}};
 const invitation=coach.suggest(input);
 assert.deepEqual(invitation.questions.map(q=>q.key),['next_step']);
 const answered=coach.suggest({...input,answers:{...facts,next_step:'Send the contract so I can review it'}});
 assert.deepEqual(answered.questions,[]);assert.equal(answered.stopClose,true);
 assert.equal(answered.readiness,'Answer recorded');
 assert.doesNotMatch(JSON.stringify(invitation),/next_step_details|agree on before deciding/);
 for(const forbidden of ['sale','payment','booking','status','consent'])assert.equal(Object.hasOwn(answered,forbidden),false);
});
test('meeting questions lead the discussion and recorded uncertainty gets a short clarification',()=>{
 const first=coach.suggest({stage:'objections',answers:{...facts,fit:''}});
 assert.equal(first.questions[0].prompt,'What questions do you have about the meeting overall?');
 const unsure=coach.suggest({stage:'objections',answers:{...facts,fit:'I am not sure about the numbers yet'}});
 assert.deepEqual(unsure.questions.map(q=>q.key),['concerns']);
 assert.equal(unsure.questions[0].prompt,'What are you still unsure about?');
 const flagged=coach.suggest({stage:'close',answers:facts,coaching:{presentation:{concerns:['trust'],responses:{q_trust_saved:{prompt:'What needs checking?',answer:'I am not sure'}}}}});
 assert.match(flagged.questions[0].prompt,/What are you still unsure about\?/);assert.equal(flagged.stopClose,true);
});
test('the cost discussion progresses from their margin to illustrative net economics and capacity assumptions',()=>{
 const coaching={objections:{concerns:['budget'],notes:'The cost feels high',responses:{}}};
 const input={stage:'close',answers:facts,coaching};
 const margin=coach.suggest(input);assert.deepEqual(margin.questions.map(q=>q.key),['budget_margin']);
 assert.match(margin.questions[0].prompt,/\$15,000–\$30,000/);assert.match(margin.questions[0].prompt,/after the costs/);
 assert.equal(Object.hasOwn(margin.questions[0],'answerKey'),false);
 assert.match(margin.questions[0].why,/\$1,500 now and \$1,500 after six qualified leads/);
 coaching.objections.responses.q_budget_margin_saved={prompt:margin.questions[0].prompt,answer:'Roughly 30% after project costs'};
 const scenario=coach.suggest(input);assert.deepEqual(scenario.questions.map(q=>q.key),['budget_scenario']);
 assert.match(scenario.questions[0].prompt,/30%/);assert.match(scenario.questions[0].prompt,/two or three extra jobs/);
 assert.match(scenario.questions[0].prompt,/\$3,000 USD management per 30 days/);
 assert.match(scenario.questions[0].prompt,/\$1,500 for launch, then the agreed \$900–\$1,500 per 30 days/);
 assert.match(scenario.questions[0].why,/illustrations, not a prediction or revenue guarantee/);
 coaching.objections.responses.q_budget_scenario_saved={prompt:scenario.questions[0].prompt,answer:'The two-job case could be tight after the costs'};
 const assumptions=coach.suggest(input);assert.deepEqual(assumptions.questions.map(q=>q.key),['budget_assumptions']);
 assert.match(assumptions.questions[0].prompt,/two-job case could be tight/);
 assert.match(assumptions.questions[0].prompt,/Two extra jobs each month/);assert.equal(assumptions.stopClose,true);
 coaching.objections.responses.q_budget_assumptions_saved={prompt:assumptions.questions[0].prompt,answer:'I would need better margins before starting'};
 const complete=coach.suggest(input);assert.deepEqual(complete.questions,[]);assert.equal(complete.stopClose,true);
 assert.deepEqual(complete.concerns.map(c=>c.kind),['budget']);
 assert(!Object.hasOwn(complete,'payment'));assert(!Object.hasOwn(complete,'profit'));
});
test('unknown margins stay unknown and a clarification request is never used as a financial estimate',()=>{
 for(const answer of ['I don’t know','Need to understand what the ad budget covers']){
  const coaching={objections:{concerns:['budget'],responses:{q_budget_margin_saved:{prompt:'Margin?',answer}}}};
  const unsure=coach.suggest({stage:'close',answers:facts,coaching});
  assert.deepEqual(unsure.questions.map(q=>q.key),['budget_uncertainty']);assert.equal(unsure.questions[0].prompt,'What are you still unsure about?');
  assert(!unsure.questions.some(q=>q.key==='budget_scenario'));
  coaching.objections.responses.q_budget_uncertainty_saved={prompt:unsure.questions[0].prompt,answer:'The material cost changes from job to job'};
  const clarify=coach.suggest({stage:'close',answers:facts,coaching});
  assert.deepEqual(clarify.questions.map(q=>q.key),['budget_assumptions']);
  assert.match(clarify.questions[0].prompt,/material cost changes/);assert.match(clarify.questions[0].prompt,/before using a job-cost or margin estimate/);
  assert.equal(clarify.stopClose,true);
 }
});
test('legacy cost questions remain context rather than being relabelled as a new margin estimate',()=>{
 const input=deepFreeze({stage:'close',answers:facts,coaching:{questions:{concerns:['budget'],responses:{q_budget_old:{prompt:'Old cost question',answer:'Please explain the management fee'}}}}});
 const before=JSON.stringify(input),result=coach.suggest(input);
 assert.deepEqual(result.questions.map(q=>q.key),['budget_margin']);assert.match(result.questions[0].why,/Please explain the management fee/);
 assert.equal(JSON.stringify(input),before);
 const declined=coach.suggest({...input,coaching:{...input.coaching,close:{position:'no'}}});
 assert.deepEqual(declined.questions.map(q=>q.key),['follow_up_permission']);assert.equal(declined.stopClose,true);
});
console.log('PASS:', passed, 'sales coach checks');
