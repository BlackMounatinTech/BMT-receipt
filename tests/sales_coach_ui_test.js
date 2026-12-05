'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const engine = require('../crm_static/sales_coach.js');
const source = fs.readFileSync('crm_static/sales_coach_ui.js', 'utf8');
const plain = value => JSON.parse(JSON.stringify(value));
let passed = 0;
function test(name, run) { run(); passed++; console.log('PASS:', name); }

class Element {
 constructor(tag = 'div') {
  this.tagName = tag.toUpperCase(); this.children = []; this.dataset = {}; this.attributes = {};
  this.value = ''; this.checked = false; this.disabled = false; this.hidden = false; this.className = ''; this.replaceCount = 0; this._text = '';
 }
 set textContent(value) { this._text = String(value); this.children = []; }
 get textContent() { return this._text + this.children.map(child => child.textContent).join(''); }
 set innerHTML(_) { throw Error('The coach must render plain text, never HTML.'); }
 append(...children) { for (const child of children) { child.parentNode = this; this.children.push(child); } }
 replaceChildren(...children) { this.children.forEach(child => { child.parentNode = null; }); this.children = []; this._text = ''; this.replaceCount++; this.append(...children); }
 setAttribute(key, value) { this.attributes[key] = String(value); }
 querySelector(selector) { return all(this).find(node => selector === 'input' ? node.tagName === 'INPUT' : selector.startsWith('#') ? node.id === selector.slice(1) : node.tagName.toLowerCase() === selector) || null; }
}
function all(root) { return root.children.flatMap(child => [child, ...all(child)]); }
function find(root, predicate) { const node = all(root).find(predicate); assert(node, 'Expected matching DOM node'); return node; }
function inputs(root) { return all(root).filter(node => node.tagName === 'TEXTAREA'); }
function activeAnswers(host) { return host.children.filter(node => node.className === 'sales-coach-answer').map(row => row.querySelector('textarea')); }
function prompt(input) { return input.parentNode.querySelector('label').textContent; }
function type(input, value) { if(input.ownerDocument)input.ownerDocument.activeElement=input;input.value = value; input.oninput(); }
function check(input, value) { if(input.ownerDocument)input.ownerDocument.activeElement=input;input.checked = value; input.onchange(); }
const facts = {ideal_jobs:'Septic installations and house pads', goals:'Add a second crew', capacity:'Two extra jobs each month', project_value:'$15,000–$30,000', service_area:'Bowie', current_leads:'Referrals', ad_history:'Boosted posts', lead_quality:'Right location and project', follow_up:'Owner calls back', decision:'Owner only', fit:'Value discussed'};

function harness(initial = {}, {omitObjectionHosts=false,omitEndHosts=false} = {}) {
 const roots = {}, controls = {}, document = {activeElement:null,createElement: tag => {const node=new Element(tag);node.ownerDocument=document;return node;}, querySelector: selector => roots[selector] || controls[selector] || null};
 for (const id of ['sales-close-tools','sales-standard-discovery','sales-standard-followup']) {
  controls['#' + id] = new Element('details'); controls['#' + id].open = id!=='sales-close-tools';
 }
 const included=stage=>!(omitEndHosts&&['objections','close'].includes(stage))&&(!omitObjectionHosts||stage!=='objections');
 for (const stage of engine.STAGES.filter(included)) roots['[data-sales-checkin="' + stage + '"]'] = new Element();
 for (const stage of engine.STAGES.filter(stage => stage !== 'opening'&&included(stage))) roots['[data-sales-guidance="' + stage + '"]'] = new Element();
 if(!omitObjectionHosts&&!omitEndHosts)roots['#sales-open-concerns'] = new Element();
 const state = {data:{leadId:1, company:'Example Excavation', status:'Call booked', customer:null, booking:{id:7}, outcomes:[], answers:{}, coaching:{}, ...plain(initial)}, changes:[], answers:[], externalCalls:0};
 const forbidden = () => { state.externalCalls++; throw Error('No API or provider action is permitted in the coach UI.'); };
 const context = {window:{BMTSalesCoach:engine, document, fetch:forbidden, api:forbidden}, fetch:forbidden, api:forbidden};
 vm.runInNewContext(source, context);
 const ui = context.window.BMTSalesCoachUI.create({document, engine, read:() => state.data,
  onChange:coaching => { state.data = {...state.data, coaching}; state.changes.push(plain(coaching)); ui.markChanged(); },
  onAnswer:(key, value) => { state.answers.push([key, value]); state.data.answers = {...state.data.answers, [key]:value}; return true; }
 });
 ui.load();
 return {state, ui, roots, controls, document, checkin:stage => roots['[data-sales-checkin="' + stage + '"]'], guide:stage => roots['[data-sales-guidance="' + stage + '"]'], queue:roots['#sales-open-concerns']};
}

