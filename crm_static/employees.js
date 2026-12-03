(() => {
 const $=id=>document.getElementById(id),page=$('employees-page');if(!page)return;
 const fields=['name','role','stage','channel','profile_url','email','phone','location','experience','availability','compensation','next_step','notes'];
 const form=$('employee-form'),editor=$('employee-editor'),profile=$('employee-profile');
 let candidates=[],templates={},role='all',loadTicket=0,detailTicket=0,loading=false,editing=null,editorBaseline='',saving=false,current=null,activityBusy=false;
 const templateBaselines=new Map(),templateBusy=new Set(),drafts=new Map(),activityKeys=new Map();
 const setterPitch='Hey {{first_name}}, I’m Michael with Black Mountain Technologies and Black Mountain Dirt Works. We run ads for U.S. contractors and are looking for a Canada-based appointment setter. We provide lead lists, CRM, scripts and training. The paid trial is three days, six hours per day, at $30 CAD per actual hour worked: 18 planned hours, or $540 CAD. The target is 250 calls per day, 750 total; pay is not conditional on hitting that target. You’ll need your own phone and computer, and we’ll confirm the BMT calling setup before the trial. Open to a 10-minute call with me one evening between 5–8 p.m. Vancouver time?';
 const legacySetterPitch="Hey, I'm Michael with Black Mountain Technologies. We're looking for an appointment setter to help us connect with contractors about our advertising services. Are you open to a quick conversation about your outbound experience, availability and what you're looking for? We can discuss the responsibilities and compensation together.";
 const answerKeys=['canada_availability','calling_results','roleplay_opening','roleplay_objection','crm_followup','equipment_readiness','trial_confirmation','next_step'];
 const workflows=new Map(),worksheetDrafts=new Map(),bookingKeys=new Map();let view='recruiting',selectedSetter=null,workflowTicket=0,settings=null,workflowSaving=false,slotsTicket=0,eveningSlots=[],bookingFormCandidate=null;
 const field=name=>form.elements.namedItem(name);
 const title=role=>role==='setter'?'Setter':'Closer';
 const date=value=>{if(!value)return 'No activity yet';const time=new Date(value);return Number.isNaN(time.getTime())?'Date unavailable':time.toLocaleString('en-US',{timeZone:'Etc/GMT+7',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});};
 const message=c=>typeof c.latest_message==='string'?c.latest_message:c.latest_message?.text||'';
 const text=(tag,cls,value)=>el(tag,cls,value);
 function alertAt(id,message){const node=$(id);node.textContent=message||'';node.hidden=!message;}
 const fail=error=>alertAt('employees-error',error?.message||String(error));
 function profileError(error){alertAt('employee-profile-error',error?.message||String(error));}
 function formData(){return Object.fromEntries(fields.map(name=>[name,field(name).value]));}
 function editorDirty(){return JSON.stringify(formData())!==editorBaseline;}
 function invalidateList(){++loadTicket;loading=false;$('employees-refresh').disabled=false;}
 function upsert(candidate){invalidateList();const index=candidates.findIndex(c=>c.id===candidate.id);if(index<0)candidates.unshift(candidate);else candidates[index]=candidate;render();}
 function applyTemplates(next={}){
  if(next.setter===legacySetterPitch||next.setter==='')next={...next,setter:setterPitch};
  templates={...templates,...next};
  for(const role of ['setter','closer']){const node=$('employees-template-'+role),previous=templateBaselines.get(role),saved=templates[role]||'';if(node.value===(previous??''))node.value=saved;templateBaselines.set(role,saved);}
 }
 function render(){
  const counts=$('employees-counts');counts.replaceChildren();
  for(const [label,value]of [['Candidates',candidates.length],['Setters',candidates.filter(c=>c.role==='setter').length],['Closers',candidates.filter(c=>c.role==='closer').length],['Hired',candidates.filter(c=>c.stage==='Hired').length]]){const card=text('div','employee-count');card.append(text('strong','',String(value)),text('span','',label));counts.append(card);}
  const query=$('employees-search').value.trim().toLowerCase(),stage=$('employees-stage').value;
  const shown=candidates.filter(c=>(role==='all'||c.role===role)&&(!stage||c.stage===stage)&&(!query||[c.name,c.location,c.experience,c.channel,c.email,c.notes,c.next_step].join(' ').toLowerCase().includes(query)));
  $('employees-summary').textContent=shown.length+' of '+candidates.length+' candidates';
  const root=$('employees-list');root.replaceChildren();
  if(!shown.length){const empty=text('div','empty');empty.append(text('h2','',candidates.length?'No candidates match this view.':'Build your next team.'),text('p','',candidates.length?'Try another role, stage or search.':'Add someone you want to recruit, then keep their conversations and next steps here.'));root.append(empty);return;}
  for(const candidate of shown){const card=text('button','employee-card');card.type='button';card.setAttribute('aria-label','Open '+candidate.name);const top=text('div','employee-card-top');top.append(text('span','employee-role',title(candidate.role)),text('span','employee-stage'+(candidate.stage==='Hired'?' hired':''),candidate.stage));card.append(top,text('div','employee-card-name',candidate.name),text('div','employee-card-meta',[candidate.channel,candidate.location].filter(Boolean).join(' · ')),text('div','employee-card-message',message(candidate)||'No messages logged.'),text('div','employee-card-meta',date(candidate.last_activity_at)));const next=text('div','employee-card-next');next.append(text('strong','','Next step: '),text('span','',candidate.next_step||'Choose the next step.'));card.append(next);card.onclick=()=>openProfile(candidate.id);root.append(card);}
 }
 async function load(){
  const ticket=++loadTicket;loading=true;$('employees-refresh').disabled=true;alertAt('employees-error','');
  if(!candidates.length)$('employees-summary').textContent='Loading candidates…';
  try{const data=await api('/api/employees');if(ticket!==loadTicket)return;candidates=data.candidates||[];applyTemplates(data.templates);render();if(view!=='recruiting')await loadRecruiting();}
  catch(error){if(ticket===loadTicket)fail(error);}
  finally{if(ticket===loadTicket){loading=false;$('employees-refresh').disabled=false;}}
 }
 function closeEditor(){if(saving)return;if(editorDirty()&&!confirm('Discard unsaved candidate changes?'))return;editor.close();editing=null;}
 function openEditor(candidate=null){
  if(saving)return;++detailTicket;if(profile.open)profile.close();
  editing=candidate?{id:candidate.id,revision:candidate.revision}:null;
  for(const name of fields)field(name).value=candidate?.[name]??(name==='role'?(role==='closer'?'closer':'setter'):name==='stage'?'Sourced':name==='channel'?'Other':'');
  editorBaseline=JSON.stringify(formData());$('employee-editor-title').textContent=candidate?'Update '+candidate.name:'Add candidate';alertAt('employee-editor-error','');editor.showModal();field('name').focus();
 }
 form.onsubmit=async event=>{
  event.preventDefault();if(saving||!form.reportValidity())return;
  const values=formData(),previous=editing;saving=true;for(const name of fields)field(name).disabled=true;$('employee-editor-close').disabled=true;$('employee-editor-cancel').disabled=true;$('employee-editor-save').disabled=true;$('employee-editor-save').textContent='Saving…';alertAt('employee-editor-error','');
  try{const payload=previous?{...values,revision:previous.revision}:values;const result=await api('/api/employees'+(previous?'/'+previous.id:''),{method:previous?'PATCH':'POST',body:JSON.stringify(payload)});upsert(result.candidate);editorBaseline=JSON.stringify(formData());editor.close();editing=null;showProfile(result.candidate);alertAt('employee-profile-notice','Candidate saved.');}
  catch(error){alertAt('employee-editor-error',error.message);}
  finally{saving=false;for(const name of fields)field(name).disabled=false;$('employee-editor-close').disabled=false;$('employee-editor-cancel').disabled=false;$('employee-editor-save').disabled=false;$('employee-editor-save').textContent='Save candidate';}
 };
 function candidateDraft(candidate){if(!drafts.has(candidate.id)){const first=candidate.name.trim().split(/\s+/)[0]||candidate.name;const draft=(templates[candidate.role]||'').replace(/\{\{\s*first_name\s*\}\}|\{first_name\}/gi,()=>first).replace(/\{\{\s*name\s*\}\}|\{name\}|\[name\]/gi,()=>candidate.name);drafts.set(candidate.id,{outreach:draft,activity:'',kind:'reply'});}return drafts.get(candidate.id);}
 function rememberDraft(){if(!current)return;const d=candidateDraft(current);d.outreach=$('employee-outreach-draft').value;d.activity=$('employee-activity-text').value;d.kind=$('employee-activity-kind').value;}
 function renderProfile(candidate){
  $('employee-profile-title').textContent=candidate.name;$('employee-profile-role').textContent=title(candidate.role)+' · '+candidate.stage;
  const details=$('employee-profile-details');details.replaceChildren();const grid=text('dl','employee-profile-grid');
  for(const [label,value,wide]of [['Channel',candidate.channel],['Location',candidate.location],['Email',candidate.email],['Phone',candidate.phone],['Availability',candidate.availability],['Compensation',candidate.compensation],['Experience',candidate.experience,true],['Next step',candidate.next_step,true],['Profile notes',candidate.notes,true]]){const item=text('div',wide?'employee-profile-wide':'');item.append(text('dt','',label),text('dd','',value||'Not recorded'));grid.append(item);}details.append(grid);
  const link=$('employee-profile-link');let url;try{url=new URL(candidate.profile_url);}catch{}link.hidden=!url||!['https:','http:'].includes(url.protocol);if(!link.hidden)link.href=url.href;else link.removeAttribute('href');
  const d=candidateDraft(candidate);$('employee-outreach-draft').value=d.outreach;$('employee-activity-text').value=d.activity;$('employee-activity-kind').value=d.kind;
  const history=$('employee-activities');history.replaceChildren();const activities=[...(candidate.activities||[])].sort((a,b)=>(b.occurred_at||'').localeCompare(a.occurred_at||'')||Number(b.id)-Number(a.id));
  if(!activities.length)history.append(text('p','employees-summary','No activity logged. Copying a draft or opening a profile does not record contact.'));
  for(const activity of activities){const item=text('article','employee-activity');item.append(text('div','employee-activity-meta',[{outreach:'Sent DM',reply:'Reply received',note:'Note'}[activity.kind]||activity.kind,activity.channel,date(activity.occurred_at)].filter(Boolean).join(' · ')),text('p','employee-activity-text',activity.text));history.append(item);}
  $('employee-profile-workspace').hidden=false;$('employee-profile-edit').disabled=activityBusy;$('employee-profile-refresh').disabled=activityBusy;
  for(const id of ['employee-log-outreach','employee-log-activity'])$(id).disabled=activityBusy;
  $('employee-setter-screening').hidden=candidate.role!=='setter';if(candidate.role==='setter')loadScreening(candidate);
 }
 function showProfile(candidate){++detailTicket;current=candidate;alertAt('employee-profile-error','');alertAt('employee-profile-notice','');renderProfile(candidate);if(!profile.open)profile.showModal();}
 async function openProfile(id){
  if(activityBusy)return;rememberDraft();const ticket=++detailTicket;current=null;alertAt('employee-profile-error','');alertAt('employee-profile-notice','');$('employee-profile-title').textContent='Loading candidate…';$('employee-profile-details').replaceChildren();$('employee-profile-workspace').hidden=true;$('employee-profile-link').hidden=true;$('employee-profile-edit').disabled=true;if(!profile.open)profile.showModal();
  try{const data=await api('/api/employees/'+id);if(ticket!==detailTicket||!profile.open)return;current=data.candidate;renderProfile(current);}
  catch(error){if(ticket===detailTicket)profileError(error);}
 }
 function closeProfile(){if(activityBusy||workflowSaving)return;rememberDraft();++detailTicket;current=null;profile.close();}
 async function copy(value,noticeId){try{if(!value.trim())throw Error('Add a message before copying.');await navigator.clipboard.writeText(value);alertAt(noticeId,'Copied. Paste it into the channel yourself.');}catch(error){if(noticeId==='employee-profile-notice')profileError(error);else fail(error);}}
 async function recordActivity(kind){
  if(activityBusy||!current)return;rememberDraft();const candidate=current,draft=candidateDraft(candidate),value=kind==='outreach'?draft.outreach:draft.activity;
  if(!value.trim()){profileError(Error('Add the message or note before logging it.'));return;}
  const key=candidate.id+':'+kind,existing=activityKeys.get(key),identity=JSON.stringify([kind,value,candidate.channel]);
  const pending=existing?.identity===identity?existing:{identity,key:crypto.randomUUID()};activityKeys.set(key,pending);
  activityBusy=true;alertAt('employee-profile-error','');alertAt('employee-profile-notice','');renderProfile(candidate);
  try{const result=await api('/api/employees/'+candidate.id+'/activities',{method:'POST',body:JSON.stringify({kind,text:value,channel:candidate.channel,revision:candidate.revision,idempotency_key:pending.key})});
   rememberDraft();const latest=candidateDraft(candidate);if(kind==='outreach'&&latest.outreach===value)latest.outreach='';else if(kind!=='outreach'&&latest.activity===value)latest.activity='';activityKeys.delete(key);upsert(result.candidate);
   if(current?.id===candidate.id){current=result.candidate;renderProfile(current);alertAt('employee-profile-notice',kind==='outreach'?'Sent DM recorded. No message was sent by this page.':kind==='reply'?'Reply recorded.':'Note recorded.');}
  }catch(error){if(current?.id===candidate.id)profileError(error);}
  finally{activityBusy=false;if(current?.id===candidate.id)renderProfile(current);}
 }
 const clone=value=>JSON.parse(JSON.stringify(value));
 const bool=value=>value==='true'?true:value==='false'?false:null;
 const localDate=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Etc/GMT+7',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
 function workflowFrom(data){return data.workflow||data;}
 function storeWorkflow(workflow){
  const previous=workflows.get(Number(workflow.candidate_id));if(previous&&previous.revision>workflow.revision)return;
  workflows.set(Number(workflow.candidate_id),workflow);
  const id=Number(workflow.candidate_id),candidate=candidates.find(c=>c.id===id),existing=worksheetDrafts.get(id);
  if(!existing||!existing.dirty.size){const screen=workflow.screening||{},answers=screen.answers||{};
   worksheetDrafts.set(id,{revision:workflow.revision,screening:{answers:{based_in_canada:answers.based_in_canada??null,location:answers.location||candidate?.location||'',setter_experience:answers.setter_experience||candidate?.experience||'',availability:answers.availability||candidate?.availability||'',trial_terms_accepted:answers.trial_terms_accepted??null},source_evidence:{text:screen.source_evidence?.text||'',url:screen.source_evidence?.url||candidate?.profile_url||''}},answers:{...(workflow.discovery?.answers||{})},decision:workflow.discovery?.decision||'pending',days:[1,2,3].map(day=>({...{day,date:'',hours:0,self_reported_dials:0,crm_logged_dials:null,provider_verified_dials:null,verification_evidence:'',meetings_booked:0,notes:''},...(workflow.trial?.days||[]).find(d=>d.day===day)})),dirty:new Set()});
  }
  if(candidate&&workflow.candidate_revision!==undefined&&workflow.candidate_revision>=candidate.revision){candidate.revision=workflow.candidate_revision;if(workflow.candidate_stage)candidate.stage=workflow.candidate_stage;render();}
 }
 async function getWorkflow(id){const data=await api('/api/employees/'+id+'/recruiting');const workflow=workflowFrom(data);if(!Number.isInteger(Number(workflow.candidate_id)))throw Error('Recruiting worksheet unavailable. Refresh to retry.');storeWorkflow(workflow);return workflows.get(Number(id));}
 function screeningStatus(id){const workflow=workflows.get(Number(id));if(!workflow)return 'Screening not loaded.';return workflow.screening?.qualified?'Saved screening: ready for a discovery call.':'Screening incomplete: '+((workflow.screening?.missing||[]).join(', ')||'confirm the required answers.');}
 function renderScreening(id){
  const d=worksheetDrafts.get(Number(id));if(!d||current?.id!==Number(id))return;const a=d.screening.answers;
  for(const [node,value]of [['setter-screen-canada',a.based_in_canada],['setter-screen-trial',a.trial_terms_accepted]])$(node).value=value===null?'':String(value);
  for(const [node,value]of [['setter-screen-location',a.location],['setter-screen-experience',a.setter_experience],['setter-screen-availability',a.availability],['setter-screen-evidence',d.screening.source_evidence.text],['setter-screen-url',d.screening.source_evidence.url]])$(node).value=value||'';
  $('setter-screening-status').textContent=screeningStatus(id)+(d.dirty.has('screening')?' Unsaved screening edits.':'');$('setter-save-screening').disabled=workflowSaving;
 }
 async function loadScreening(candidate){
  if(workflows.has(candidate.id)){renderScreening(candidate.id);return;}$('setter-screening-status').textContent='Loading screening…';
  try{await getWorkflow(candidate.id);if(current?.id===candidate.id)renderScreening(candidate.id);}catch(error){if(current?.id===candidate.id)$('setter-screening-status').textContent=error.message;}
 }
 function captureScreening(){if(!current||!worksheetDrafts.has(current.id))return;const d=worksheetDrafts.get(current.id);d.screening={answers:{based_in_canada:bool($('setter-screen-canada').value),location:$('setter-screen-location').value,setter_experience:$('setter-screen-experience').value,availability:$('setter-screen-availability').value,trial_terms_accepted:bool($('setter-screen-trial').value)},source_evidence:{text:$('setter-screen-evidence').value,url:$('setter-screen-url').value}};d.dirty.add('screening');}
 function worksheetOptions(){
  const setters=candidates.filter(c=>c.role==='setter'),ready=setters.filter(c=>workflows.get(c.id)?.screening?.qualified),trials=setters.filter(c=>workflows.get(c.id)?.discovery?.decision==='invite_trial'||Number(workflows.get(c.id)?.trial?.totals?.hours)>0);
  for(const [node,choices]of [['setter-discovery-candidate',ready],['setter-trial-candidate',trials]]){const select=$(node),old=selectedSetter||Number(select.value);select.replaceChildren(new Option(choices.length?'Choose a setter':'No eligible candidates yet',''));for(const c of choices)select.add(new Option(c.name+' · '+c.stage,String(c.id)));select.value=choices.some(c=>c.id===old)?String(old):choices.length?String(choices[0].id):'';}
  $('setter-discovery-empty').textContent=ready.length?'Only setters with completed Canada, experience, availability and paid-trial screening are listed.':'Open a setter in Recruiting and complete their screening first.';
  $('setter-trial-empty').textContent=trials.length?'Your recorded trial decision controls this list. Worked hours remain available to record.':'Choose Proceed to paid trial after the discovery call to start tracking.';
  const select=view==='trial'?$('setter-trial-candidate'):$('setter-discovery-candidate');selectedSetter=Number(select.value)||null;renderWorksheet();
 }
 async function loadRecruiting(){
  const ticket=++workflowTicket;try{const data=await api('/api/employees/recruiting/settings');if(ticket!==workflowTicket)return;settings=data.settings||data;if(data.automation)settings.automation=data.automation;
   if(Array.isArray(data.workflows)){for(const workflow of data.workflows)storeWorkflow(workflow);}
   else if(view==='discovery'||view==='trial')await Promise.all(candidates.filter(c=>c.role==='setter').map(c=>getWorkflow(c.id)));
   if(ticket!==workflowTicket)return;worksheetOptions();renderAutomation();
  }catch(error){if(ticket===workflowTicket)fail(error);}
 }
 function changeView(next){if(workflowSaving)return;view=next;$('employees-view').value=next;for(const id of ['recruiting','discovery','trial','automation'])$('employees-'+id+'-view').hidden=id!==next;$('employees-add').hidden=next!=='recruiting';if(next!=='recruiting')loadRecruiting();}
 function selectedDraft(){return selectedSetter?worksheetDrafts.get(selectedSetter):null;}
 function renderWorksheet(){
  const d=selectedDraft(),w=workflows.get(selectedSetter),candidate=candidates.find(c=>c.id===selectedSetter);$('setter-discovery-workspace').hidden=view!=='discovery';$('setter-trial-workspace').hidden=!d||view!=='trial';if(!d||!w){for(const key of answerKeys)$('setter-answer-'+key).value='';$('setter-discovery-decision').value='pending';$('setter-booking-email').value='';$('setter-booking-agreed').checked=false;$('setter-booking-status').textContent='Choose a qualified candidate before booking or saving answers. The guide is available to read below.';setWorksheetBusy(workflowSaving);return;}
  if(view==='discovery'){for(const key of answerKeys)$('setter-answer-'+key).value=d.answers[key]||'';$('setter-discovery-decision').value=d.decision;
   if(bookingFormCandidate!==selectedSetter){bookingFormCandidate=selectedSetter;if(!$('setter-booking-date').value)$('setter-booking-date').value=localDate();$('setter-booking-email').value=candidate?.email||'';$('setter-booking-agreed').checked=false;$('setter-booking-slot').replaceChildren(new Option('Check evening availability',''));eveningSlots=[];}
   const booking=w.discovery||{};$('setter-booking-status').textContent=booking.booking?.state==='complete'&&booking.scheduledAt?'Scheduled: '+date(booking.scheduledAt)+(booking.zoomUrl?' · Zoom link ready':' · check booking status before confirming'):booking.booking?'Booking status: '+booking.booking.state+(booking.booking.error?' · '+booking.booking.error:''):'No discovery call booked.';
   $('setter-book-call').disabled=workflowSaving||!bookingAllowed();
  }
  if(view==='trial')renderTrial(d,w);
  setWorksheetBusy(workflowSaving);
 }
 function captureDiscovery(){const d=selectedDraft();if(!d)return;for(const key of answerKeys)d.answers[key]=$('setter-answer-'+key).value;d.decision=$('setter-discovery-decision').value;d.dirty.add('discovery');}
 function numberInput(label,id,value,{optional=false,max,step=1}={}){const wrap=text('label','',label),input=text('input','');input.id=id;input.type='number';input.min='0';input.step=String(step);if(max!==undefined)input.max=String(max);input.value=value===null&&optional?'':String(value??0);input.oninput=captureTrial;wrap.append(input);return wrap;}
 function renderTrial(d,w){
  const totals=$('setter-trial-totals');totals.replaceChildren();for(const [label,value]of [['Saved hours',w.trial?.totals?.hours??0],['Earned · CAD','$'+Number(w.trial?.totals?.earnedPay||0).toFixed(2)],['Dials · preferred source',w.trial?.totals?.dials??0],['Target',750]]){const box=text('div','employee-count');box.append(text('strong','',String(value)),text('span','',label));totals.append(box);}
  const root=$('setter-trial-days');root.replaceChildren();for(const day of d.days){const section=text('section','setter-trial-day');section.append(text('h3','','Day '+day.day),text('p','employees-summary','6 planned hours · target 250 calls · $30 CAD per actual hour'));
   const dateLabel=text('label','','Date'),input=text('input','');input.id='setter-day-'+day.day+'-date';input.type='date';input.value=day.date;input.oninput=captureTrial;dateLabel.append(input);section.append(dateLabel);
   const grid=text('div','setter-trial-grid');for(const [label,key,options]of [['Actual hours','hours',{max:6,step:.01}],['Self-reported dials','self_reported_dials',{}],['CRM-logged dials','crm_logged_dials',{optional:true}],['Provider-verified dials','provider_verified_dials',{optional:true}],['Meetings booked','meetings_booked',{}]])grid.append(numberInput(label,'setter-day-'+day.day+'-'+key,day[key],options));section.append(grid);
   for(const [label,key]of [['Provider verification evidence','verification_evidence'],['Call quality, coaching and next steps','notes']]){const wrap=text('label','',label),input=text('textarea','');input.id='setter-day-'+day.day+'-'+key;input.rows=3;input.maxLength=4000;input.value=day[key]||'';input.oninput=captureTrial;wrap.append(input);section.append(wrap);}root.append(section);
  }trialEstimate(d);
 }
 function captureTrial(){const d=selectedDraft();if(!d)return;d.days=d.days.map(day=>{const result={day:day.day,date:$('setter-day-'+day.day+'-date').value};for(const key of ['hours','self_reported_dials','crm_logged_dials','provider_verified_dials','meetings_booked']){const raw=$('setter-day-'+day.day+'-'+key).value;result[key]=raw===''&&['crm_logged_dials','provider_verified_dials'].includes(key)?null:Number(raw||0);}for(const key of ['verification_evidence','notes'])result[key]=$('setter-day-'+day.day+'-'+key).value;return result;});d.dirty.add('trial');trialEstimate(d);}
 function trialEstimate(d){const hours=d.days.reduce((sum,day)=>sum+Number(day.hours||0),0),dials=d.days.reduce((sum,day)=>sum+Number(day.provider_verified_dials??day.crm_logged_dials??day.self_reported_dials??0),0);$('setter-trial-estimate').textContent='Unsaved worksheet: '+hours.toFixed(2)+' actual hours · $'+(hours*30).toFixed(2)+' CAD earned · '+dials+' dials using one source per day. Pay does not depend on the 750-call target.';}
 async function saveWorksheet(kind,id){
  if(workflowSaving||!id)return;const d=worksheetDrafts.get(id);if(!d)return;
  const payload=kind==='screening'?clone(d.screening):kind==='discovery'?{answers:{...d.answers},decision:d.decision}:{days:clone(d.days)};payload.revision=d.revision;
  if(kind==='trial'&&payload.days.some(day=>day.provider_verified_dials!==null&&!day.verification_evidence.trim())){$('setter-trial-status').textContent='Add evidence for each provider-verified dial count.';return;}
  workflowSaving=true;const statusId='setter-'+kind+'-status';$(statusId).textContent='Saving…';setWorksheetBusy(true);
  try{const data=await api('/api/employees/'+id+'/recruiting/'+kind,{method:'POST',body:JSON.stringify(payload)}),w=workflowFrom(data);workflows.set(id,w);d.revision=w.revision;d.dirty.delete(kind);
   if(kind==='screening')d.screening={answers:clone(w.screening.answers),source_evidence:clone(w.screening.source_evidence)};else if(kind==='discovery'){d.answers={...w.discovery.answers};d.decision=w.discovery.decision;}else d.days=[1,2,3].map(day=>({...{day,date:'',hours:0,self_reported_dials:0,crm_logged_dials:null,provider_verified_dials:null,verification_evidence:'',meetings_booked:0,notes:''},...w.trial.days.find(row=>row.day===day)}));
   if(w.candidate_revision!==undefined){const c=candidates.find(c=>c.id===id);if(c&&w.candidate_revision>=c.revision){c.revision=w.candidate_revision;c.stage=w.candidate_stage||c.stage;render();}}
   $(statusId).textContent='Saved.';if(kind==='screening')renderScreening(id);worksheetOptions();
  }catch(error){$(statusId).textContent=error.message+' Your draft is kept.';if(error.status===409){$('setter-'+kind+'-copy-draft').hidden=false;$('setter-'+kind+'-reload').hidden=false;}}
  finally{workflowSaving=false;setWorksheetBusy(false);}
 }
 function bookingAllowed(){const w=workflows.get(selectedSetter),d=selectedDraft(),job=w?.discovery?.booking;return !!w?.screening?.qualified&&!d?.dirty.has('screening')&&!job?.busy&&!job?.reviewRequired&&job?.state!=='complete';}
 async function reloadWorksheet(kind,id){
  if(workflowSaving||!id)return;if(!confirm('Reload all saved screening, discovery and trial answers for this candidate? Copy your unsaved worksheet first if you need it. Unsaved changes will be replaced.'))return;
  workflowSaving=true;setWorksheetBusy(true);const status=$('setter-'+kind+'-status');status.textContent='Reloading saved answers…';
  try{const data=await api('/api/employees/'+id+'/recruiting');let saved=workflowFrom(data),known=workflows.get(id);if(known?.revision>saved.revision)saved=known;worksheetDrafts.delete(id);storeWorkflow(saved);for(const section of ['screening','discovery','trial']){$('setter-'+section+'-copy-draft').hidden=true;$('setter-'+section+'-reload').hidden=true;}if(current?.id===id)renderScreening(id);worksheetOptions();status.textContent='Saved answers reloaded. Your previous draft was replaced.';}
  catch(error){status.textContent=error.message+' Your draft is kept.';}
  finally{workflowSaving=false;setWorksheetBusy(false);}
 }
 async function copyWorksheet(kind,id){const d=worksheetDrafts.get(id);if(!d)return;try{await navigator.clipboard.writeText(JSON.stringify({...d,dirty:[...d.dirty]},null,2));$('setter-'+kind+'-status').textContent='Unsaved worksheet copied. You can now reload saved answers and compare them.';}catch(error){$('setter-'+kind+'-status').textContent=error.message;}}
 function setWorksheetBusy(busy){const hasCandidate=!!selectedDraft();for(const id of ['setter-screening-form','setter-discovery-form','setter-trial-form'])for(const input of $(id).querySelectorAll('input,select,textarea,button'))input.disabled=busy||(id!=='setter-screening-form'&&!hasCandidate);$('employees-view').disabled=busy;for(const id of ['setter-discovery-candidate','setter-trial-candidate'])$(id).disabled=busy;for(const id of ['setter-check-slots','setter-booking-date','setter-booking-slot','setter-booking-email','setter-booking-agreed'])$(id).disabled=busy||!hasCandidate;$('setter-book-call').disabled=busy||!bookingAllowed();}
 async function checkSlots(){
  if(!selectedSetter)return;const dateValue=$('setter-booking-date').value,ticket=++slotsTicket,id=selectedSetter;$('setter-booking-status').textContent='Checking the actual calendar…';
  try{const data=await api('/api/employees/recruiting/slots?date='+encodeURIComponent(dateValue));if(ticket!==slotsTicket||id!==selectedSetter||dateValue!==$('setter-booking-date').value)return;eveningSlots=data.slots||[];const select=$('setter-booking-slot');select.replaceChildren(new Option(eveningSlots.length?'Choose the agreed time':'No available times',''));for(const slot of eveningSlots)select.add(new Option(slot.localTime+' · Vancouver',slot.start));$('setter-booking-status').textContent=eveningSlots.length+' available 10-minute times · 5–8 p.m. Vancouver.';}
  catch(error){if(ticket===slotsTicket)$('setter-booking-status').textContent=error.message;}
 }
 async function bookDiscovery(){
  const d=selectedDraft(),w=workflows.get(selectedSetter);if(workflowSaving||!d||!bookingAllowed())return;const id=selectedSetter,start=$('setter-booking-slot').value,email=$('setter-booking-email').value.trim();
  if(!start||!eveningSlots.some(s=>s.start===start)||!email||!$('setter-booking-agreed').checked){$('setter-booking-status').textContent='Choose an available time, add their email and confirm they agreed to it.';return;}
  const identity=JSON.stringify([start,email]),old=bookingKeys.get(id),pending=old?.identity===identity?old:{identity,key:crypto.randomUUID()};bookingKeys.set(id,pending);workflowSaving=true;setWorksheetBusy(true);$('setter-booking-status').textContent='Booking the agreed call…';
  try{const data=await api('/api/employees/'+id+'/recruiting/discovery-booking',{method:'POST',body:JSON.stringify({revision:d.revision,start,email,time_agreed:true,idempotency_key:pending.key})}),saved=workflowFrom(data);workflows.set(id,saved);d.revision=saved.revision;storeWorkflow(saved);bookingKeys.delete(id);$('setter-booking-status').textContent=saved.discovery?.booking?.state==='complete'&&saved.discovery?.scheduledAt&&saved.discovery?.zoomUrl?'Booked: '+date(saved.discovery.scheduledAt)+' · Zoom link ready.':'Booking recorded. Check provider status before confirming it to the candidate.';}
  catch(error){$('setter-booking-status').textContent=error.message;try{const saved=await getWorkflow(id);if(selectedSetter===id&&saved.discovery?.booking)$('setter-booking-status').textContent=error.message+' Saved booking status: '+saved.discovery.booking.state+'. Review it before retrying.';}catch{}}
  finally{workflowSaving=false;setWorksheetBusy(false);}
 }
 function renderAutomation(){
  const root=$('setter-automation-status');root.replaceChildren();const a=settings?.automation||{},runId=a.worker_id||a.run_id||a.active_run?.id||(typeof a.active_run==='string'?a.active_run:''),workerState=a.worker_state||'',paused=a.enabled===false||a.paused===true||/paused|hold/i.test(workerState),running=!paused&&a.enabled===true&&(a.running===true||a.active_run?.state==='running')&&!!(runId||a.worker_connected);const label=a.attention?'Needs attention · '+a.attention:paused?(workerState==='paused'?'Paused while Michael uses Chrome. No recruiting DMs will be sent.':workerState||'Paused · recruiting automation is disabled.'):running?'Recruiting worker running'+(runId?' · '+runId:''):a.enabled===true?(workerState==='worker_not_connected'?'Enabled · recruiting worker is not connected.':'Enabled · waiting for a verified worker run.'):a.worker_connected===true?'Worker connected · not running.':'Manual mode · no recruiting worker is confirmed running.';root.append(text('p','employees-notice',label));
  const grid=text('div','employee-profile-grid');for(const [label,value]of [['Initial DM target',a.batch_limit??20],['Confirmed outreach',a.confirmed_outreach_count??'Not reported'],['Replies recorded',a.reply_count??'Not reported'],['Last recruiting check',a.last_check_at?date(a.last_check_at):'Not reported']]){const item=text('div','');item.append(text('dt','',label),text('dd','',String(value)));grid.append(item);}for(const channel of ['Instagram','Skool']){const status=a.channels?.[channel],checked=status?.checked_at||status?.last_checked_at,connected=status?.connected===true||status?.state==='ready',value=connected?'Connection verified'+(checked?' · '+date(checked):''):status?.reason?status.state.replaceAll('_',' ')+' · '+status.reason:status?.connected===false?'Not connected':'Not verified by this system';const item=text('div','');item.append(text('dt','',channel),text('dd','',value));grid.append(item);}root.append(grid,text('p','employees-summary','Opening profiles, copying drafts and recording messages do not start automation. Only verified, already-sent DMs count as outreach. Automation controls are owner-only; this view does not enable or resume a worker.'));
 }
 async function saveTemplate(role){
  if(templateBusy.has(role))return;const node=$('employees-template-'+role),value=node.value,button=$('employees-save-template-'+role),state=$('employees-template-state-'+role);templateBusy.add(role);button.disabled=true;state.textContent='Saving…';
  try{const data=await api('/api/employees/templates/'+role,{method:'POST',body:JSON.stringify({text:value})});invalidateList();applyTemplates({[role]:data.templates[role]});state.textContent=node.value===value?'Template saved.':'Template saved. You have newer unsaved edits.';}
  catch(error){state.textContent=error.message;}
  finally{templateBusy.delete(role);button.disabled=false;}
 }
 $('employees-refresh').onclick=load;$('employees-add').onclick=()=>openEditor();$('employees-search').oninput=render;$('employees-stage').onchange=render;
 for(const button of page.querySelectorAll('[data-employee-role]'))button.onclick=()=>{role=button.dataset.employeeRole;for(const b of page.querySelectorAll('[data-employee-role]')){b.classList.toggle('selected',b===button);b.setAttribute('aria-pressed',String(b===button));}render();};
 $('employee-editor-close').onclick=closeEditor;$('employee-editor-cancel').onclick=closeEditor;
 editor.addEventListener('cancel',event=>{event.preventDefault();closeEditor();});profile.addEventListener('cancel',event=>{event.preventDefault();closeProfile();});
 $('employee-profile-close').onclick=closeProfile;$('employee-profile-edit').onclick=()=>{if(current&&!activityBusy)openEditor(current);};$('employee-profile-refresh').onclick=()=>{if(current)openProfile(current.id);};
 for(const id of ['employee-outreach-draft','employee-activity-text'])$(id).oninput=rememberDraft;$('employee-activity-kind').onchange=rememberDraft;
 $('employee-copy-draft').onclick=()=>copy($('employee-outreach-draft').value,'employee-profile-notice');$('employee-log-outreach').onclick=()=>recordActivity('outreach');$('employee-log-activity').onclick=()=>recordActivity($('employee-activity-kind').value);
 for(const role of ['setter','closer'])$('employees-save-template-'+role).onclick=()=>saveTemplate(role);
 for(const [role,query]of [['setter','appointment setter contractor marketing'],['closer','remote sales closer marketing agency']])$('employees-copy-'+role+'-search').onclick=()=>copy(query,'employees-notice');
 $('employees-view').onchange=()=>changeView($('employees-view').value);
 for(const id of ['setter-screen-canada','setter-screen-trial','setter-screen-location','setter-screen-experience','setter-screen-availability','setter-screen-evidence','setter-screen-url']){$(id).oninput=captureScreening;$(id).onchange=captureScreening;}
 $('setter-screening-form').onsubmit=event=>{event.preventDefault();if(current&&$('setter-screening-form').reportValidity()){captureScreening();return saveWorksheet('screening',current.id);}};
 $('setter-open-discovery').onclick=()=>{if(!current)return;const id=current.id;if(!workflows.get(id)?.screening?.qualified){$('setter-screening-status').textContent='Save the required screening answers before booking a discovery call.';return;}closeProfile();selectedSetter=id;changeView('discovery');};
 for(const key of answerKeys)$('setter-answer-'+key).oninput=captureDiscovery;$('setter-discovery-decision').onchange=captureDiscovery;
 $('setter-discovery-form').onsubmit=event=>{event.preventDefault();if($('setter-discovery-form').reportValidity()){captureDiscovery();return saveWorksheet('discovery',selectedSetter);}};
 $('setter-trial-form').onsubmit=event=>{event.preventDefault();if($('setter-trial-form').reportValidity()){captureTrial();return saveWorksheet('trial',selectedSetter);}};
 for(const id of ['setter-discovery-candidate','setter-trial-candidate'])$(id).onchange=()=>{selectedSetter=Number($(id).value)||null;++slotsTicket;renderWorksheet();};
 $('setter-check-slots').onclick=checkSlots;$('setter-booking-date').onchange=()=>{++slotsTicket;eveningSlots=[];$('setter-booking-slot').replaceChildren(new Option('Check evening availability',''));};$('setter-book-call').onclick=bookDiscovery;
 $('setter-copy-campaign').onclick=async()=>{await copy(setterPitch,'employees-notice');$('setter-automation-notice').textContent='Approved setter pitch copied. Personalize the name and send it through the verified channel yourself.';};
 for(const kind of ['screening','discovery','trial']){$('setter-'+kind+'-reload').onclick=()=>reloadWorksheet(kind,kind==='screening'?current?.id:selectedSetter);$('setter-'+kind+'-copy-draft').onclick=()=>copyWorksheet(kind,kind==='screening'?current?.id:selectedSetter);}
 document.addEventListener('crm-employees-open',load);window.BMTEmployees={open:load,setterPitch};if(location.hash==='#employees')load();
})();
