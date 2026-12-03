const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),{randomUUID}=require('node:crypto');
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};
const markup=fs.readFileSync('crm_templates/employees.html','utf8'),script=fs.readFileSync('crm_static/employees.js','utf8');
const candidate=(id,name,role='setter',stage='Sourced')=>({id,name,role,stage,channel:'Instagram',profile_url:'https://www.instagram.com/candidate'+id+'/',email:'',phone:'',location:'Vancouver',experience:'Contractor marketing',availability:'',compensation:'',next_step:'Ask about their experience',notes:'',revision:0,created_at:'2026-12-03T18:00:00Z',updated_at:'2026-12-03T18:00:00Z',last_activity_at:null,latest_message:null,activities:[]});
function harness({hash='#prospects'}={}){
 class Element{
  constructor(tag='div'){this.tag=tag;this.children=[];this.value='';this.hidden=false;this.disabled=false;this.open=false;this.dataset={};this.attrs={};this.classes=new Set();this.classList={toggle:(name,value)=>value?this.classes.add(name):this.classes.delete(name)};}
  append(...children){this.children.push(...children);}replaceChildren(...children){this.children=children;this.textContent='';}setAttribute(k,v){this.attrs[k]=v;}removeAttribute(k){delete this.attrs[k];if(k==='href')delete this.href;}showModal(){this.open=true;}close(){this.open=false;}focus(){}addEventListener(type,fn){this['on'+type]=fn;}reportValidity(){return true;}
 }
 const nodes=new Map([...markup.matchAll(/\bid="([^"]+)"/g)].map(m=>[m[1],Object.assign(new Element(),{id:m[1]})]));
 const get=id=>nodes.get(id),el=(tag,cls,value)=>Object.assign(new Element(tag),{className:cls||'',textContent:value??''});
 const roleButtons=['all','setter','closer'].map(role=>{const e=new Element('button');e.dataset.employeeRole=role;return e;});get('employees-page').querySelectorAll=selector=>selector==='[data-employee-role]'?roleButtons:[];
 const fieldNames=['name','role','stage','channel','profile_url','email','phone','location','experience','availability','compensation','next_step','notes'];
 const fields=Object.fromEntries(fieldNames.map(name=>[name,Object.assign(new Element('input'),{name})]));get('employee-form').elements={namedItem:name=>fields[name]};
 get('employee-activity-kind').value='reply';
 const handlers={},state={requests:[],copied:[],confirmations:[],intercept:null,candidates:[candidate(1,'Alex Setter'),candidate(2,'Casey Closer','closer','Interview booked'),candidate(3,'Jamie Setter','setter','Hired')],templates:{setter:'Hey {{first_name}}, would you like to talk about setting meetings?',closer:'Hey {{name}}, interested in a closer role?'},idempotency:new Map()};
 const responseCandidate=c=>structuredClone(c);
 function process(path,options={},body){
  if(path==='/api/employees'&&!options.method)return {candidates:state.candidates.map(({activities,...c})=>structuredClone(c)),templates:{...state.templates}};
  if(path==='/api/employees'&&options.method==='POST'){const c={...candidate(Math.max(...state.candidates.map(c=>c.id))+1,body.name,body.role,body.stage),...body,revision:0};state.candidates.push(c);return {candidate:responseCandidate(c)};}
  if(path.startsWith('/api/employees/templates/')){const role=path.split('/').at(-1);state.templates[role]=body.text;return {templates:{...state.templates}};}
  const id=Number(path.split('/')[3]),c=state.candidates.find(c=>c.id===id);assert(c,'known candidate');
  if(path.endsWith('/activities')){
   const previous=state.idempotency.get(body.idempotency_key);if(previous)return {candidate:responseCandidate(c)};
   if(body.revision!==c.revision)throw Object.assign(Error('Candidate changed. Refresh before saving.'),{status:409});
   const activity={id:c.activities.length+1,kind:body.kind,text:body.text,channel:body.channel,occurred_at:'2026-12-03T19:00:00Z'};c.activities.push(activity);c.revision++;c.last_activity_at=activity.occurred_at;c.latest_message=body.kind==='note'?c.latest_message:activity;if(body.kind==='outreach'&&c.stage==='Sourced')c.stage='Contacted';if(body.kind==='reply')c.stage='Replied';state.idempotency.set(body.idempotency_key,activity);return {candidate:responseCandidate(c)};
  }
  if(options.method==='PATCH'){if(body.revision!==c.revision)throw Object.assign(Error('Candidate changed. Refresh before saving.'),{status:409});Object.assign(c,body,{revision:c.revision+1});}
  return {candidate:responseCandidate(c)};
 }
 const api=async(path,options={})=>{const body=options.body?JSON.parse(options.body):undefined;state.requests.push({path,options,body});const value=state.intercept?.(path,options,body,()=>process(path,options,body));return await(value===undefined?process(path,options,body):value);};
 const ctx={console,URL,Date,Intl,crypto:{randomUUID},el,api,location:{hash},navigator:{clipboard:{async writeText(value){state.copied.push(value);}}},confirm:message=>{state.confirmations.push(message);return false;},document:{getElementById:get,addEventListener:(type,fn)=>handlers[type]=fn},window:{}};
 vm.createContext(ctx);vm.runInContext(script,ctx);
 const text=node=>(node?.textContent||'')+(node?.children||[]).map(text).join(' ');
 const cards=()=>get('employees-list').children.filter(c=>c.className==='employee-card');
 return {state,get,fields,roleButtons,text,cards,ctx,async open(){await handlers['crm-employees-open']();},async profile(id){const card=cards().find(card=>card.attrs['aria-label']==='Open '+state.candidates.find(c=>c.id===id).name);assert(card);await card.onclick();},async submit(){await get('employee-form').onsubmit({preventDefault(){}});}};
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