test('all five sections load with an unset warmth rating and no automatic state changes', () => {
 const h = harness();
 for (const stage of engine.STAGES) {
  const radios = all(h.checkin(stage)).filter(node => node.type === 'radio');
  assert.equal(h.checkin(stage).hidden, false);
  assert.match(h.checkin(stage).textContent,/Section check-in \(optional\)/);
  assert.deepEqual(radios.map(node => node.value), ['', '1', '2', '3']);
  assert.deepEqual(radios.filter(node => node.checked).map(node => node.value), ['']);
 }
 assert.equal(h.state.changes.length, 0); assert.equal(h.state.answers.length, 0); assert.equal(h.state.externalCalls, 0);
});

test('all check-ins may stay blank while close tools remain available and answers stay savable', () => {
 for(const answers of [{},{...facts}]){
  const h=harness({answers});
  for(const stage of engine.STAGES) assert(!all(h.checkin(stage)).some(node=>node.required||Object.hasOwn(node.attributes,'required')));
  assert.match(h.checkin('opening').textContent,/leave every check-in blank/);
  assert.equal(h.controls['#sales-close-tools'].open,false);
  assert.deepEqual(plain(h.state.data.coaching),{});
  assert.equal(h.state.changes.length,0);
  if(answers.fit){
   const input=activeAnswers(h.guide('close'))[0];assert.equal(prompt(input),engine.FINAL_FIT);
   type(input,'Send information first');h.ui.refreshFrom('close');
   assert.equal(activeAnswers(h.guide('close')).length,0);
   assert.equal(h.state.data.answers.next_step,'Send information first');
   assert.equal(h.controls['#sales-close-tools'].open,false);
   for(const stage of engine.STAGES) assert.equal(h.state.data.coaching[stage]?.warmth??null,null);
  }
  assert.equal(h.state.data.status,'Call booked');assert.equal(h.state.data.customer,null);assert.deepEqual(h.state.data.outcomes,[]);
  assert.equal(h.state.externalCalls,0);
 }
});

test('unset and 1–3 ratings, discussed state and topic flags update only coaching', () => {
 const h = harness(), before = plain(h.state.data);
 const host = h.checkin('opening'), radios = all(host).filter(node => node.type === 'radio');
 for (const value of [1, 2, 3, null]) {
  const radio = radios.find(node => node.value === (value === null ? '' : String(value)));
  radios.forEach(node => { node.checked = false; }); check(radio, true);
  assert.equal(h.state.data.coaching.opening.warmth, value);
 }
 check(find(host, node => node.type === 'checkbox' && !node.dataset.coachConcern), true);
 check(find(host, node => node.dataset.coachConcern === 'budget'), true);
 assert.equal(h.state.data.coaching.opening.discussed, true);
 assert.deepEqual(plain(h.state.data.coaching.opening.concerns), ['budget']);
 check(find(host, node => node.dataset.coachConcern === 'budget'), false);
 assert.deepEqual(plain(h.state.data.coaching.opening.concerns), []);
 for (const key of ['status','customer','booking','outcomes','answers']) assert.deepEqual(plain(h.state.data[key]), before[key]);
 assert.equal(h.state.externalCalls, 0);
});

test('resolving and reopening one queued topic preserves the other topic and all section context', () => {
 const coaching = {opening:{warmth:1, discussed:true, concerns:['budget','trust'], resolved:[], notes:'Need cost detail', responses:{old:{prompt:'Original',answer:'Kept'}}}, questions:{warmth:2, discussed:true, concerns:['budget'], resolved:[], notes:'Keep both sources'}};
 const h = harness({coaching});
 check(find(h.queue, node => node.dataset.coachResolved === 'budget'), true);
 assert.deepEqual(engine.openConcerns(h.state.data.coaching).map(item => item.kind), ['trust']);
 for (const stage of ['opening','questions']) assert(h.state.data.coaching[stage].resolved.includes('budget'));
 assert.equal(h.state.data.coaching.opening.notes, coaching.opening.notes);
 assert.deepEqual(plain(h.state.data.coaching.opening.responses), coaching.opening.responses);
 check(find(h.queue, node => node.dataset.coachResolved === 'budget'), false);
 assert.deepEqual(engine.openConcerns(h.state.data.coaching).map(item => item.kind), ['budget','trust']);
 assert.equal(h.state.data.coaching.opening.warmth, 1);
 assert.equal(h.state.data.coaching.questions.notes, 'Keep both sources');
});

test('typing does not replace question or notes inputs and canonical discovery invokes its answer callback', () => {
 const h = harness(), host = h.guide('questions'), first = activeAnswers(host)[0], originalPrompt = prompt(first), replacements = host.replaceCount;
 type(first, 'Patios and retaining walls');
 assert.deepEqual(h.state.answers, [['ideal_jobs','Patios and retaining walls']]);
 assert.equal(h.state.data.answers.ideal_jobs, 'Patios and retaining walls');
 assert.equal(activeAnswers(host)[0], first); assert.equal(host.replaceCount, replacements);
 assert.equal(prompt(first), originalPrompt);
 const notes = find(h.checkin('opening'), node => node.dataset.coachNotes === 'opening');
 type(notes, 'Keep this exact draft');
 assert.equal(find(h.checkin('opening'), node => node.dataset.coachNotes === 'opening'), notes);
 assert(!activeAnswers(host).some(input=>prompt(input)===originalPrompt),'The answered question should advance after focus moves to section notes');
 assert.match(find(host,node=>node.className==='sales-coach-history').textContent,/Patios and retaining walls/);
});

