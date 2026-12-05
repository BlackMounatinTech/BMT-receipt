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
 // Keep the saved fit/next_step keys compatible with earlier meetings. These
 // are invitations to ask questions or decide, never evidence of agreement.
 const FIRST_FIT = 'What questions do you have about the meeting overall?';
 const FINAL_FIT = 'Would you like to get your campaign started?';
 const text = value => typeof value === 'string' ? value.trim() : '';
 const object = value => value && typeof value === 'object' && !Array.isArray(value) ? value : {};
 const section = (coaching, stage) => object(coaching[stage]);
 const validWarmth = value => value === 1 || value === 2 || value === 3 ? value : null;
 const contextText = value => text(value).replace(/\s+/g, ' ').slice(0, 180);
 // These words select a clarification, never agreement, a close outcome or a
 // financial assumption. The operator still records the actual position.
 const uncertain = value => /\b(?:not sure|unsure|uncertain|don[’']t know|do not know|need to think|not certain|can[’']t say|cannot say)\b|\b(?:need|want)\b[^.!?]{0,50}\b(?:understand|clarify|explain|breakdown|break down)\b/i.test(text(value));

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
  const workKeys = ['ideal_jobs','excavation_work','landscape_work','carpentry_work','concrete_work'];
  const jobs = workKeys.map(key => contextText(answers[key]) || contextText(response(key)?.answer)).find(Boolean) || '';
  const work = jobs ? 'For the work you described (' + jobs + '), ' : '';
  const has = key => (key === 'ideal_jobs' ? Boolean(jobs) : Boolean(text(answers[key]))) || Boolean(response(key));
  const globallyOpen = openConcerns(coaching);
  const resolved = kind => !globallyOpen.some(c => c.kind === kind) && STAGES.some(s => {
   const data = section(coaching, s);
   return Array.isArray(data.concerns) && data.concerns.includes(kind) && Array.isArray(data.resolved) && data.resolved.includes(kind);
  });
  const questions = [], laterDiscussion = stage === 'objections' || stage === 'close';
  const questionLimit = laterDiscussion ? 2 : 3;
  const add = (key, prompt, why, answerKey) => {
   if (questions.length < questionLimit && !questions.some(q => q.key === key) && !response(key, prompt)) {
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

  // The spoken opening already confirms research and agrees the agenda. It is
  // not another discovery queue; concerns recorded here carry forward.
  if (stage === 'opening') return {questions, focus:'Keep the opening brief: confirm the company research, explain the agenda, then continue to Questions.', concerns, stopClose:true, readiness:'Start discovery'};

  function budgetDiscussion(concern) {
   const margin=response('budget_margin'),scenario=response('budget_scenario'),assumptions=response('budget_assumptions');
   const uncertainty=response('budget_uncertainty');
   const value=contextText(answers.project_value||response('project_value')?.answer);
   const capacity=contextText(answers.capacity||response('capacity')?.answer);
   const note=contextText(response('budget')?.answer||answers.budget||concern.notes.replace(/^(Opening|Questions|Presentation|Objections|Close): /gm,''));
   const context=note?'They said “'+note+'”. Answer that point first. ':'';
   const terms='The management fee is $3,000 USD per 30 days. Meta ad spend is $1,500 USD for launch, then the agreed $900–$1,500 USD per 30 days. Two or three closes are illustrations, not a prediction or revenue guarantee.';
   if(assumptions)return;
   if(!margin){
    add('budget_margin',(value?'At the job value you gave (“'+value+'”), ':'For the jobs you described, ')+'roughly what is left from one job after the costs of doing the work?',context+'Use their own project costs or margin; do not assume one. If payment timing is the concern, the optional split is $1,500 now and $1,500 after six qualified leads. The recurring management fee remains $3,000 per 30 days.');
   }else if(uncertain(margin.answer)&&!scenario){
    if(!uncertainty)add('budget_uncertainty','What are you still unsure about?',context+'They have not supplied a usable cost or margin assumption. Listen before attempting a two- or three-job illustration.');
    else add('budget_assumptions','You mentioned “'+contextText(uncertainty.answer)+'”. What would you need to know before using a job-cost or margin estimate?',terms+' Do not calculate a return from an unknown margin.');
   }else if(!scenario){
    add('budget_scenario','Using your estimate “'+contextText(margin.answer)+'”, if you closed two or three extra jobs, what would be left after $3,000 USD management per 30 days and Meta ads—$1,500 for launch, then the agreed $900–$1,500 per 30 days?',terms+' Let them work through the result; gross job revenue is not profit.');
   }else if(uncertain(scenario.answer)&&!uncertainty){
    add('budget_uncertainty','What are you still unsure about?',terms+' Clarify the uncertain part of their calculation rather than treating it as a positive result.');
   }else{
    const detail=contextText(uncertainty?.answer||scenario.answer);
    add('budget_assumptions','You mentioned “'+detail+'”. '+(capacity?'You said your capacity is “'+capacity+'”. ':'')+'What would have to be true about the costs, the jobs you win and your available capacity for this to make sense?',terms+' Use their stated capacity; do not presume they can deliver three additional jobs. An unfavourable result is a valid reason not to start.');
   }
  }

  function concernQuestion(concern) {
   if(laterDiscussion&&concern.kind==='budget'){budgetDiscussion(concern);return;}
   const recorded = response(concern.kind), followUpKey = concern.kind + '_clarification';
   if (response(followUpKey)) return;
   const note = concern.notes.replace(/^(Opening|Questions|Presentation|Objections|Close): /gm, '');
   const detail = contextText(recorded?.answer || answers[concern.kind] || note);
   const followUps = {
    fit:'What would need to be different for this to fit the way you want to run the business?',
    lead_quality:'Which part of those requirements are you still unsure we could check before passing an enquiry to you?',
    budget:'Is it the cost itself, or confidence in what we would deliver, that you would like to work through?',
    trust:'What would you need to see from us to feel confident in the plan?',
    capacity:'Given that capacity, what would need to be true before taking on more work made sense?',
    decision:'What would you or anyone else involved need to see to judge whether this makes sense for the business?',
    timing:'What part would you like to think through before choosing a start date?'
   };
   if (recorded) {
    add(followUpKey, (work ? work + 'you' : 'You') + ' noted “' + detail + '”. ' + (uncertain(recorded.answer)?'What are you still unsure about?':followUps[concern.kind]), 'Use their recorded answer to clarify the remaining ' + CONCERN_LABELS[concern.kind].toLowerCase() + ' concern. Mark the topic answered only after checking it with them.');
    return;
   }
   const prompts = {
    fit:'Which part of the proposed campaign would you want to change?',
    lead_quality:laterDiscussion ? 'What would you like us to clarify about how enquiries are qualified before they reach you?' : "When someone asks for a quote, what do you need to know before deciding whether the job is worth going out to look at?\n\nIf needed, ask:\n• What details do you need about the work?\n• What’s your service area for those jobs?\n• Do you ask their budget before visiting?\n• Do you check when they want to start?",
    budget:has('budget') ? 'What still needs to be clarified about the cost or payment terms?' : 'What would you need to understand about the management fee and ad spend before deciding whether the cost fits?',
    trust:'What would you like to verify about how we run and report on the advertising?',
    capacity:laterDiscussion ? 'What concerns do you have about handling the enquiries from the campaign?' : work + (has('capacity') ? 'what would make the additional workload manageable within the capacity you described?' : 'how much additional work could your team realistically handle each month?'),
    decision:laterDiscussion || has('decision') ? 'What information is still needed to make the decision?' : 'Who else, if anyone, needs to be part of evaluating this?',
    timing:'What would need to be in place before you would be ready to start?'
   };
   const prompt = detail ? (work ? work + 'you' : 'You') + ' noted “' + detail + '”. ' + followUps[concern.kind] : prompts[concern.kind];
   add(concern.kind, prompt.charAt(0).toUpperCase() + prompt.slice(1), CONCERN_LABELS[concern.kind] + ' is unresolved in ' + concern.sections.map(s => STAGE_LABELS[s]).join(', ') + '.' + (concern.notes ? ' Recorded note: ' + contextText(concern.notes) : ''));
  }
  for (const concern of concerns) concernQuestion(concern);
  if (lowWarmth && !concerns.length) {
   const recorded = response('warmth_clarification');
   if (recorded) add('warmth_follow_up', 'You noted “' + contextText(recorded.answer) + '”. '+(uncertain(recorded.answer)?'What are you still unsure about?':'What would help you judge that point?'), 'Use their earlier answer. A warmth score does not establish agreement.');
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
   ['declined_work','Do you ever turn down work for any reason?\n(Can you give me a few examples?)','Learn which jobs to avoid without assuming technical problems.'],
   ['follow_up','Who handles new enquiries, and how quickly can they respond?','Check the practical follow-up process.'],
   ['materials','Do you have at least eight high-quality, high-resolution photos of your work that we could use in the ads?','Check that useful creative material is available.'],
   ['decision','Is anyone else involved in deciding who handles your advertising?','Make room for the actual decision process.']
  ];
  const missing = discovery.filter(([key]) => !has(key) && !resolved(key));
  const essential = missing.filter(([key]) => ['ideal_jobs','goals','capacity','project_value'].includes(key));
  if (stage === 'questions' && essential.length && !concerns.length && !lowWarmth && !considering) { stopClose = true; readiness = 'Discovery incomplete'; }
  function addDiscovery(items) { for (const [key, prompt, why] of items) add(key, prompt.charAt(0).toUpperCase() + prompt.slice(1), why, key); }
  function addDiscussion() {
   if (!has('fit') && !resolved('fit')) {
    add('fit', FIRST_FIT, 'Answer their question about the meeting before asking another. Let them judge the offer using their own business assumptions.', 'fit');
   } else if (!has('concerns')) {
    const detail=contextText(response('fit')?.answer||answers.fit);
    add('concerns',uncertain(detail)?'What are you still unsure about?':'What, if anything, do you still want to work through from the meeting?', 'Use their answer to find the remaining point. A question or uncertainty is not agreement to buy.', 'concerns');
   }
  }

  if (stage === 'questions') {
   focus = concerns.length || lowWarmth ? 'Clarify the earlier concern, then complete the discovery worksheet.' : 'Learn about the projects, goals and capacity' + (company ? ' at ' + company : '') + ' before presenting an example.';
   // In the CRM, the standard worksheet is the single place for these base
   // questions. Standalone adaptive callers may still request a missing queue.
   if (!input.discoveryInWorksheet) addDiscovery(missing);
   if (!missing.length && !questions.length) add('discovery_confirmation','Is there anything important about your projects or how your company works that we have missed?','Confirm the picture rather than repeat questions they have answered.');
  } else if (stage === 'presentation') {
   focus = concerns.length || lowWarmth ? 'Address the open concern, then show the examples.' : 'Show the advertising examples and connect them to what they already told you. Use confirmed facts, then pause for their questions.';
   // Discovery belongs in Questions. Missing entries never restart it here.
  } else if (stage === 'objections') {
   focus = concerns.length || lowWarmth ? 'Answer the point they raised. Help them test the offer against their own costs, capacity and priorities; an unfavourable result is valid.' : 'Ask what questions they have about the meeting, answer those first, and let them judge whether the offer makes sense for their business.';
   if (!concerns.length && !lowWarmth) addDiscussion();
  } else {
   if (concerns.length || lowWarmth) {
    focus = 'Clarify the unresolved points before asking for a decision.';
   } else if (considering) {
    stopClose = true;
    focus = 'Give them space to explain what they still need before making a decision.';
    if (!has('objections')) add('objections','What is the main thing you would like to think through before deciding?','Listen for the actual remaining point, answer it, and agree on a follow-up only if they want one.','objections');
   } else if (has('next_step')) {
    focus = 'Their next-step answer is recorded. Use that answer to agree on an appropriate next step without repeating the question or assuming agreement.';
    readiness = 'Answer recorded'; stopClose = true;
   } else {
    focus = position === 'open' ? 'They are open to next steps. Make the start invitation clearly, then wait for their answer; no purchase or payment is assumed.' : 'After explaining the offer and answering their questions, make one clear invitation to start. Then listen.';
    add('next_step', FINAL_FIT, 'Ask for their decision. Only their explicit answer can establish agreement; a warmth score cannot.', 'next_step');
    readiness = 'Ready to ask about the next step'; stopClose = false;
   }
  }
  if (concerns.length && !questions.length) focus = 'Their answers are recorded below. Check whether the flagged topics are now clear and mark them answered only if confirmed; do not repeat the recorded questions.';
  return {questions, focus, concerns, stopClose, readiness};
 }
 return Object.freeze({STAGES, stages:STAGES, STAGE_LABELS, CONCERN_LABELS, concernLabels:CONCERN_LABELS, FIRST_FIT, FINAL_FIT, suggest, openConcerns});
});
