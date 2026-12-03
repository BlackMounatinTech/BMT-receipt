(() => {
 const $=id=>document.getElementById(id),page=$('employees-page');if(!page)return;
 const fields=['name','role','stage','channel','profile_url','email','phone','location','experience','availability','compensation','next_step','notes'];
 const form=$('employee-form'),editor=$('employee-editor'),profile=$('employee-profile');
 let candidates=[],templates={},role='all',loadTicket=0,detailTicket=0,loading=false,editing=null,editorBaseline='',saving=false,current=null,activityBusy=false;
 const templateBaselines=new Map(),templateBusy=new Set(),drafts=new Map(),activityKeys=new Map();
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
  try{const data=await api('/api/employees');if(ticket!==loadTicket)return;candidates=data.candidates||[];applyTemplates(data.templates);render();}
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
 }
 function showProfile(candidate){++detailTicket;current=candidate;alertAt('employee-profile-error','');alertAt('employee-profile-notice','');renderProfile(candidate);if(!profile.open)profile.showModal();}
 async function openProfile(id){
  if(activityBusy)return;rememberDraft();const ticket=++detailTicket;current=null;alertAt('employee-profile-error','');alertAt('employee-profile-notice','');$('employee-profile-title').textContent='Loading candidate…';$('employee-profile-details').replaceChildren();$('employee-profile-workspace').hidden=true;$('employee-profile-link').hidden=true;$('employee-profile-edit').disabled=true;if(!profile.open)profile.showModal();
  try{const data=await api('/api/employees/'+id);if(ticket!==detailTicket||!profile.open)return;current=data.candidate;renderProfile(current);}
  catch(error){if(ticket===detailTicket)profileError(error);}
 }
 function closeProfile(){if(activityBusy)return;rememberDraft();++detailTicket;current=null;profile.close();}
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
 document.addEventListener('crm-employees-open',load);window.BMTEmployees={open:load};if(location.hash==='#employees')load();
})();