test('refresh retains the original question and answer as read-only history after canonical facts change', () => {
 const h = harness(), host = h.guide('questions'), first = activeAnswers(host)[0], oldPrompt = prompt(first);
 type(first, 'Patios and retaining walls'); h.ui.refreshFrom('opening');
 const history = find(host, node => node.className === 'sales-coach-history');
 assert.match(history.textContent, /Patios and retaining walls/); assert(history.textContent.includes(oldPrompt));
 assert.equal(inputs(history).length, 0);
 assert(!activeAnswers(host).some(input => prompt(input) === oldPrompt));
 assert.equal(h.state.answers.length, 1);
});

test('the same concern key with a changed contextual prompt keeps both exact responses without relabelling', () => {
 const h = harness({answers:{...facts}, coaching:{questions:{concerns:['lead_quality'], resolved:[]}}});
 const host = h.guide('presentation'), original = activeAnswers(host)[0], oldPrompt = prompt(original);
 type(original, 'Need the acreage and access first');
 assert.equal(h.state.answers.length, 0);
 h.state.data.answers.ideal_jobs = 'Stamped concrete patios'; h.ui.markChanged();
 assert.equal(activeAnswers(host)[0], original);
 h.ui.refreshFrom('questions');
 const current = activeAnswers(host)[0]; assert.notEqual(prompt(current), oldPrompt); assert.match(prompt(current), /Stamped concrete patios/);
 const history = find(host, node => node.className === 'sales-coach-history');
 assert(history.textContent.includes(oldPrompt)); assert(history.textContent.includes('Need the acreage and access first')); assert.equal(inputs(history).length, 0);
 type(current, 'Need photos and patio measurements');
 const saved = Object.values(h.state.data.coaching.presentation.responses);
 assert.equal(saved.length, 2); assert(saved.some(value => value.prompt === oldPrompt && value.answer === 'Need the acreage and access first'));
 assert(saved.some(value => value.prompt === prompt(current) && value.answer === 'Need photos and patio measurements'));
 assert.equal(h.state.answers.length, 0);
});

test('budget clarifications never invoke canonical answer updates or overwrite the saved budget', () => {
 const h = harness({answers:{...facts, budget:'$3,000 management fee; $1,500 ad budget'}, coaching:{presentation:{concerns:['budget'], resolved:[]}}});
 const first = activeAnswers(h.guide('close'))[0];
 type(first, 'Please explain the fee and payment terms');
 assert.equal(h.state.data.answers.budget, '$3,000 management fee; $1,500 ad budget');
 assert.deepEqual(h.state.answers, []);
 assert.equal(Object.values(h.state.data.coaching.close.responses)[0].answer, 'Please explain the fee and payment terms');
});

test('explicit no and not-now positions remove active close prompts without changing CRM outcomes', () => {
 for (const position of ['no','not_now']) {
  const h = harness({answers:{...facts}, coaching:{objections:{warmth:3, discussed:true}}});
  assert.equal(prompt(activeAnswers(h.guide('close'))[0]), engine.FINAL_FIT);
  const select = find(h.checkin('close'), node => node.id === 'sales-close-position'); select.value = position; select.onchange();
  for (const stage of ['questions','presentation','objections','close']) {
   const active = activeAnswers(h.guide(stage));
   assert.equal(active.length, 1); assert.match(prompt(active[0]), /follow-up/);
   assert(!active.some(input => [engine.FIRST_FIT, engine.FINAL_FIT].includes(prompt(input))));
  }
  assert.equal(h.controls['#sales-close-tools'].open, false);
  assert.equal(h.state.data.status, 'Call booked'); assert.equal(h.state.data.customer, null); assert.deepEqual(h.state.data.outcomes, []);
  assert.equal(h.state.externalCalls, 0);
 }
});

test('position changes never open payment tools and a manual opening remains deliberate', () => {
 const h = harness({coaching:{close:{position:'no'}}});
 assert.equal(h.controls['#sales-close-tools'].open, false);
 const select = find(h.checkin('close'), node => node.id === 'sales-close-position');
 for(const value of ['open','considering','','not_now','no']){
  h.controls['#sales-close-tools'].open=true;select.value=value;select.onchange();
  assert.equal(h.controls['#sales-close-tools'].open,false,'A changed position is not payment consent');
 }
 select.value='open';select.onchange();h.controls['#sales-close-tools'].open=true;h.ui.markChanged();
 assert.equal(h.controls['#sales-close-tools'].open,true,'Preserve an operator-opened workspace while they use it');
 assert.equal(h.state.data.customer, null); assert.equal(h.state.externalCalls, 0);
});

