(function (root, factory) {
 'use strict';
 const coach = factory();
 if (typeof module === 'object' && module.exports) module.exports = coach;
 else root.BMTSalesCoach = coach;
})(typeof window !== 'undefined' ? window : globalThis, function () {
 'use strict';
 const STAGES = Object.freeze(['opening', 'questions', 'presentation', 'objections', 'close']);
 const STAGE_LABELS = Object.freeze({opening:'Opening', questions:'Questions', presentation:'Presentation', objections:'Objections', close:'Close'});
 const CONCERN_LABELS = Object.freeze({fit:'Business fit', lead_quality:'Enquiry quality', budget:'Budget', trust:'Trust and evidence', capacity:'Capacity', decision:'Decision process', timing:'Timing'});
 const FIRST_FIT = 'Based on what we’ve gone over, is getting more of your ideal projects something that would be valuable to you?';
 const FINAL_FIT = 'Okay, so would you like help getting more of your ideal projects?';
 const text = value => typeof value === 'string' ? value.trim() : '';
 const object = value => value && typeof value === 'object' && !Array.isArray(value) ? value : {};
 const section = (coaching, stage) => object(coaching[stage]);
 const validWarmth = value => value === 1 || value === 2 || value === 3 ? value : null;
 const contextText = value => text(value).replace(/\s+/g, ' ').slice(0, 180);

 // Saved response keys identify the question, independently of its contextual
 // wording. Only nonblank recorded answers count; their text never means yes.
 function responsesFor(coaching, key, prompt = '') {
  const pattern = new RegExp('^q_' + key + '_[a-z0-9]+(?:_[0-9]+)?$');
  const result = [];
  for (const stage of STAGES) for (const [id, value] of Object.entries(object(section(coaching, stage).responses))) {
   const response = object(value);
   if (text(response.answer) && (pattern.test(id) || (prompt && response.prompt === prompt))) result.push({stage, ...response});
  }
  return result;
 }

 // Resolution belongs to its section. Resolving one section never hides an
 // independently unresolved concern recorded elsewhere in the conversation.
 function collectConcerns(coaching, through = STAGES.length - 1) {
  const result = [];
  for (const kind of Object.keys(CONCERN_LABELS)) {
   const sections = [], notes = [];
   for (const stage of STAGES.slice(0, through + 1)) {
    const data = section(coaching, stage);
    if (!Array.isArray(data.concerns) || !data.concerns.includes(kind)) continue;
    if (Array.isArray(data.resolved) && data.resolved.includes(kind)) continue;
    sections.push(stage);
    if (text(data.notes)) notes.push(STAGE_LABELS[stage] + ': ' + text(data.notes));
   }
   if (sections.length) result.push({kind, sections, notes:notes.join('\n')});
  }
  return result;
 }

 function openConcerns(coaching) { return collectConcerns(object(coaching)); }

 function suggest(input = {}) {
  input = object(input);
  const answers = object(input.answers), coaching = object(input.coaching);
  const stage = STAGES.includes(input.stage) ? input.stage : 'questions';
  const index = STAGES.indexOf(stage), concerns = collectConcerns(coaching, index);
  const position = text(section(coaching, 'close').position);
  const company = contextText(input.company);
  const response = (key, prompt) => responsesFor(coaching, key, prompt).at(-1);
  const jobs = contextText(answers.ideal_jobs) || contextText(answers.excavation_work) || contextText(answers.landscape_work) || contextText(answers.carpentry_work) || contextText(answers.concrete_work) || contextText(response('ideal_jobs')?.answer);
  const work = jobs ? 'For the work you described (' + jobs + '), ' : '';
  const has = key => (key === 'ideal_jobs' ? Boolean(jobs) : Boolean(text(answers[key]))) || Boolean(response(key));
  const globallyOpen = openConcerns(coaching);
  const resolved = kind => !globallyOpen.some(c => c.kind === kind) && STAGES.some(s => {
   const data = section(coaching, s);
   return Array.isArray(data.concerns) && data.concerns.includes(kind) && Array.isArray(data.resolved) && data.resolved.includes(kind);
  });
  const questions = [];
  const add = (key, prompt, why, answerKey) => {
   if (questions.length < 3 && !questions.some(q => q.key === key) && !response(key, prompt)) {
    const question = {key, prompt, why};
    if (answerKey) question.answerKey = answerKey;
    questions.push(question);
   }
  };
  let previous = null;
  // The close check-in is above its own guidance; earlier check-ins guide the
  // following section. An unset close rating still falls back upstream.
  for (let i = stage === 'close' ? index : index - 1; i >= 0; i--) {
   const data = section(coaching, STAGES[i]), warmth = validWarmth(data.warmth);
   if (warmth !== null) { previous = {stage:STAGES[i], warmth}; break; }
  }
  const lowWarmth = previous?.warmth === 1;
  const considering = position === 'considering';
  // Check-ins are optional. Only recorded concerns/positions or missing
  // business facts shape the questions; a blank rating is not an obstacle.
  let stopClose = concerns.length > 0 || lowWarmth || considering;
  let readiness = concerns.length ? 'Concerns unresolved' : lowWarmth ? 'Clarification needed' : considering ? 'Still considering' : 'Explore fit';
  let focus = '';

  // Only an explicit position changes the permission to continue. Free text,
  // including notes, responses and historical answers, is never an intent rule.
  if (position === 'no' || position === 'not_now') {
   const declined = position === 'no';
   add('follow_up_permission', declined ? 'Would you like any follow-up, or should we leave it here?' : 'Would you like us to agree on a follow-up, or would you prefer to leave it here?', 'Ask permission; do not assume a follow-up or revisit the close.');
   return {questions, focus:declined ? 'Respect their decision. Only clarify their follow-up preference if needed.' : 'Respect that this is not the right time. Agree on follow-up only if they want it.', concerns, stopClose:true, readiness:declined ? 'Not moving forward' : 'Follow-up only if agreed'};
  }

  function concernQuestion(concern) {
   const recorded = response(concern.kind), followUpKey = concern.kind + '_clarification';
   if (response(followUpKey)) return;
   const detail = contextText(recorded?.answer || answers[concern.kind]);
   const followUps = {
    fit:'Which part still needs adjusting for your business?',
    lead_quality:'Which of those requirements should we clarify before an enquiry is passed to you?',
    budget:'What part of the cost or payment terms still needs an answer?',
    trust:'What evidence would help you evaluate that point?',
    capacity:'What would need to change to make that workload manageable?',
    decision:'What information does everyone involved still need?',
    timing:'What needs to happen before you would want to revisit this?'
   };
   if (recorded) {
    add(followUpKey, (work ? work + 'you' : 'You') + ' noted “' + detail + '”. ' + followUps[concern.kind], 'Use their recorded answer to clarify the remaining ' + CONCERN_LABELS[concern.kind].toLowerCase() + ' concern. Mark the topic answered only after checking it with them.');
    return;
   }
   const prompts = {
    fit:'Which part of this approach fits your business, and which part needs adjusting?',
    lead_quality:"When someone asks for a quote, what do you need to know before deciding whether the job is worth going out to look at?\n\nIf needed, ask:\n• What details do you need about the work?\n• What’s your service area for those jobs?\n• Do you ask their budget before visiting?\n• Do you check when they want to start?",
    budget:has('budget') ? 'What still needs to be clarified about the cost or payment terms?' : 'What would you need to understand about the management fee and ad spend before deciding whether the cost fits?',
    trust:'What would you like to verify about how we run and report on the advertising?',
    capacity:work + (has('capacity') ? 'what would make the additional workload manageable within the capacity you described?' : 'how much additional work could your team realistically handle each month?'),
    decision:has('decision') ? 'What does everyone involved need in order to evaluate this?' : 'Who else, if anyone, needs to be part of evaluating this?',
    timing:'What needs to be in place before it makes sense to revisit this?'
   };
   const prompt = detail ? (work ? work + 'you' : 'You') + ' noted “' + detail + '”. ' + followUps[concern.kind] : prompts[concern.kind];
   add(concern.kind, prompt.charAt(0).toUpperCase() + prompt.slice(1), CONCERN_LABELS[concern.kind] + ' is unresolved in ' + concern.sections.map(s => STAGE_LABELS[s]).join(', ') + '.' + (concern.notes ? ' Recorded note: ' + contextText(concern.notes) : ''));
  }
  for (const concern of concerns) concernQuestion(concern);
  if (lowWarmth && !concerns.length) {
   const recorded = response('warmth_clarification');
   if (recorded) add('warmth_follow_up', 'You noted “' + contextText(recorded.answer) + '”. What would help clarify that point?', 'Use their earlier answer. A warmth score does not establish agreement.');
   else add('warmth_clarification', 'What would you need us to clarify before deciding whether this is a fit?', 'The latest assessed section was rated 1/3. Check understanding before asking for a decision.');
  }

  const discovery = [
   ['ideal_jobs','What types of projects would you most like more of?','Choose the work they actually want before tailoring the example.'],
   ['goals',"Where would you like to be six months from now?\n\nFor example:\n• Add another full-time crew?\n• Increase annual revenue by 30–50%?\n• Keep the schedule booked four to six weeks ahead?\n• Take on more higher-value projects?",'Understand their own goals rather than assuming growth is the priority.'],
   ['capacity',work + 'how many additional projects could your team realistically take on each month?','Keep the opportunity within their stated delivery capacity.'],
   ['project_value',work + 'what is a typical project worth, and what is the smallest one worth taking?','Use their actual project values; do not invent a revenue example.'],
   ['service_area','Which areas should enquiries come from, and how far will your team travel?','Ground targeting in the places they actually serve.'],
   ['current_leads',"How do most new customers hear about you?\nFor example: word of mouth, Google, Facebook, or paid ads.\n\nWhich one brings you more of the types of projects you want?",'Understand what is already working.'],
   ['ad_history','What advertising have you tried, and what results did you see?','Build on their experience without assuming previous advertising failed.'],
   ['lead_quality',"When someone asks for a quote, what do you need to know before deciding whether the job is worth going out to look at?\n\nIf needed, ask:\n• What details do you need about the work?\n• What’s your service area for those jobs?\n• Do you ask their budget before visiting?\n• Do you check when they want to start?",'Define a useful enquiry in their terms.'],
   ['follow_up','Who handles new enquiries, and how quickly can they respond?','Check the practical follow-up process.'],
   ['decision','Is anyone else involved in deciding who handles your advertising?','Make room for the actual decision process.']
  ];
  const missing = discovery.filter(([key]) => !has(key) && !resolved(key));
  const essential = missing.filter(([key]) => ['ideal_jobs','goals','capacity','project_value'].includes(key));
  if (essential.length && !concerns.length && !lowWarmth && !considering) { stopClose = true; readiness = 'Discovery incomplete'; }
  function addDiscovery(items) { for (const [key, prompt, why] of items) add(key, prompt.charAt(0).toUpperCase() + prompt.slice(1), why, key); }
  function addFit() { if (!has('fit') && !resolved('fit') && position !== 'open') add('fit', FIRST_FIT, 'Check whether they see value; do not assume enthusiasm from a warmth rating.', 'fit'); }
  function addConcerns() { if (!has('concerns')) add('concerns', 'Is there anything about this approach that you would like us to clear up?', 'Give them room to raise a concern without suggesting that one must exist.', 'concerns'); }

  if (stage === 'opening') {
   focus = 'Confirm the company facts and agree on the purpose of the conversation.';
   add('opening_confirmation','Have I understood your company and the work you do correctly?','Let them correct the research before using it.');
   add('opening_agenda','Does it sound reasonable to learn about your goals and projects, then see whether we can help?','Ask permission for a straightforward business discussion.');
  } else if (stage === 'questions') {
   focus = concerns.length || lowWarmth ? 'Clarify the earlier concern, then fill the gaps in discovery.' : 'Learn about the projects, goals and capacity' + (company ? ' at ' + company : '') + ' before presenting an example.';
   addDiscovery(missing);
   if (!questions.length) add('discovery_confirmation','Is there anything important about your projects or how your company works that we have missed?','Confirm the picture rather than repeat questions they have answered.');
  } else if (stage === 'presentation') {
   focus = concerns.length || lowWarmth ? 'Address the open concern before moving through the example.' : essential.length ? 'Confirm the missing business facts before tailoring the example.' : 'Connect the approach to their confirmed work, values and capacity. Keep assumptions explicit.';
   addDiscovery(essential);
   if (!has('lead_quality') && !resolved('lead_quality')) addDiscovery(discovery.filter(([key]) => key === 'lead_quality'));
   if (!has('follow_up')) addDiscovery(discovery.filter(([key]) => key === 'follow_up'));
   if (!questions.length) add('presentation_check',work ? work + 'does this approach reflect the kind of enquiry you would want?' : 'Does this approach reflect the kind of enquiry you would want?', 'Check that the example matches their actual work without promising results.');
  } else if (stage === 'objections') {
   focus = concerns.length || lowWarmth ? 'Work through what is still unclear, one concern at a time.' : 'Check their view of the approach and leave room for questions.';
   addFit(); addConcerns();
   if (!has('job_impact')) add('job_impact',work ? work + 'how would additional projects fit the goals and capacity you described?' : 'How would additional projects fit the goals and capacity you described?', 'Discuss their own operational impact without guaranteed revenue or pressure.', 'job_impact');
  } else {
   if (essential.length && !concerns.length && !lowWarmth) {
    stopClose = true; readiness = 'Discovery incomplete';
    focus = 'Confirm the missing business facts before asking for a decision.';
    addDiscovery(essential);
   } else if (concerns.length || lowWarmth) {
    focus = 'Clarify the unresolved points before asking for a decision.';
   } else if (considering || previous?.warmth === 2) {
    stopClose = true;
    focus = considering ? 'Give them space to explain what they still need to evaluate.' : 'Check how they see the fit before asking for a next step.';
    addFit(); addConcerns();
    if (!questions.length) add('objections','What would you like us to clarify before you decide?', 'Their readiness is not established; a saved answer is not consent.', 'objections');
   } else {
    focus = 'Ask directly about the next step, then listen to their answer.';
    if (position === 'open') {
     focus = 'They are open to discussing next steps. Clarify the practical next step without assuming a purchase, payment or booking.';
     add('next_step_details', 'What would you need to agree on before deciding on a next step?', 'Their explicit position is recorded; do not repeat the value or help question.');
     readiness = 'Next step to agree'; stopClose = true;
    } else if (has('next_step')) {
     focus = 'Their next-step answer is recorded. Use that answer to agree on an appropriate next step without repeating the question or assuming agreement.';
     readiness = 'Answer recorded'; stopClose = true;
    } else if (!has('fit') && !resolved('fit')) { addFit(); readiness = 'Check value first'; stopClose = true; }
    else { add('next_step', FINAL_FIT, 'Invite a decision without assuming agreement.', 'next_step'); readiness = 'Ready to ask about the next step'; stopClose = false; }
   }
  }
  if (concerns.length && !questions.length) focus = 'Their answers are recorded below. Check whether the flagged topics are now clear and mark them answered only if confirmed; do not repeat the recorded questions.';
  return {questions, focus, concerns, stopClose, readiness};
 }
 return Object.freeze({STAGES, stages:STAGES, STAGE_LABELS, CONCERN_LABELS, concernLabels:CONCERN_LABELS, FIRST_FIT, FINAL_FIT, suggest, openConcerns});
});
