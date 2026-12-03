const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),{randomUUID}=require('node:crypto');
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};
const markup=fs.readFileSync('crm_templates/employees.html','utf8'),script=fs.readFileSync('crm_static/employees.js','utf8');
const candidate=(id,name,role='setter',stage='Sourced')=>({id,name,role,stage,channel:'Instagram',profile_url:'https://www.instagram.com/candidate'+id+'/',email:'',phone:'',location:'Vancouver',experience:'Contractor marketing',availability:'',compensation:'',next_step:'Ask about their experience',notes:'',revision:0,created_at:'2026-12-03T18:00:00Z',updated_at:'2026-12-03T18:00:00Z',last_activity_at:null,latest_message:null,activities:[]});
const workflow=id=>({candidate_id:id,revision:0,screening:{answers:{based_in_canada:null,location:'',setter_experience:'',availability:'',trial_terms_accepted:null},source_evidence:{text:'',url:''},qualified:false,missing:['Canada-based','Experience','Availability','Trial terms']},discovery:{answers:{},decision:'pending',scheduledAt:null,zoomUrl:'',booking:null},trial:{days:[],totals:{hours:0,dials:0,earnedPay:0}},candidate_revision:0,candidate_stage:'Sourced'});
function harness({hash='#prospects'}={}){
 class Element{
  constructor(tag='div'){this.tag=tag;this.children=[];this.value='';this.hidden=false;this.disabled=false;this.open=false;this.dataset={};this.attrs={};this.classes=new Set();this.classList={toggle:(name,value)=>value?this.classes.add(name):this.classes.delete(name)};}
  append(...children){this.children.push(...children);}replaceChildren(...children){this.children=children;this.textContent='';}setAttribute(k,v){this.attrs[k]=v;}removeAttribute(k){delete this.attrs[k];if(k==='href')delete this.href;}showModal(){this.open=true;}close(){this.open=false;}focus(){}addEventListener(type,fn){this['on'+type]=fn;}reportValidity(){return true;}add(child){this.append(child);}querySelectorAll(selector){const tags=selector.split(',');return this.children.flatMap(child=>[...(tags.includes(child.tag)?[child]:[]),...child.querySelectorAll(selector)]);}
 }
 class Option extends Element{constructor(text,value){super('option');this.textContent=text;this.value=value;}}
 const nodes=new Map([...markup.matchAll(/\bid="([^"]+)"/g)].map(m=>[m[1],Object.assign(new Element(),{id:m[1]})]));
 for(const m of markup.matchAll(/<(input|select|textarea|button)\b[^>]*\bid="([^"]+)"/g))if(nodes.has(m[2]))nodes.get(m[2]).tag=m[1];
 const walk=node=>[node,...node.children.flatMap(walk)];
 const get=id=>nodes.get(id)||[...nodes.values()].flatMap(walk).find(n=>n.id===id),el=(tag,cls,value)=>Object.assign(new Element(tag),{className:cls||'',textContent:value??''});
 const roleButtons=['all','setter','closer'].map(role=>{const e=new Element('button');e.dataset.employeeRole=role;return e;});get('employees-page').querySelectorAll=selector=>selector==='[data-employee-role]'?roleButtons:[];
 const fieldNames=['name','role','stage','channel','profile_url','email','phone','location','experience','availability','compensation','next_step','notes'];
 const fields=Object.fromEntries(fieldNames.map(name=>[name,Object.assign(new Element('input'),{name})]));get('employee-form').elements={namedItem:name=>fields[name]};
 get('setter-screening-form').append(...[...nodes.values()].filter(n=>/^setter-screen-/.test(n.id)),get('setter-save-screening'),get('setter-screening-copy-draft'),get('setter-screening-reload'));
 get('setter-discovery-form').append(...[...nodes.values()].filter(n=>/^setter-answer-/.test(n.id)),get('setter-discovery-decision'),get('setter-save-discovery'),get('setter-discovery-copy-draft'),get('setter-discovery-reload'));
 get('setter-trial-form').append(get('setter-trial-days'),get('setter-save-trial'),get('setter-trial-copy-draft'),get('setter-trial-reload'));
 get('employee-activity-kind').value='reply';
 const handlers={},state={requests:[],copied:[],confirmations:[],confirmResult:false,intercept:null,candidates:[candidate(1,'Alex Setter'),candidate(2,'Casey Closer','closer','Interview booked'),candidate(3,'Jamie Setter','setter','Hired')],templates:{setter:'Hey {{first_name}}, would you like to talk about setting meetings?',closer:'Hey {{name}}, interested in a closer role?'},idempotency:new Map(),workflows:{1:workflow(1),3:workflow(3)},settings:{hourly:30,currency:'CAD',trialDays:3,hoursPerDay:6,callsPerDay:250,timeZone:'Etc/GMT+7',automation:{enabled:false,worker_connected:true,worker_state:'Paused while Michael uses Chrome',confirmed_outreach_count:0,reply_count:0}}};
 const responseCandidate=c=>structuredClone(c);
 function process(path,options={},body){
  if(path==='/api/employees'&&!options.method)return {candidates:state.candidates.map(({activities,...c})=>structuredClone(c)),templates:{...state.templates}};
  if(path==='/api/employees/recruiting/settings')return {settings:structuredClone(state.settings),workflows:structuredClone(Object.values(state.workflows)),connections:{google:false,zoom:false}};
  if(path.startsWith('/api/employees/recruiting/slots?'))return {date:'2026-12-03',timeZone:'Etc/GMT+7',slots:[{start:'2026-12-04T00:00:00+00:00',end:'2026-12-04T00:10:00+00:00',localTime:'17:00'}]};
  if(path==='/api/employees'&&options.method==='POST'){const c={...candidate(Math.max(...state.candidates.map(c=>c.id))+1,body.name,body.role,body.stage),...body,revision:0};state.candidates.push(c);return {candidate:responseCandidate(c)};}
  if(path.startsWith('/api/employees/templates/')){const role=path.split('/').at(-1);state.templates[role]=body.text;return {templates:{...state.templates}};}
  const id=Number(path.split('/')[3]),c=state.candidates.find(c=>c.id===id);assert(c,'known candidate');
  if(path==='/api/employees/'+id+'/recruiting'){state.workflows[id]??=workflow(id);return {workflow:structuredClone(state.workflows[id])};}
  if(path.startsWith('/api/employees/'+id+'/recruiting/')){
   const w=state.workflows[id]??=workflow(id),kind=path.split('/').at(-1);assert.equal(options.method,'POST');
   if(body.revision!==w.revision)throw Object.assign(Error('Worksheet changed. Reload before saving.'),{status:409});
   if(kind==='screening'){w.screening={...w.screening,answers:{...w.screening.answers,...body.answers},source_evidence:body.source_evidence};const a=w.screening.answers;w.screening.qualified=a.based_in_canada===true&&a.trial_terms_accepted===true&&!!a.location&&!!a.setter_experience&&!!a.availability&&!!w.screening.source_evidence.text;}
   else if(kind==='discovery'){w.discovery.answers={...body.answers};w.discovery.decision=body.decision;if(body.decision==='invite_trial'){c.stage='Trial';c.revision++;}}
   else if(kind==='trial'){assert.equal(w.discovery.decision,'invite_trial');w.trial.days=structuredClone(body.days);const hours=body.days.reduce((s,d)=>s+d.hours,0),dials=body.days.reduce((s,d)=>s+(d.provider_verified_dials??d.crm_logged_dials??d.self_reported_dials),0);w.trial.totals={hours,dials,earnedPay:hours*30};}
   else if(kind==='discovery-booking'){assert.equal(w.screening.qualified,true);assert.equal(body.time_agreed,true);w.discovery.scheduledAt=body.start;w.discovery.zoomUrl='https://zoom.us/j/123';w.discovery.booking={state:'complete',busy:false,reviewRequired:false};}
   else assert.fail('Unknown recruiting action '+kind);
   w.revision++;w.candidate_revision=c.revision;w.candidate_stage=c.stage;return {workflow:structuredClone(w)};
  }
  if(path.split('/').length>4&&!path.endsWith('/activities'))assert.fail('Unexpected candidate endpoint '+path);
  if(path.endsWith('/activities')){
   const previous=state.idempotency.get(body.idempotency_key);if(previous)return {candidate:responseCandidate(c)};
   if(body.revision!==c.revision)throw Object.assign(Error('Candidate changed. Refresh before saving.'),{status:409});
   const activity={id:c.activities.length+1,kind:body.kind,text:body.text,channel:body.channel,occurred_at:'2026-12-03T19:00:00Z'};c.activities.push(activity);c.revision++;c.last_activity_at=activity.occurred_at;c.latest_message=body.kind==='note'?c.latest_message:activity;if(body.kind==='outreach'&&c.stage==='Sourced')c.stage='Contacted';if(body.kind==='reply')c.stage='Replied';state.idempotency.set(body.idempotency_key,activity);return {candidate:responseCandidate(c)};
  }
  if(options.method==='PATCH'){if(body.revision!==c.revision)throw Object.assign(Error('Candidate changed. Refresh before saving.'),{status:409});Object.assign(c,body,{revision:c.revision+1});}
  return {candidate:responseCandidate(c)};
 }
 const api=async(path,options={})=>{const body=options.body?JSON.parse(options.body):undefined;state.requests.push({path,options,body});const value=state.intercept?.(path,options,body,()=>process(path,options,body));return await(value===undefined?process(path,options,body):value);};
 const ctx={console,URL,Date,Intl,Option,crypto:{randomUUID},el,api,location:{hash},navigator:{clipboard:{async writeText(value){state.copied.push(value);}}},confirm:message=>{state.confirmations.push(message);return state.confirmResult;},document:{getElementById:get,addEventListener:(type,fn)=>handlers[type]=fn},window:{}};
 vm.createContext(ctx);vm.runInContext(script,ctx);
 const text=node=>(node?.textContent||'')+(node?.children||[]).map(text).join(' ');
 const cards=()=>get('employees-list').children.filter(c=>c.className==='employee-card');
 return {state,get,fields,roleButtons,text,cards,ctx,async open(){await handlers['crm-employees-open']();},async profile(id){const card=cards().find(card=>card.attrs['aria-label']==='Open '+state.candidates.find(c=>c.id===id).name);assert(card);await card.onclick();await tick();},async submit(){await get('employee-form').onsubmit({preventDefault(){}});},async view(value){get('employees-view').value=value;get('employees-view').onchange();await tick();await tick();}};
}

test('recruiting loads only when opened, with role/stage/search filters and accurate counts',async()=>{
 const h=harness();assert.equal(h.state.requests.length,0);await h.open();assert.equal(h.cards().length,3);assert.deepEqual(h.get('employees-counts').children.map(c=>c.children[0].textContent),['3','2','1','1']);
 h.roleButtons[2].onclick();assert.equal(h.cards().length,1);assert.match(h.text(h.cards()[0]),/Casey Closer/);
 h.get('employees-stage').value='Hired';h.get('employees-stage').onchange();assert.equal(h.cards().length,0);h.roleButtons[0].onclick();assert.equal(h.cards().length,1);
 h.get('employees-stage').value='';h.get('employees-search').value='Alex';h.get('employees-search').oninput();assert.equal(h.cards().length,1);assert.match(h.text(h.cards()[0]),/Alex Setter/);
 assert(h.state.requests.every(r=>!r.options.method));
 const initial=harness({hash:'#employees'});await tick();assert.equal(initial.state.requests.length,1);assert.equal(initial.cards().length,3);
});

test('candidate creation and updates use real revisions, blank compensation and saved profile data',async()=>{
 const h=harness();await h.open();h.get('employees-add').onclick();assert.equal(h.fields.compensation.value,'');assert.equal(h.fields.stage.value,'Sourced');h.fields.name.value='Morgan';h.fields.role.value='closer';h.fields.next_step.value='Schedule an introduction';await h.submit();
 const creation=h.state.requests.find(r=>r.options.method==='POST');assert.equal(creation.body.role,'closer');assert.equal(creation.body.stage,'Sourced');assert.equal(h.get('employee-editor').open,false);assert.equal(h.get('employee-profile').open,true);assert.equal(h.get('employee-profile-title').textContent,'Morgan');assert.match(h.text(h.get('employee-profile-details')),/Schedule an introduction/);
 h.get('employee-profile-edit').onclick();h.fields.availability.value='Weekdays in Pacific time';await h.submit();const patch=h.state.requests.find(r=>r.options.method==='PATCH');assert.equal(patch.body.revision,0);assert.equal(h.state.candidates.at(-1).revision,1);assert.match(h.text(h.get('employee-profile-details')),/Weekdays in Pacific time/);assert.equal(h.state.candidates.at(-1).activities.length,0);
});

test('copying and opening a profile do not log outreach; explicit records include revision and idempotency key',async()=>{
 const h=harness();await h.open();await h.profile(1);assert.match(h.get('employee-outreach-draft').value,/Hey Alex,/);assert.equal(h.get('employee-profile-link').href,'https://www.instagram.com/candidate1/');
 await h.get('employee-copy-draft').onclick();assert.equal(h.state.copied.length,1);assert.equal(h.state.candidates[0].activities.length,0);assert(h.state.requests.every(r=>!r.options.method));
 h.get('employee-outreach-draft').value='A personalized message I actually sent.';h.get('employee-outreach-draft').oninput();await h.get('employee-log-outreach').onclick();const outgoing=h.state.requests.find(r=>r.path.endsWith('/activities'));
 assert.equal(outgoing.body.kind,'outreach');assert.equal(outgoing.body.revision,0);assert(outgoing.body.idempotency_key);assert.equal(h.state.candidates[0].activities.length,1);assert.match(h.text(h.get('employee-activities')),/A personalized message I actually sent/);assert.match(h.get('employee-profile-notice').textContent,/No message was sent by this page/);
 h.get('employee-activity-text').value='I can meet tomorrow.';h.get('employee-activity-text').oninput();await h.get('employee-log-activity').onclick();assert.equal(h.state.candidates[0].activities.at(-1).kind,'reply');assert.equal(h.state.candidates[0].stage,'Replied');
 h.get('employee-activity-kind').value='note';h.get('employee-activity-kind').onchange();h.get('employee-activity-text').value='Review their experience before the interview.';h.get('employee-activity-text').oninput();await h.get('employee-log-activity').onclick();assert.equal(h.state.candidates[0].activities.at(-1).kind,'note');
});

test('an uncertain activity response keeps the draft and reuses its key on an explicit retry',async()=>{
 const h=harness();await h.open();await h.profile(1);h.get('employee-outreach-draft').value='Confirmed sent message';h.get('employee-outreach-draft').oninput();let attempts=0;
 h.state.intercept=(path,options,body,run)=>{if(path.endsWith('/activities')&&++attempts===1){run();return Promise.reject(Object.assign(Error('Connection lost; record may already be saved.'),{uncertain:true}));}};
 await h.get('employee-log-outreach').onclick();assert.equal(h.get('employee-outreach-draft').value,'Confirmed sent message');assert.match(h.get('employee-profile-error').textContent,/Connection lost/);
 await h.get('employee-log-outreach').onclick();const requests=h.state.requests.filter(r=>r.path.endsWith('/activities'));assert.equal(requests.length,2);assert.equal(requests[0].body.idempotency_key,requests[1].body.idempotency_key);assert.equal(h.state.candidates[0].activities.length,1);assert.equal(h.get('employee-outreach-draft').value,'');
});

test('refresh preserves dirty candidate and template edits; pending candidate saves lock their fields',async()=>{
 const h=harness();await h.open();await h.profile(1);h.get('employee-profile-edit').onclick();h.fields.notes.value='Unsaved interview notes';h.get('employees-template-setter').value='Unsaved setter template';h.state.templates.setter='Remote template';await h.open();
 assert.equal(h.fields.notes.value,'Unsaved interview notes');assert.equal(h.get('employees-template-setter').value,'Unsaved setter template');h.get('employee-editor-close').onclick();assert.equal(h.get('employee-editor').open,true);assert.equal(h.state.confirmations.length,1);
 const saving=deferred();h.state.intercept=(path,options)=>options.method==='PATCH'?saving.promise:undefined;const pending=h.submit();assert.equal(h.fields.notes.disabled,true);assert.equal(h.get('employee-editor-close').disabled,true);saving.reject(Error('Save unavailable'));await pending;assert.equal(h.fields.notes.value,'Unsaved interview notes');assert.equal(h.fields.notes.disabled,false);assert.equal(h.get('employee-editor').open,true);
});

test('template saves persist each role and retain typing done while the request is pending',async()=>{
 const h=harness();await h.open();const saved=deferred();h.get('employees-template-setter').value='New setter template';h.state.intercept=(path,options,body)=>path==='/api/employees/templates/setter'?saved.promise:undefined;
 const request=h.get('employees-save-template-setter').onclick();h.get('employees-template-setter').value='Even newer unsaved draft';saved.resolve({templates:{setter:'New setter template',closer:'Stale unrelated closer copy'}});await request;
 assert.equal(h.get('employees-template-setter').value,'Even newer unsaved draft');assert.match(h.get('employees-template-state-setter').textContent,/newer unsaved edits/);assert.equal(h.get('employees-template-closer').value,h.state.templates.closer);
 const post=h.state.requests.find(r=>r.path==='/api/employees/templates/setter');assert.equal(post.options.method,'POST');assert.equal(post.body.text,'New setter template');
});

test('typing a template before the first response arrives is preserved and can be saved',async()=>{
 const h=harness(),initial=deferred();h.state.intercept=(path,options)=>path==='/api/employees'&&!options.method?initial.promise:undefined;
 const loading=h.open();h.get('employees-template-setter').value='My draft typed while the page is loading.';
 initial.resolve({candidates:structuredClone(h.state.candidates),templates:{setter:'Saved server template',closer:'Saved closer template'}});await loading;
 assert.equal(h.get('employees-template-setter').value,'My draft typed while the page is loading.');assert.equal(h.get('employees-template-closer').value,'Saved closer template');
 await h.get('employees-save-template-setter').onclick();assert.equal(h.state.templates.setter,'My draft typed while the page is loading.');
});

test('late list and profile responses cannot overwrite a newly saved candidate or a newer selection',async()=>{
 const h=harness();await h.open();const oldList=deferred(),oldProfile=deferred();h.state.intercept=(path,options)=>path==='/api/employees'&&!options.method?oldList.promise:path==='/api/employees/1'&&!options.method?oldProfile.promise:undefined;
 const refresh=h.open();h.get('employees-add').onclick();h.fields.name.value='Fresh candidate';await h.submit();oldList.resolve({candidates:[],templates:{setter:'Old template',closer:'Old template'}});await refresh;assert.equal(h.cards().length,4);assert.equal(h.get('employees-refresh').disabled,false);
 h.get('employee-profile-close').onclick();const earlier=h.profile(1);await h.profile(2);oldProfile.resolve({candidate:candidate(1,'Wrong stale profile')});await earlier;assert.equal(h.get('employee-profile-title').textContent,'Casey Closer');assert.match(h.get('employee-outreach-draft').value,/Casey Closer/);
});

test('sourcing search is copyable and profile text never becomes injected HTML',async()=>{
 const h=harness();await h.open();await h.get('employees-copy-setter-search').onclick();assert.equal(h.state.copied[0],'appointment setter contractor marketing');assert.equal(h.state.candidates[0].activities.length,0);
 h.state.candidates[0].name='<img src=x onerror=alert(1)>';h.state.candidates[0].profile_url='javascript:alert(1)';await h.open();await h.profile(1);assert.equal(h.get('employee-profile-title').textContent,'<img src=x onerror=alert(1)>');assert.equal(h.get('employee-profile-link').hidden,true);
});

function qualify(h,id=1){const w=h.state.workflows[id];w.screening={answers:{based_in_canada:true,location:'Vancouver, Canada',setter_experience:'Cold calling contractors',availability:'Evenings and a three-day trial',trial_terms_accepted:true},source_evidence:{text:'Candidate confirmed Canada, calling experience, availability and paid-trial acceptance in the recorded thread.',url:'https://www.instagram.com/candidate'+id+'/'},qualified:true,missing:[]};return w;}
const submitForm=(h,id)=>h.get(id).onsubmit({preventDefault(){}});

test('the complete discovery guide is readable without a candidate while booking and answer saves stay disabled',async()=>{
 const h=harness();await h.open();await h.view('discovery');assert.equal(h.get('employees-discovery-view').hidden,false);assert.equal(h.get('setter-discovery-workspace').hidden,false);assert.equal(h.get('setter-save-discovery').disabled,true);assert.equal(h.get('setter-book-call').disabled,true);assert.equal(h.get('setter-answer-calling_results').value,'');
 assert.match(markup,/45-second roleplay/);assert.match(markup,/Pay is for actual hours worked/);assert.match(markup,/5–8 p.m. Vancouver/);
 await submitForm(h,'setter-discovery-form');assert(!h.state.requests.some(r=>r.options.method==='POST'));
});

test('screening saves actual Canada and trial answers through the recruiting route and enables qualified selection',async()=>{
 const h=harness();await h.open();await h.profile(1);
 const values={'setter-screen-canada':'true','setter-screen-location':'Toronto, Canada','setter-screen-experience':'100 contractor dials per day in a previous role','setter-screen-availability':'10-minute evening call, then three six-hour days','setter-screen-trial':'true','setter-screen-evidence':'Candidate confirmed these details in our Skool conversation.','setter-screen-url':'https://www.instagram.com/candidate1/'};
 for(const [id,value]of Object.entries(values)){h.get(id).value=value;h.get(id).oninput();}
 await submitForm(h,'setter-screening-form');const request=h.state.requests.find(r=>r.path==='/api/employees/1/recruiting/screening');assert(request);assert.equal(request.body.revision,0);assert.equal(request.body.answers.based_in_canada,true);assert.equal(request.body.answers.trial_terms_accepted,true);assert.equal(h.state.workflows[1].screening.qualified,true);
 h.get('setter-open-discovery').onclick();await tick();await tick();assert.equal(h.get('setter-discovery-candidate').value,'1');assert.equal(h.get('setter-save-discovery').disabled,false);assert.equal(h.get('setter-discovery-candidate').children.length,2);assert(!h.state.requests.some(r=>r.path.endsWith('/discovery-booking')));
});

test('opening candidate B discovery after using A keeps every answer and decision bound to B',async()=>{
 const h=harness();qualify(h,1);qualify(h,3);await h.open();await h.view('discovery');assert.equal(h.get('setter-discovery-candidate').value,'1');
 h.get('setter-answer-calling_results').value='A interview notes';h.get('setter-answer-calling_results').oninput();await h.view('recruiting');await h.profile(3);h.get('setter-open-discovery').onclick();await tick();await tick();
 assert.equal(h.get('setter-discovery-candidate').value,'3');assert.equal(h.get('setter-answer-calling_results').value,'');h.get('setter-answer-calling_results').value='B has contractor cold-calling experience';h.get('setter-answer-calling_results').oninput();h.get('setter-discovery-decision').value='invite_trial';h.get('setter-discovery-decision').onchange();await submitForm(h,'setter-discovery-form');
 const request=h.state.requests.find(r=>r.path==='/api/employees/3/recruiting/discovery');assert(request);assert.equal(request.body.answers.calling_results,'B has contractor cold-calling experience');assert.equal(h.state.workflows[3].discovery.decision,'invite_trial');assert.equal(h.state.workflows[1].discovery.decision,'pending');assert.notEqual(h.state.candidates[2].stage,'Hired');
});

test('a conflicting worksheet can be copied then explicitly reloaded and saved at its fresh revision',async()=>{
 const h=harness();qualify(h);await h.open();await h.view('discovery');h.get('setter-answer-calling_results').value='Unsaved local interview notes';h.get('setter-answer-calling_results').oninput();
 h.state.workflows[1].revision=1;h.state.workflows[1].discovery.answers.calling_results='Other session saved verified results';await submitForm(h,'setter-discovery-form');assert.equal(h.get('setter-discovery-reload').hidden,false);assert.match(h.get('setter-discovery-status').textContent,/draft is kept/);await h.open();assert.equal(h.get('setter-answer-calling_results').value,'Unsaved local interview notes');
 await h.get('setter-discovery-copy-draft').onclick();assert.match(h.state.copied.at(-1),/Unsaved local interview notes/);await h.get('setter-discovery-reload').onclick();assert.equal(h.get('setter-answer-calling_results').value,'Unsaved local interview notes','declining discard keeps the draft');
 h.state.confirmResult=true;await h.get('setter-discovery-reload').onclick();assert.equal(h.get('setter-answer-calling_results').value,'Other session saved verified results');assert.equal(h.get('setter-discovery-reload').hidden,true);h.get('setter-answer-next_step').value='Owner reviewed the saved answer and will follow up.';h.get('setter-answer-next_step').oninput();await submitForm(h,'setter-discovery-form');
 const posts=h.state.requests.filter(r=>r.path==='/api/employees/1/recruiting/discovery');assert.equal(posts.at(-1).body.revision,1);assert.equal(h.state.workflows[1].revision,2);
});

test('trial tracking keeps dial sources separate and pays actual hours even below the 750-call target',async()=>{
 const h=harness();qualify(h);h.state.workflows[1].discovery.decision='invite_trial';await h.open();await h.view('trial');assert.equal(h.get('setter-trial-candidate').value,'1');
 for(const day of [1,2,3]){h.get('setter-day-'+day+'-date').value='2026-12-0'+(day+3);h.get('setter-day-'+day+'-hours').value='6';h.get('setter-day-'+day+'-self_reported_dials').value=day===3?'0':'100';}
 h.get('setter-day-1-crm_logged_dials').value='80';h.get('setter-day-1-provider_verified_dials').value='50';h.get('setter-day-1-verification_evidence').value='Provider call log exported and checked by Michael.';h.get('setter-day-1-meetings_booked').value='2';h.get('setter-day-1-notes').value='Clear opening; improve objection handling.';h.get('setter-day-1-hours').oninput();
 assert.match(h.get('setter-trial-estimate').textContent,/\$540.00 CAD/);assert.match(h.get('setter-trial-estimate').textContent,/150 dials/);await submitForm(h,'setter-trial-form');const request=h.state.requests.find(r=>r.path==='/api/employees/1/recruiting/trial');assert(request);assert.equal(request.body.days[0].self_reported_dials,100);assert.equal(request.body.days[0].crm_logged_dials,80);assert.equal(request.body.days[0].provider_verified_dials,50);assert.equal(h.state.workflows[1].trial.totals.dials,150);assert.equal(h.state.workflows[1].trial.totals.earnedPay,540);assert.match(h.state.workflows[1].trial.days[0].notes,/Clear opening/);
});

test('provider-verified trial calls require evidence before any write',async()=>{
 const h=harness();qualify(h);h.state.workflows[1].discovery.decision='invite_trial';await h.open();await h.view('trial');h.get('setter-day-1-date').value='2026-12-04';h.get('setter-day-1-hours').value='2';h.get('setter-day-1-provider_verified_dials').value='42';h.get('setter-day-1-hours').oninput();await submitForm(h,'setter-trial-form');assert.match(h.get('setter-trial-status').textContent,/Add evidence/);assert(!h.state.requests.some(r=>r.path.endsWith('/recruiting/trial')&&r.options.method==='POST'));
});

test('discovery booking uses a real returned slot, explicit agreement and the recruiting booking route',async()=>{
 const h=harness();qualify(h);await h.open();await h.view('discovery');h.get('setter-booking-date').value='2026-12-03';await h.get('setter-check-slots').onclick();h.get('setter-booking-slot').value='2026-12-04T00:00:00+00:00';h.get('setter-booking-email').value='setter@example.test';await h.get('setter-book-call').onclick();assert(!h.state.requests.some(r=>r.path.endsWith('/discovery-booking')));
 h.get('setter-booking-agreed').checked=true;await h.get('setter-book-call').onclick();const request=h.state.requests.find(r=>r.path==='/api/employees/1/recruiting/discovery-booking');assert(request);assert.equal(request.body.time_agreed,true);assert.equal(request.body.revision,0);assert(request.body.idempotency_key);assert.match(h.get('setter-booking-status').textContent,/Booked:/);assert.equal(h.get('setter-book-call').disabled,true);assert.equal(h.state.workflows[1].discovery.booking.state,'complete');
});

test('automation reports the actual paused or running worker and channel evidence without enabling it',async()=>{
 const h=harness();h.state.settings.automation={enabled:false,running:false,worker_connected:true,worker_state:'paused',channels:{Instagram:{state:'ready',checked_at:'2026-12-03T21:00:00Z',reason:''},Skool:{state:'blocked',checked_at:'2026-12-03T21:00:00Z',reason:'Michael is using Chrome'}},confirmed_outreach_count:2,reply_count:1,batch_limit:20};await h.open();await h.view('automation');let rendered=h.text(h.get('setter-automation-status'));assert.match(rendered,/Paused while Michael uses Chrome/);assert.match(rendered,/Connection verified/);assert.match(rendered,/blocked · Michael is using Chrome/);assert(!rendered.includes('Recruiting worker running'));
 h.state.settings.automation={...h.state.settings.automation,enabled:true,running:true,worker_state:'running',run_id:'verified-run-1'};await h.view('automation');rendered=h.text(h.get('setter-automation-status'));assert.match(rendered,/Recruiting worker running · verified-run-1/);assert(h.state.requests.every(r=>!r.options.method));
});