test('refresh folds standard question sections without removing their editable facts', () => {
 const h = harness(), discovery = h.controls['#sales-standard-discovery'], followup = h.controls['#sales-standard-followup'];
 const savedFact = new Element('textarea'); savedFact.value = 'Saved base answer'; discovery.append(savedFact);
 const savedFollowup = new Element('textarea'); savedFollowup.value = 'Saved follow-up'; followup.append(savedFollowup);
 h.ui.markChanged(); assert.equal(discovery.open, true); assert.equal(followup.open, true);
 h.ui.refreshFrom('opening');
 assert.equal(discovery.open, false); assert.equal(followup.open, false);
 assert.equal(discovery.children[0], savedFact); assert.equal(savedFact.value, 'Saved base answer');
 assert.equal(followup.children[0], savedFollowup); assert.equal(savedFollowup.value, 'Saved follow-up');
 discovery.open = true;
 h.ui.refreshAll();
 assert.equal(discovery.open, false); assert.equal(discovery.children[0], savedFact);
});

test('notes, questions and answers stay literal plain text, including potential HTML payloads', () => {
 const payload = '<img src=x onerror="window.untrusted=true"> & do not close';
 const h = harness({answers:{...facts, ideal_jobs:payload}, coaching:{questions:{concerns:['lead_quality'], notes:payload}}});
 const input = activeAnswers(h.guide('presentation'))[0]; assert(prompt(input).includes(payload));
 type(input, payload);
 assert.equal(Object.values(h.state.data.coaching.presentation.responses)[0].answer, payload);
 assert(h.queue.textContent.includes(payload));
 for (const root of Object.values(h.roots)) assert(!all(root).some(node => ['IMG','SCRIPT'].includes(node.tagName)));
 assert.equal(h.state.externalCalls, 0);
});

test('the 30-response cap rejects a new answer explicitly while existing active answers remain editable', () => {
 const h = harness(), host = h.guide('questions'), first = activeAnswers(host)[0];
 type(first, 'Driveways');
 const section = h.state.data.coaching.questions;
 for (let i = 0; i < 29; i++) section.responses['old_' + i] = {prompt:'Earlier question ' + i, answer:'Earlier answer ' + i};
 assert.equal(Object.keys(section.responses).length, 30);
 type(first, 'Driveways and patios');
 assert.equal(h.state.data.answers.ideal_jobs, 'Driveways and patios');
 assert.equal(Object.keys(h.state.data.coaching.questions.responses).length, 30);
 const newAnswer = activeAnswers(host)[1], callbackCount = h.state.answers.length;
 assert.equal(newAnswer.disabled, true); assert.match(newAnswer.placeholder, /section notes/);
 type(newAnswer, 'Do not silently save a 31st response');
 assert.equal(Object.keys(h.state.data.coaching.questions.responses).length, 30);
 assert.equal(h.state.answers.length, callbackCount); assert.match(host.textContent, /Keep additional detail in the section notes/);
 assert(!Object.values(h.state.data.coaching.questions.responses).some(value => value.answer === 'Do not silently save a 31st response'));
});

test('30 responses at load disable all new fields while retaining read-only history', () => {
 const responses = Object.fromEntries(Array.from({length:30}, (_, i) => ['old_' + i, {prompt:'Question ' + i, answer:'Answer ' + i}]));
 const h = harness({coaching:{questions:{responses}}}), host = h.guide('questions');
 for (const input of activeAnswers(host)) { assert.equal(input.disabled, true); assert.match(input.placeholder, /section notes/); }
 const history = find(host, node => node.className === 'sales-coach-history');
 assert.equal(inputs(history).length, 0); assert(history.textContent.includes('Question 29')); assert(history.textContent.includes('Answer 29'));
 assert.equal(h.state.changes.length, 0);
});

test('saving response 30 immediately disables other new fields and leaves the saved field editable', () => {
 const responses = Object.fromEntries(Array.from({length:29}, (_, i) => ['old_' + i, {prompt:'Question ' + i, answer:'Answer ' + i}]));
 const h = harness({coaching:{questions:{responses}}}), host = h.guide('questions'), active = activeAnswers(host);
 assert(active.every(input => !input.disabled));
 type(active[0], 'Patios');
 assert.equal(Object.keys(h.state.data.coaching.questions.responses).length, 30);
 assert.equal(active[0].disabled, false); assert(active.slice(1).every(input => input.disabled));
 assert.equal(activeAnswers(host)[0], active[0]);
 type(active[0], 'Patios and walls');
 assert.equal(h.state.data.answers.ideal_jobs, 'Patios and walls');
 assert.equal(Object.keys(h.state.data.coaching.questions.responses).length, 30);
});

test('lead reset clears and hides all coach content, then loads a different lead without old drafts', () => {
 const h = harness(); type(activeAnswers(h.guide('questions'))[0], 'Private first-lead draft');
 check(find(h.checkin('opening'), node => node.dataset.coachConcern === 'budget'), true);
 h.state.data = null; h.ui.load();
 for (const root of Object.values(h.roots)) { assert.equal(root.hidden, true); assert.equal(root.children.length, 0); }
 h.state.data = {leadId:2, company:'Second lead', answers:{}, coaching:{}}; h.ui.load();
 assert.equal(activeAnswers(h.guide('questions'))[0].value, '');
 assert(!Object.values(h.roots).some(root => root.textContent.includes('Private first-lead draft')));
 assert.deepEqual(engine.openConcerns(h.state.data.coaching), []); assert.equal(h.state.externalCalls, 0);
});

test('the single meeting refresh advances answered and later panels without section buttons', () => {
 const h=harness(), host=h.guide('questions'), old=activeAnswers(host)[0], originalPrompt=prompt(old);
 type(old,'Concrete patios');
 for(const root of Object.values(h.roots))assert(!all(root).some(node=>node.tagName==='BUTTON'&&/^Refresh/.test(node.textContent)));
 h.ui.refreshAll();
 assert(!activeAnswers(host).some(input=>prompt(input)===originalPrompt));
 assert.match(find(host,node=>node.className==='sales-coach-history').textContent,/Concrete patios/);
 assert(!activeAnswers(h.guide('presentation')).some(input=>prompt(input)===originalPrompt));
 assert.equal(h.state.data.answers.ideal_jobs,'Concrete patios');
 assert.equal(h.controls['#sales-standard-discovery'].open,false);
 assert.equal(h.state.externalCalls,0);
});

test('a saved concern evolves on refresh and explicit resolution removes it across panels', () => {
 const h=harness({answers:{...facts},coaching:{presentation:{concerns:['budget'],resolved:[]},objections:{warmth:3,discussed:true}}});
 const host=h.guide('close'), original=activeAnswers(host)[0], originalPrompt=prompt(original);
 type(original,'Need to understand what the ad budget covers');
 h.ui.refreshAll();
 const followup=activeAnswers(host)[0];
 assert.notEqual(prompt(followup),originalPrompt);assert.equal(prompt(followup),'What are you still unsure about?');
 assert.equal(engine.openConcerns(h.state.data.coaching)[0].kind,'budget');
 type(followup,'We need an itemized breakdown');
 h.ui.refreshFrom('close');
 assert.equal(activeAnswers(host).length,1);assert.match(prompt(activeAnswers(host)[0]),/itemized breakdown/);
 type(activeAnswers(host)[0],'We need the itemized costs before making an estimate');h.ui.refreshFrom('close');
 assert.equal(activeAnswers(host).length,0);assert.match(host.textContent,/mark them answered only if confirmed/);
 const history=find(host,node=>node.className==='sales-coach-history');
 assert(history.textContent.includes(originalPrompt));assert(history.textContent.includes('We need an itemized breakdown'));
 check(find(h.queue,node=>node.dataset.coachResolved==='budget'),true);
 assert.deepEqual(engine.openConcerns(h.state.data.coaching),[]);
 for(const stage of ['presentation','objections','close']) assert(!activeAnswers(h.guide(stage)).some(input=>/cost or payment terms|ad budget covers/.test(prompt(input))));
 assert.equal(h.state.data.status,'Call booked');assert.equal(h.state.externalCalls,0);
});

test('earlier answers can be deliberately edited without relabelling the question or overwriting current facts', () => {
 const h=harness(), host=h.guide('questions'), original=activeAnswers(host)[0], originalPrompt=prompt(original);
 type(original,'Patios');h.ui.refreshFrom('questions');
 const history=find(host,node=>node.className==='sales-coach-history');
 assert.equal(inputs(history).length,0);
 find(history,node=>node.tagName==='BUTTON'&&node.textContent==='Edit recorded answer').onclick();
 const edit=inputs(history)[0];assert.equal(prompt(edit),originalPrompt);assert.equal(edit.value,'Patios');
 const responseCount=Object.keys(h.state.data.coaching.questions.responses).length;
 type(edit,'The earlier answer was patios and walkways');
 assert.equal(Object.keys(h.state.data.coaching.questions.responses).length,responseCount);
 assert(Object.values(h.state.data.coaching.questions.responses).some(item=>item.prompt===originalPrompt&&item.answer==='The earlier answer was patios and walkways'));
 assert.equal(h.state.data.answers.ideal_jobs,'Patios');assert.equal(h.state.answers.length,1);
 assert.equal(activeAnswers(host)[0].value,'');
 h.ui.load();assert(find(h.guide('questions'),node=>node.className==='sales-coach-history').textContent.includes('The earlier answer was patios and walkways'));
 assert.equal(h.state.externalCalls,0);
});

test('a detached response or history editor cannot write into another prospect after switching', () => {
 const h=harness(), first=activeAnswers(h.guide('questions'))[0];
 type(first,'First company projects');h.ui.refreshFrom('questions');
 const history=find(h.guide('questions'),node=>node.className==='sales-coach-history');
 find(history,node=>node.tagName==='BUTTON'&&node.textContent==='Edit recorded answer').onclick();
 const oldEditor=inputs(history)[0];
 h.state.data={leadId:2,company:'Second company',answers:{},coaching:{}};h.ui.load();
 const changes=h.state.changes.length,answers=h.state.answers.length;
 type(first,'Wrong company write');type(oldEditor,'Wrong history write');
 assert.equal(h.state.changes.length,changes);assert.equal(h.state.answers.length,answers);
 assert.deepEqual(plain(h.state.data.coaching),{});assert.deepEqual(h.state.data.answers,{});
 assert.equal(activeAnswers(h.guide('questions'))[0].value,'');
 assert.equal(h.state.externalCalls,0);
});

test('recording an answer refreshes later-stage questions immediately without replacing the input or caret', () => {
 const h=harness({answers:{...facts,ideal_jobs:''},coaching:{opening:{concerns:['capacity'],resolved:[]}}});
 const host=h.guide('questions'),first=activeAnswers(host).find(input=>/What types of projects/.test(prompt(input)));
 assert(first);const later=h.guide('presentation'),replacements=later.replaceCount;
 first.selectionStart=4;first.selectionEnd=4;type(first,'Concrete patios');
 assert(activeAnswers(host).includes(first));assert.equal(h.document.activeElement,first);assert.equal(first.selectionStart,4);assert.equal(first.selectionEnd,4);
 assert(later.replaceCount>replacements);assert(activeAnswers(later).some(input=>prompt(input).includes('Concrete patios')),'Later prompts must reflect the new answer without Refresh');
 assert(!activeAnswers(later).some(input=>/What types of projects/.test(prompt(input))));
 assert(activeAnswers(h.guide('close')).some(input=>prompt(input).includes('Concrete patios')));
});

test('check-in changes refresh later guides without replacing the check-in being edited', () => {
 const h=harness({answers:{...facts}}),notes=find(h.checkin('questions'),node=>node.dataset.coachNotes==='questions');
 notes.selectionStart=3;notes.selectionEnd=3;
 check(find(h.checkin('questions'),node=>node.dataset.coachConcern==='budget'),true);
 assert(activeAnswers(h.guide('presentation')).some(input=>/cost|fee|budget/.test(prompt(input))));
 type(notes,'Need the monthly cost broken down');
 assert.equal(find(h.checkin('questions'),node=>node.dataset.coachNotes==='questions'),notes);assert.equal(h.document.activeElement,notes);assert.equal(notes.selectionStart,3);
 assert(h.guide('presentation').textContent.includes('Need the monthly cost broken down'));
 assert(h.guide('close').textContent.includes('Need the monthly cost broken down'));
});

test('the production worksheet is the only discovery form and empty follow-up panels stay hidden', () => {
 const h=harness({discoveryInWorksheet:true}),standard=h.controls['#sales-standard-discovery'];
 assert.equal(h.guide('questions').hidden,true);assert.equal(h.guide('presentation').hidden,true);
 assert.equal(activeAnswers(h.guide('questions')).length,0);assert.equal(activeAnswers(h.guide('presentation')).length,0);
 const current=h.document.createElement('textarea');current.value='House pads';current.selectionStart=5;current.selectionEnd=5;standard.append(current);h.document.activeElement=current;
 h.state.data.answers.ideal_jobs=current.value;h.ui.markChanged();h.ui.refreshFrom('opening');
 assert.equal(standard.open,true,'Refreshing guidance must not collapse the primary worksheet');assert.equal(standard.children[0],current);assert.equal(current.selectionStart,5);assert.equal(current.value,'House pads');
 for(const stage of ['questions','presentation','objections','close'])assert(!activeAnswers(h.guide(stage)).some(input=>/What types of projects would|Where would you like to be six months/.test(prompt(input))));
});

test('standard worksheet edits update genuine follow-ups without hiding or replacing the standard input', () => {
 const h=harness({discoveryInWorksheet:true,answers:{...facts},coaching:{questions:{concerns:['capacity'],resolved:[]}}});
 const standard=h.controls['#sales-standard-discovery'],input=h.document.createElement('textarea');input.value='Stamped patios';input.selectionStart=7;input.selectionEnd=7;standard.append(input);h.document.activeElement=input;
 h.state.data.answers.ideal_jobs=input.value;h.ui.markChanged();
 assert.equal(standard.open,true);assert.equal(standard.children[0],input);assert.equal(h.document.activeElement,input);assert.equal(input.selectionStart,7);
 assert(activeAnswers(h.guide('presentation')).some(field=>prompt(field).includes('Stamped patios')));
 assert(!activeAnswers(h.guide('questions')).some(field=>/What types of projects/.test(prompt(field))));
});

test('end-of-call notes stay optional and collapsed while the explicit next-step position remains accessible',()=>{
 const h=harness({answers:facts});
 for(const stage of ['objections','close']){
  const details=find(h.checkin(stage),node=>node.className==='sales-coach-optional');
  assert.equal(details.open,false);
  assert(all(details).some(node=>node.dataset.coachWarmth===stage));
  assert(all(details).some(node=>node.dataset.coachNotes===stage));
 }
 const position=find(h.checkin('close'),node=>node.id==='sales-close-position');
 assert.equal(position.parentNode,h.checkin('close'));
 assert.equal(h.state.changes.length,0);assert.equal(h.state.externalCalls,0);
 const saved=harness({coaching:{close:{notes:'Partner needs to review the agreement'}}});
 assert.equal(find(saved.checkin('close'),node=>node.className==='sales-coach-optional').open,true);
});

test('a discussion answer advances to one remaining-point question without duplicating discovery or implying a sale',()=>{
 const h=harness({discoveryInWorksheet:true,answers:{...facts,fit:''}}),host=h.guide('objections');
 assert.equal(activeAnswers(host).length,1);
 const first=activeAnswers(host)[0];assert.equal(prompt(first),engine.FIRST_FIT);
 type(first,'How will you check the enquiries before sending them to me?');h.ui.refreshFrom('objections');
 const next=activeAnswers(host);assert.equal(next.length,1);assert.notEqual(prompt(next[0]),engine.FIRST_FIT);
 assert(!/what types of projects|how many additional|which areas|how do most new customers/i.test(prompt(next[0])));
 type(next[0],'I need to understand the qualification process');
 check(find(h.checkin('objections'),node=>node.dataset.coachConcern==='lead_quality'),true);h.ui.refreshFrom('objections');
 const clarification=activeAnswers(host);assert.equal(clarification.length,1);assert.match(prompt(clarification[0]),/Right location and project/);assert.match(prompt(clarification[0]),/before passing an enquiry/);
 assert(!activeAnswers(h.guide('close')).some(input=>prompt(input)===engine.FINAL_FIT));
 assert.equal(h.state.data.status,'Call booked');assert.equal(h.state.data.customer,null);assert.equal(h.state.externalCalls,0);
});

test('an explicit open position invites a decision once and preserves the recorded answer across refresh',()=>{
 const h=harness({answers:facts}),position=find(h.checkin('close'),node=>node.id==='sales-close-position');
 position.value='open';position.onchange();
 const host=h.guide('close'),fields=activeAnswers(host);assert.equal(fields.length,1);assert.equal(prompt(fields[0]),engine.FINAL_FIT);
 type(fields[0],'Let me read the agreement first');h.ui.refreshFrom('close');
 assert.equal(activeAnswers(host).length,0);assert.equal(h.state.data.answers.next_step,'Let me read the agreement first');
 assert(find(host,node=>node.className==='sales-coach-history').textContent.includes('Let me read the agreement first'));
 assert.equal(h.state.data.status,'Call booked');assert.deepEqual(h.state.data.outcomes,[]);assert.equal(h.state.externalCalls,0);
});

test('economics answers stay in coaching history and never replace job facts or infer a sale',()=>{
 const h=harness({answers:{...facts,budget:'Monthly affordability concern'},coaching:{objections:{concerns:['budget']}}}),host=h.guide('close');
 const before=plain(h.state.data.answers),first=activeAnswers(host)[0];
 assert.match(first.placeholder,/unknown amounts unknown/);assert.match(prompt(first),/after the costs/);
 type(first,'About 25% after project costs');h.ui.refreshFrom('close');
 const scenario=activeAnswers(host)[0];assert.match(prompt(scenario),/25%/);assert.match(prompt(scenario),/two or three/);
 type(scenario,'Two jobs might leave too little for the risk');h.ui.refreshFrom('close');
 const assumptions=activeAnswers(host)[0];assert.match(prompt(assumptions),/Two extra jobs each month/);
 type(assumptions,'We would need to confirm job costs before making the decision');h.ui.refreshFrom('close');
 assert.equal(activeAnswers(host).length,0);assert.deepEqual(h.state.data.answers,before);assert.deepEqual(h.state.answers,[]);
 const history=find(host,node=>node.className==='sales-coach-history');assert(history.textContent.includes('25% after project costs'));assert(history.textContent.includes('too little for the risk'));
 assert.equal(engine.openConcerns(h.state.data.coaching)[0].kind,'budget');
 assert.equal(h.state.data.customer,null);assert.deepEqual(h.state.data.outcomes,[]);assert.equal(h.state.externalCalls,0);
 assert.equal(h.controls['#sales-close-tools'].open,false);
});

test('the numbers shortcut deliberately flags the topic, advances its questions and can reopen a resolved review',()=>{
 const h=harness({discoveryInWorksheet:true,answers:{...facts,concerns:'Questions answered'},coaching:{objections:{notes:'Preserve this note',resolved:['trust'],concerns:['trust']}}});
 const button=find(h.guide('objections'),node=>node.dataset.coachNumbers==='objections');
 assert.equal(button.textContent,'Work through the numbers');assert.equal(h.state.changes.length,0);
 button.onclick();
 assert(h.state.data.coaching.objections.concerns.includes('budget'));assert.deepEqual(h.state.data.coaching.objections.resolved,['trust']);
 assert.equal(h.state.data.coaching.objections.notes,'Preserve this note');
 assert.equal(activeAnswers(h.guide('objections')).length,1);assert.match(prompt(activeAnswers(h.guide('objections'))[0]),/after the costs/);
 assert(!all(h.guide('objections')).some(node=>node.dataset.coachNumbers));
 check(find(h.queue,node=>node.dataset.coachResolved==='budget'),true);
 const reopen=find(h.guide('objections'),node=>node.dataset.coachNumbers==='objections');reopen.onclick();
 assert(!h.state.data.coaching.objections.resolved.includes('budget'));assert(engine.openConcerns(h.state.data.coaching).some(c=>c.kind==='budget'));
 assert.equal(h.state.data.status,'Call booked');assert.equal(h.state.data.customer,null);assert.equal(h.state.externalCalls,0);
});

test('the numbers shortcut respects declines and a detached button cannot alter another prospect',()=>{
 for(const position of ['no','not_now']){
  const h=harness({coaching:{close:{position}}});
  assert(!all(h.guide('objections')).some(node=>node.dataset.coachNumbers));
 }
 const h=harness(),old=find(h.guide('objections'),node=>node.dataset.coachNumbers);
 h.state.data={leadId:2,answers:{},coaching:{}};h.ui.load();const changes=h.state.changes.length;old.onclick();
 assert.equal(h.state.changes.length,changes);assert.deepEqual(plain(h.state.data.coaching),{});assert.equal(h.state.externalCalls,0);
});

test('removing the Section 5 coaching hosts preserves discovery, close answers and saved coaching data',()=>{
 const objections={concerns:['trust'],resolved:['trust'],notes:'Earlier discussion preserved',responses:{q_trust_legacy:{prompt:'Earlier question',answer:'Earlier answer'}}};
 const h=harness({answers:{...facts,ideal_jobs:''},coaching:{objections}}, {omitObjectionHosts:true});
 assert.equal(h.guide('objections'),undefined);assert.equal(h.checkin('objections'),undefined);assert.equal(h.queue,undefined);
 assert(h.checkin('opening'));assert.equal(h.state.changes.length,0);
 const discovery=activeAnswers(h.guide('questions'))[0];assert.match(prompt(discovery),/What types of projects/);
 type(discovery,'Concrete patios');h.ui.refreshAll();
 assert.equal(h.state.data.answers.ideal_jobs,'Concrete patios');assert.deepEqual(plain(h.state.data.coaching.objections),objections);
 const close=activeAnswers(h.guide('close'))[0];assert.equal(prompt(close),engine.FINAL_FIT);
 type(close,'Send the agreement so I can review it');h.ui.refreshFrom('objections');h.ui.load();
 const savable=plain({answers:h.state.data.answers,coaching:h.state.data.coaching});
 assert.equal(savable.answers.next_step,'Send the agreement so I can review it');assert.deepEqual(savable.coaching.objections,objections);
 assert.equal(activeAnswers(h.guide('close')).length,0);
 assert(!Object.values(h.roots).some(root=>all(root).some(node=>node.dataset.coachNumbers)));
 assert.equal(h.controls['#sales-close-tools'].open,false);assert.equal(h.state.data.status,'Call booked');assert.equal(h.state.data.customer,null);assert.equal(h.state.externalCalls,0);
});

test('an absent Section 5 panel still allows a saved concern to render in the close and reset safely',()=>{
 const h=harness({answers:facts,coaching:{objections:{concerns:['budget'],notes:'Preserve the earlier cost concern'}}},{omitObjectionHosts:true});
 const margin=activeAnswers(h.guide('close'))[0];assert.match(prompt(margin),/after the costs/);
 type(margin,'About $4,000 after project costs');h.ui.refreshFrom('objections');
 assert.match(prompt(activeAnswers(h.guide('close'))[0]),/\$4,000/);
 assert.equal(h.state.data.coaching.objections.notes,'Preserve the earlier cost concern');
 h.state.data=null;h.ui.load();h.ui.refreshAll();h.ui.markChanged();
 for(const root of Object.values(h.roots)){assert.equal(root.hidden,true);assert.equal(root.children.length,0);}
 assert.equal(h.state.externalCalls,0);
});

test('both end-section coaching panels may be absent without losing saved responses or discovery edits',()=>{
 const coaching={objections:{notes:'Prior objection',responses:{q_fit_old:{prompt:'Earlier question',answer:'Earlier reply'}}},close:{position:'considering',responses:{q_next_step_old:{prompt:'Earlier close',answer:'Send details to review'}}}};
 const h=harness({answers:{...facts,ideal_jobs:''},coaching},{omitEndHosts:true});
 for(const stage of ['objections','close']){assert.equal(h.guide(stage),undefined);assert.equal(h.checkin(stage),undefined);}
 assert.equal(h.queue,undefined);assert.equal(h.state.changes.length,0);
 type(activeAnswers(h.guide('questions'))[0],'Patios and retaining walls');
 h.ui.refreshFrom('objections');h.ui.refreshFrom('close');h.ui.refreshAll();h.ui.markChanged();h.ui.load();
 assert.equal(h.state.data.answers.ideal_jobs,'Patios and retaining walls');
 const savable=plain({answers:h.state.data.answers,coaching:h.state.data.coaching});
 assert.deepEqual(savable.coaching.objections,coaching.objections);assert.deepEqual(savable.coaching.close,coaching.close);
 assert(!Object.values(h.roots).some(root=>all(root).some(node=>node.dataset.coachNumbers)));
 assert.equal(h.state.data.status,'Call booked');assert.equal(h.state.data.customer,null);assert.equal(h.state.externalCalls,0);
 h.state.data=null;h.ui.load();h.ui.refreshAll();h.ui.markChanged();
 for(const root of Object.values(h.roots)){assert.equal(root.hidden,true);assert.equal(root.children.length,0);}
});

console.log('PASS:', passed, 'sales coach DOM/VM checks');
