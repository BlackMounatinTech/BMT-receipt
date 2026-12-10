const $ = q => document.querySelector(q);
const form = $('#lead-form'), modal = $('#editor');
const reviewBookingButton=document.createElement('button');reviewBookingButton.id='review-lead-booking';reviewBookingButton.type='button';reviewBookingButton.className='book-button';reviewBookingButton.textContent='Review unfinished booking';reviewBookingButton.hidden=true;$('#book-appointment').after(reviewBookingButton);
let pipeline = ['outreach','email-outreach','customers','employees','calendar','followups','stats','system','sales-call','onboarding','practice','procedures','scripts','vision'].includes(location.hash.slice(1)) ? location.hash.slice(1) : 'prospects';
let inboxRows=[], inboxView='replies', inboxRefreshBusy=false, inboxRefreshQueued=false, inboxRefreshPromise=null, outreachRevealId=null;
let leads = [], view = 'open', prospectTier = 'all', editing = null, baseline = '', busy = false, loadTicket = 0, editorTicket = 0;
let crmRefreshNeeded = false;
const followupPending = new Set(), followupRefreshRequired = new Set(), followupErrors = new Map();
const el = (tag, cls, text) => { const n = document.createElement(tag); n.className = cls; if (text != null) n.textContent = text; return n; };
const today = () => new Intl.DateTimeFormat('en-CA', {timeZone:'Etc/GMT+7', year:'numeric', month:'2-digit', day:'2-digit'}).format(new Date());
const closed = lead => ['Won', 'Lost'].includes(lead.status);
const needsFollowup = lead => !closed(lead) && lead.status!=='Call booked' && (lead.status==='Follow-up' || !!lead.follow_up);
const tierOf = lead => Number(lead.prospect_tier) === 1 ? 1 : 2;
const field = name => form.elements.namedItem(name);
const snapshot = () => JSON.stringify(Object.fromEntries(new FormData(form)));
function apiUnavailable(response, options = {}, unreadable = false) {
  const writing = !['GET','HEAD'].includes((options.method || 'GET').toUpperCase());
  const status = response?.status;
  const detail = status >= 400 ? `CRM temporarily unavailable (HTTP ${status}).` : unreadable ? 'CRM returned an unreadable response.' : 'Could not reach the CRM.';
  const error = Error(detail + (writing ? ' Your change may already be saved. Refresh to check before trying again.' : ' Wait a moment, then refresh.'));
  error.status = status; error.uncertain = writing;
  return error;
}
async function readAPIResponse(response, options = {}) {
  let data;
  try { data = JSON.parse(await response.text()); }
  catch { throw apiUnavailable(response, options, true); }
  if (!response.ok) {
    if (response.status >= 500) throw apiUnavailable(response, options);
    const error = Error(data?.error || 'Could not complete this request. Refresh and try again.');
    error.status = response.status; error.uncertain = false; throw error;
  }
  return data;
}
async function api(path, options = {}) {
  let response;
  try { response = await fetch(path, {...options, headers: {'Content-Type':'application/json', 'X-CSRF-Token':$('meta[name=csrf]').content, ...options.headers}}); }
  catch { throw apiUnavailable(null, options); }
  return readAPIResponse(response, options);
}
function markCRMStale() { crmRefreshNeeded = true; ++loadTicket; workspaceLoading=null; }
function prospectNotePreview(note) {
  const lines=(note?.text||'').split(/\r?\n/).map(line=>line.trim()).filter(Boolean);
  const rationale=lines.find(line=>/^Owner decision \/ rationale:/i.test(line));
  let text=(rationale?rationale.replace(/^Owner decision \/ rationale:\s*/i,''):lines.find(line=>!/^Phone:\s*/i.test(line))||lines[0]||'').split(/\s+[—–-]\s+/)[0].trim();
  text=text.replace(/^call\s+back\b/i,'Callback');
  if(!text)return '';
  text=text[0].toUpperCase()+text.slice(1);
  if(text.length>110)return text.slice(0,110).replace(/\s+\S*$/,'').trimEnd()+'…';
  return /[.!?…]$/.test(text)?text:text+'.';
}
function applySavedLead(lead) {
  if(!lead)return;
  ++loadTicket;workspaceLoading=null;
  const index=leads.findIndex(row=>row.id===lead.id);
  if(index<0)leads.unshift(lead);else leads[index]=lead;
  document.dispatchEvent(new Event('crm-leads-updated'));
  render();
}
async function refreshProspect(id) {
  if(followupPending.has(id))return;
  followupPending.add(id);render();
  try {
    const data=await api('/api/leads/'+id),lead=data.lead;
    if(!lead)throw Error('This prospect is no longer available. Refresh the CRM.');
    followupRefreshRequired.delete(id);followupErrors.delete(id);applySavedLead(lead);
  } catch(error) {followupErrors.set(id,error.message);}
  finally {followupPending.delete(id);render();}
}
async function completeProspectFollowup(lead) {
  if(followupPending.has(lead.id)||followupRefreshRequired.has(lead.id))return;
  followupPending.add(lead.id);followupErrors.delete(lead.id);render();
  try {
    const data=await api(`/api/leads/${lead.id}/followup-complete`,{method:'POST',body:JSON.stringify({revision:lead.revision})});
    applySavedLead(data.lead);$('#sync').textContent='Follow-up completed. Your latest note is unchanged.';
  } catch(error) {
    followupErrors.set(lead.id,error.message);
    if(error.uncertain||error.status===409)followupRefreshRequired.add(lead.id);
  } finally {followupPending.delete(lead.id);render();}
}
function render() {
  $('#leads-page').classList.toggle('outreach-workspace',pipeline==='outreach');
  const root = $('#lead-list');
  const query = $('#search').value.trim().toLowerCase();
  const source=pipeline==='outreach'?inboxRows:leads;
  const pool = source.filter(l => pipeline === 'followups' ? !l.is_test && !['Prospect','Outreach','Archived'].includes(l.stage) && (!!l.follow_up || l.status==='Follow-up') && !closed(l) && l.status !== 'Call booked' : pipeline === 'outreach' ? true : pipeline === 'customers' ? l.status === 'Won' : (l.stage === 'Prospect' || closed(l)) && l.status !== 'Call booked');
  if(pipeline==='followups')pool.sort((a,b)=>a.company.localeCompare(b.company));
  let shown = pool.filter(l => (['customers','followups','outreach'].includes(pipeline) ? true : view === 'open' ? !closed(l) : view === 'new' ? !l.is_test && !closed(l) && !l.seen_at : view === 'due' ? !l.is_test && needsFollowup(l) : closed(l)) && (!query || [l.company,l.contact,l.phone,l.email,l.need,l.location,l.instagram,l.contact_method,l.contact_account].join(' ').toLowerCase().includes(query)));
  const activeProspects = leads.filter(l=>!l.is_test && l.stage==='Prospect' && !closed(l) && l.status!=='Call booked');
  $('#prospect-tiers').hidden = pipeline !== 'prospects' || view === 'closed';
  for(const [value,label] of [['all','All active'],['1','Tier 1 · Ready to book'],['2','Tier 2 · Nurture']]) {
    const button = $('#prospect-tier-'+value);
    button.textContent = label+' ('+activeProspects.filter(l=>value==='all'||tierOf(l)===Number(value)).length+')';
    button.classList.toggle('selected',prospectTier===value);button.setAttribute('aria-pressed',String(prospectTier===value));
  }
  if(pipeline==='prospects' && view!=='closed') {
    shown=shown.filter(l=>prospectTier==='all'||tierOf(l)===Number(prospectTier));
    shown.sort((a,b)=>tierOf(a)-tierOf(b)||a.company.localeCompare(b.company));
  }
  $('#outreach-total').hidden = pipeline !== 'outreach';
  $('#outreach-playbook').hidden = pipeline !== 'outreach';
  $('#outreach-filters').hidden = pipeline !== 'outreach';
  $('#outreach-inbox-tabs').hidden = pipeline !== 'outreach';
  $('#outreach-freshness').hidden = pipeline !== 'outreach';
  $('#outreach-check-now').hidden = true;
  if(pipeline==='outreach') shown=shown.filter(l=>OutreachList.bucket(l,inboxView));
  if(pipeline==='outreach') shown=OutreachList.select(shown, {
    platform:$('#outreach-platform').value,status:$('#outreach-status').value,
    from:$('#outreach-from').value,to:$('#outreach-to').value,sort:$('#outreach-sort').value
  });
  const fresh = activeProspects.filter(l => !l.seen_at).length;
  $('#new-count').textContent = fresh || '';
  $('#pipeline-title').textContent = pipeline === 'followups' ? 'Follow-ups' : pipeline === 'outreach' ? 'Outreach' : pipeline === 'customers' ? 'Customers' : 'Active prospects';
  $('#lead-filters').hidden = pipeline !== 'prospects';
  $('#prospects-purpose').hidden = pipeline !== 'prospects';
  $('#summary').textContent = pipeline === 'followups' ? `${pool.length} follow-ups` : pipeline === 'outreach' ? `${shown.length} of ${pool.length} conversations · ${pool.filter(l=>l.new_reply).length} new replies · ${pool.filter(l=>l.conversation_state==='Needs reply').length} need reply` : pipeline === 'customers' ? `${pool.filter(l=>!l.is_test).length} customers${pool.some(l=>l.is_test)?' · '+pool.filter(l=>l.is_test).length+' test record(s)':''}` : `${pool.filter(l=>!l.is_test&&!closed(l)).length} active · ${pool.filter(l=>!l.is_test&&needsFollowup(l)).length} to follow up`;
  if(pipeline==='followups'){window.BMTFollowups?.open(root);return;}
  if(pipeline==='outreach'){
    $('#summary').textContent=`${pool.filter(l=>l.new_reply).length} new replies · ${pool.filter(l=>l.conversation_state==='Needs reply').length} need reply · ${pool.filter(l=>l.outreach_archived).length} in old outreach`;
    OutreachInboxTable.render(shown,{key:JSON.stringify([inboxView,query,...['outreach-platform','outreach-status','outreach-from','outreach-to','outreach-sort'].map(id=>$('#'+id).value)]),revealId:outreachRevealId,open:openLead,pushed:async listId=>{await load();$('#outreach-freshness').textContent='Added to Calling → '+OutreachList.callListName(listId)+'. Details and call context were carried over.';}});
    if(shown.some(l=>l.id===outreachRevealId))outreachRevealId=null;
    return;
  }
  root.replaceChildren();
  if (!shown.length) {
    const box = el('div', 'empty');
    box.append(el('h2','',!leads.length ? 'Add your first lead.' : 'Nothing here right now.'),el('p','',!leads.length ? 'Put in their details and a few notes. Your closer can take it from there.' : 'Try another filter or search.'));
    root.append(box);
  }
  for (const lead of shown) {
    const row = el('button','lead-row'); row.type = 'button';
    const left = el('div','lead-main'), name = el('div','company');
    if (lead.stage !== 'Outreach' && !lead.seen_at && !closed(lead)) name.append(el('span','new-dot'));
    name.append(document.createTextNode(lead.company));
    const contact = lead.phone || lead.email || (lead.instagram ? '@'+lead.instagram.split('/').filter(Boolean).at(-1) : '');
    left.append(name,el('div','sub',[lead.location,lead.contact,contact].filter(Boolean).join(' · ') || 'Open to view details'));
    if(pipeline==='prospects' && !closed(lead)) {
      left.append(el('span','badge prospect-tier tier-'+tierOf(lead),'Tier '+tierOf(lead)+' · '+(tierOf(lead)===1?'Ready to book':'Nurture')));
      if(lead.meeting_followup_reason)left.append(el('div','contact-trail meeting-followup-reason',lead.meeting_followup_reason==='reschedule_pending'?'Awaiting a new meeting time':'Missed meeting · follow up'));
    }
    if (lead.contact_method) left.append(el('div','contact-trail',[lead.contact_method,lead.contact_account ? 'from '+(['Instagram DM','Facebook DM'].includes(lead.contact_method)?'@':'')+lead.contact_account.replace(/^@/,'') : '',pipeline === 'outreach' ? '' : (lead.last_contacted_at ? OutreachList.label(lead.last_contacted_at) : '')].filter(Boolean).join(' · ')));
    if(pipeline==='outreach') {
      if(lead.new_reply) name.prepend(el('span','reply-dot'));
      if(lead.last_message) left.append(el('div','message-preview',(lead.last_message.direction==='inbound'?'Them: ':'You: ')+lead.last_message.text));
      left.append(el('div','contact-trail','Latest activity: '+activityLabel(lead.last_activity_at)));
      left.append(el('div','contact-date'+(OutreachList.day(lead.last_contacted_at)?'':' unknown'),'Last contacted: '+OutreachList.label(lead.last_contacted_at)));
      left.append(el('div','sub','Added: '+OutreachList.label(lead.created_at)));
    }
    const right = el('div','lead-right');
    if(pipeline==='outreach') {
      if(lead.new_reply) right.append(el('span','badge new-reply','New reply'));
      right.append(el('span','badge'+(lead.conversation_state==='Needs reply'?' needs-reply':''),lead.conversation_state));
    }
    right.append(el('span','badge' + (lead.status === 'Call booked' ? ' booked' : lead.status === 'Won' ? ' won' : ''),lead.is_test?'Test · excluded from totals':pipeline==='outreach'?(lead.contact_method||'Platform not recorded'):pipeline==='prospects'&&lead.status==='Follow-up'?'Follow-up needed':lead.status),el('span','chevron','›'));
    if(pipeline==='prospects'&&!closed(lead)&&lead.latest_note)row.append(left,el('div','contact-trail prospect-note-preview',prospectNotePreview(lead.latest_note)),right);
    else row.append(left,right);
    row.onclick = () => pipeline==='customers' ? window.BMTCustomerProfile.open(lead.id) : openLead(lead);
    if(pipeline==='prospects'&&!closed(lead)) {
      const card=el('article','prospect-card');card.dataset.leadId=String(lead.id);row.className+=' prospect-open'+(lead.latest_note?' has-note-preview':'');card.append(row);
      const actions=el('div','prospect-next-actions');
      if(!lead.is_test&&(lead.follow_up||lead.status==='Follow-up')) {
        const done=el('button','prospect-followup-done',followupPending.has(lead.id)?'Saving…':'Followed up');done.type='button';done.disabled=followupPending.has(lead.id)||followupRefreshRequired.has(lead.id);done.onclick=()=>completeProspectFollowup(lead);actions.append(done);
      }
      if(followupErrors.has(lead.id)){const error=el('p','prospect-followup-error',followupErrors.get(lead.id));error.setAttribute('role','alert');actions.append(error);}
      if(followupRefreshRequired.has(lead.id)){const refresh=el('button','','Refresh prospect');refresh.type='button';refresh.disabled=followupPending.has(lead.id);refresh.onclick=()=>refreshProspect(lead.id);actions.append(refresh);}
      if(actions.children.length)card.append(actions);
      root.append(card);
    } else root.append(row);
  }
}
function activityLabel(value) {
  if(!value) return 'Not recorded';
  if(value.length===10) return OutreachList.label(value);
  const date=new Date(value);return Number.isNaN(date.getTime())?'Not recorded':new Intl.DateTimeFormat('en-US',{timeZone:'America/Vancouver',dateStyle:'medium',timeStyle:'short'}).format(date)+' Vancouver';
}
function refreshInbox({fresh=false}={}) {
  if(inboxRefreshBusy){if(fresh)inboxRefreshQueued=true;return inboxRefreshPromise;}
  inboxRefreshBusy=true;
  inboxRefreshPromise=(async()=>{
    let refreshed=false;
    try{
      do{
        inboxRefreshQueued=false;
        try{
          const data=await api('/api/outreach-inbox?compact=1');inboxRows=data.conversations;
          $('#outreach-total-count').textContent=OutreachList.contactedCount(inboxRows).toLocaleString();
          $('#outreach-check-now').hidden=true;
          $('#outreach-freshness').textContent='Saved outreach conversations. Open Email Outreach for campaign activity and email replies.';
          if(pipeline==='outreach'&&location.hash==='#outreach')render();refreshed=true;
        }catch(e){$('#outreach-freshness').textContent='Could not refresh conversations: '+e.message;refreshed=false;}
      }while(inboxRefreshQueued);
      return refreshed;
    }finally{inboxRefreshBusy=false;inboxRefreshPromise=null;}
  })();
  return inboxRefreshPromise;
}
let onboardingAppointments=[], loadedWorkspace=null, workspaceLoading=null;
function mainWorkspace(){
  const name=location.hash.slice(1);
  if(['customers','calendar','prospects'].includes(name))return name;
  return ['calling','called','booked','booking','followups','outreach','email-outreach','employees','stats','system','sales-call','onboarding','practice','procedures','scripts','vision'].includes(name)?null:'prospects';
}
async function load() {
  const section=mainWorkspace();
  if(!section){
    if(location.hash==='#outreach')return refreshInbox({fresh:true});
    if(location.hash==='#followups')render();
    return true;
  }
  const ticket=++loadTicket;workspaceLoading=section;
  try {
    const [next,nextAppointments]=await Promise.all([api('/api/leads?view='+section),
      section==='calendar'?api('/api/sales-close/appointments'):Promise.resolve({appointments:[]})]);
    if(ticket!==loadTicket||mainWorkspace()!==section)return false;
    leads=next.leads;onboardingAppointments=nextAppointments.appointments;loadedWorkspace=section;
    if(section==='calendar')renderCalendar();else render();
    crmRefreshNeeded=false;document.dispatchEvent(new Event('crm-leads-updated'));$('#error').hidden=true;$('#sync').textContent='Saved on your shared CRM.';return true;
  } catch(e) { if(ticket===loadTicket){$('#error').textContent=e.message;$('#error').hidden=false;}return false; }
  finally {if(ticket===loadTicket)workspaceLoading=null;}
}

function callFields() {
  const booked = !!editing && field('status').value === 'Call booked';
  const phoneBooking=editing?.booking_mode==='phone';
  const bookedOption=Array.from(field('status').options).find(option=>option.value==='Call booked');
  if(bookedOption)bookedOption.disabled=editing?.status!=='Call booked';
  $('#appointment-zoom-field').hidden=phoneBooking;field('zoom_url').disabled=phoneBooking;
  const callback=$('#appointment-callback');callback.hidden=!booked||!phoneBooking;
  field('booking_phone').disabled=callback.hidden;field('booking_phone').required=!callback.hidden;
  $('#call-fields').hidden = !booked;
  field('call_date').required = booked; field('call_time').required = booked;
  if(booked && !field('call_zone').value)field('call_zone').value=BMTLeadTime.labelFor(editing);
  $('#appointment-zone').textContent=field('call_zone').value?'Appointment time zone: '+field('call_zone').value:'Appointment time zone unverified.';
  $('#save').textContent = booked ? 'Save appointment' : 'Save lead';
  $('#book-appointment').hidden = !editing || booked || closed(editing);
  $('#show-email').hidden = !editing?.call_start_utc;
  $('#prospect-tier-field').hidden = field('stage').value !== 'Prospect' || ['Won','Lost'].includes(field('status').value);
}
async function openLead(lead = null) {
  if(busy)return;
  const ticket=++editorTicket;
  if(lead?.conversation_state&&!Array.isArray(lead.conversation)){
    try{lead=(await api('/api/outreach-inbox/'+lead.id)).conversation;if(ticket!==editorTicket)return;}catch(e){if(ticket===editorTicket){$('#error').hidden=false;$('#error').textContent=e.message;}return;}
  }
  editing = lead; form.reset();
  reviewBookingButton.hidden=true;
  $('#outreach-conversation').hidden=true; $('#conversation-messages').replaceChildren();
  if(lead?.conversation) {
    $('#outreach-conversation').hidden=false;
    $('#conversation-check').textContent='Last DM check: '+activityLabel(lead.last_checked_at);
    for(const message of lead.conversation) {
      const item=el('div','conversation-message '+message.direction);
      item.append(el('small','',(message.direction==='inbound'?'Them':'You')+' · '+activityLabel(message.at)+' · '+message.state),el('p','',message.text));
      $('#conversation-messages').append(item);
    }
    if(!lead.conversation.length) $('#conversation-messages').append(el('p','booking-hint','No captured messages yet. Earlier outreach details may be in the notes below.'));
    if(lead.new_reply) {
      try {await api('/api/outreach-inbox/'+lead.id+'/read',{method:'POST',body:JSON.stringify({sequence:lead.inbound_sequence})});lead.new_reply=false;for(const row of inboxRows)if(row.id===lead.id)row.new_reply=false;render();}
      catch(e){$('#conversation-check').textContent+=' · Could not mark read: '+e.message;}
    }
  } $('#form-error').hidden = true; $('#history').replaceChildren();
  if(ticket!==editorTicket)return;
  $('#editor-title').textContent = lead ? lead.company : 'Add lead';
  $('#status-field').hidden = !lead; $('#update-fields').hidden = !lead;
  for (const name of ['company','contact','phone','email','need','status','call_date','call_time','call_zone','zoom_url','instagram','location','stage','contact_method','contact_account']) field(name).value = lead?.[name] || (name === 'stage' ? (pipeline === 'outreach' ? 'Outreach' : pipeline === 'followups' ? 'Cold' : 'Prospect') : name === 'status' ? 'New' : '');
  field('booking_phone').value=lead?.booking_phone||lead?.phone||'';
  if(lead?.follow_up&&['New','Contacted'].includes(field('status').value))field('status').value='Follow-up';
  field('prospect_tier').value = String(tierOf(lead||{}));
  const newEmailOutreach=!lead && pipeline==='outreach';
  for(const option of field('stage').options)option.disabled=(lead?.stage==='Outreach'||newEmailOutreach)&&option.value!=='Outreach';
  if(newEmailOutreach)field('contact_method').value='Email';
  for(const option of field('contact_method').options)option.disabled=newEmailOutreach && option.value!=='Email';
  $('#outreach-research-guide').hidden=!(pipeline==='outreach' || lead?.stage==='Outreach');
  $('#instagram-link').hidden = !lead?.instagram;
  if (lead?.instagram) $('#instagram-link').href = lead.instagram;
  field('last_contacted_date').value = OutreachList.day(lead?.last_contacted_at);
  $('#contact-date').hidden = !lead;
  $('#contact-date').textContent = lead ? 'Last contacted: '+OutreachList.label(lead.last_contacted_at) : '';
  if (lead?.call_time) { const match = lead.call_time.match(/^(\d{1,2}):(\d{2})\s*(AM|PM)?$/i); if (match) field('call_time').value = String(match[3] ? (+match[1] % 12) + (match[3].toUpperCase() === 'PM' ? 12 : 0) : +match[1]).padStart(2,'0') + ':' + match[2]; }
  $('#seen').hidden = !lead || lead.stage === 'Outreach' || !!lead.seen_at || $('#person').value !== 'Closer';
  $('#seen').disabled = false; $('#seen').textContent = 'Mark as seen by closer';
  callFields(); baseline = snapshot(); modal.showModal(); (lead?.conversation?$('#outreach-conversation'):field('company')).focus();
  if(lead&&window.BMTBooking?.pending)window.BMTBooking.pending(lead.id).then(job=>{if(ticket===editorTicket&&editing?.id===lead.id){reviewBookingButton.hidden=!job||job.state==='complete';}}).catch(()=>{});
  if (lead) {
    try {
      const data = await api(`/api/leads/${lead.id}/notes`);
      if (ticket!==editorTicket || editing?.id !== lead.id) return;
      for (const note of data.notes) {
        const p = el('p',''); p.append(el('small','',`${note.author} · ${new Date(note.created_at).toLocaleDateString('en-US',{timeZone:'Etc/GMT+7'})}`),document.createTextNode(note.text)); $('#history').append(p);
      }
    } catch(e) { if(ticket===editorTicket){$('#form-error').textContent = 'Could not load earlier updates. ' + e.message; $('#form-error').hidden = false;} }
  }
}
function closeEditor() { if (busy) return; if (snapshot() !== baseline && !confirm('Discard these unsaved changes?')) return; ++editorTicket;modal.close(); editing = null; }
$('#close').onclick = $('#cancel').onclick = closeEditor;
modal.oncancel = e => { e.preventDefault(); closeEditor(); };
field('status').onchange = callFields;
field('stage').onchange = callFields;
$('#add').onclick = () => openLead();
$('#search').oninput = render;
for(const value of ['all','1','2'])$('#prospect-tier-'+value).onclick=()=>{prospectTier=value;render();};
for(const id of ['outreach-platform','outreach-status','outreach-from','outreach-to','outreach-sort']) $('#'+id).onchange=render;
$('#outreach-clear').onclick=()=>{
  for(const id of ['outreach-platform','outreach-status','outreach-from','outreach-to']) $('#'+id).value='';
  $('#outreach-sort').value='activity'; inboxView='replies'; document.querySelectorAll('[data-inbox]').forEach(b=>b.classList.toggle('selected',b.dataset.inbox==='replies')); $('#search').value=''; render();
};
$('#refresh').onclick = load;
document.querySelectorAll('[data-inbox]').forEach(button=>button.onclick=()=>{inboxView=button.dataset.inbox;document.querySelectorAll('[data-inbox]').forEach(b=>b.classList.toggle('selected',b===button));render();});
setInterval(()=>{if(location.hash==='#outreach'&&!document.hidden)refreshInbox();},15000);
$('#person').value = localStorage.getItem('bmt-person') === 'Closer' ? 'Closer' : 'Michael';
$('#person').onchange = () => localStorage.setItem('bmt-person',$('#person').value);
document.querySelectorAll('[data-view]').forEach(button => button.onclick = () => {
  view = button.dataset.view; document.querySelectorAll('[data-view]').forEach(b => b.classList.toggle('selected',b === button)); render();
});
$('#seen').onclick = async () => {
  if (!editing) return;
  $('#seen').disabled = true; busy = true; form.inert=true;$('#save').disabled = true;
  try {
    await api(`/api/leads/${editing.id}/seen`,{method:'POST'}); await load();
    editing = {...editing, revision: editing.revision + 1}; $('#seen').hidden = true;
  } catch(e) { $('#seen').disabled = false; $('#form-error').textContent = e.message; $('#form-error').hidden = false; }
  finally { busy = false;form.inert=false; $('#save').disabled = false; }
};
form.onsubmit = async event => {
  event.preventDefault(); if (busy) return;
  const data = Object.fromEntries(new FormData(form));
  data.prospect_tier = Number(data.prospect_tier);
  // A hidden booking field must not invent a zone for an ordinary lead edit.
  if(data.status!=='Call booked'&&!editing?.call_zone)delete data.call_zone;
  if(data.status==='Won' && editing?.status!=='Won' && !confirm('Only mark this company as a customer after receiving their signed contract and payment. Have both been received?')) return;
  if(data.last_contacted_date !== OutreachList.day(editing?.last_contacted_at)) data.last_contacted_at=data.last_contacted_date;
  delete data.last_contacted_date;
  if (!data.phone.trim() && !data.email.trim() && !data.instagram.trim()) { $('#form-error').textContent = 'Add a phone number, email or Instagram profile.'; $('#form-error').hidden = false; return; }
  const changingMeeting = editing?.call_start_utc && data.status === 'Call booked' && (['call_date','call_time','call_zone'].some(name => data[name] !== editing[name]) || (editing.booking_mode==='phone' && data.booking_phone!==(editing.booking_phone||editing.phone)));
  busy = true;form.inert=true; $('#save').disabled = true; $('#save').textContent = changingMeeting ? 'Saving appointment…' : 'Saving…';
  try {
    if (editing) { data.revision = editing.revision; data.author = $('#person').value; }
    const savedId = editing?.id;
    const saved=await api(editing ? `/api/leads/${editing.id}` : '/api/leads', {method:editing ? 'PATCH' : 'POST',body:JSON.stringify(data)});
    if(!savedId&&data.stage==='Outreach'){
      inboxView='all';outreachRevealId=saved.id||null;$('#search').value='';
      for(const id of ['outreach-platform','outreach-status','outreach-from','outreach-to'])$('#'+id).value='';
      document.querySelectorAll('[data-inbox]').forEach(button=>button.classList.toggle('selected',button.dataset.inbox==='all'));
    }
    modal.close(); editing = null;
    if(saved.lead)applySavedLead(saved.lead);
    await load();
    if(!savedId&&data.stage==='Outreach'&&pipeline==='outreach')$('#outreach-freshness').textContent='Added '+data.company+' to Outreach.';
    if (savedId && data.status === 'Call booked' && (saved.lead?.booking_mode==='phone'||data.zoom_url||changingMeeting) && data.email) await openSavedEmail(savedId);
  } catch(e) { $('#form-error').textContent = e.message; $('#form-error').hidden = false; }
  finally { busy = false;form.inert=false; $('#save').disabled = false; callFields(); }
};
document.addEventListener('visibilitychange',() => { if (!document.hidden && !modal.open && mainWorkspace()) load(); });
window.addEventListener('beforeunload',event => { if (modal.open && snapshot() !== baseline) { event.preventDefault(); event.returnValue=''; } });

$('#book-appointment').onclick = async () => {
  if(!editing||busy)return;
  if(snapshot()!==baseline){$('#form-error').textContent='Save your changes before booking.';$('#form-error').hidden=false;return;}
  const lead=editing,returnTo=location.hash.slice(1)||pipeline;busy=true;form.inert=true;
  try{await window.BMTBooking.open(lead,'',returnTo);++editorTicket;modal.close();editing=null;}
  catch(e){$('#form-error').textContent=e.message;$('#form-error').hidden=false;}
  finally{busy=false;form.inert=false;}
};
$('#show-email').onclick = () => {
  if (snapshot() !== baseline) { $('#form-error').textContent = 'Save the appointment changes first.'; $('#form-error').hidden = false; return; }
  const lead = editing; modal.close(); editing = null; openEmail(lead);
};
reviewBookingButton.onclick=async()=>{
  if(!editing||busy)return;
  if(snapshot()!==baseline){$('#form-error').textContent='Save your changes before reviewing the booking.';$('#form-error').hidden=false;return;}
  const lead=editing;busy=true;form.inert=true;
  try{await window.BMTBooking.review(lead,pipeline);++editorTicket;modal.close();editing=null;}
  catch(e){$('#form-error').textContent=e.message;$('#form-error').hidden=false;}
  finally{busy=false;form.inert=false;}
};
const emailDialog = $('#email-dialog');
const emailReviewActions=el('div','called-actions'),emailReviewSent=el('button','','Email is already in Sent mail'),emailReviewMissing=el('button','','Checked Sent mail: not delivered');emailReviewSent.type=emailReviewMissing.type='button';emailReviewActions.hidden=true;emailReviewActions.append(emailReviewSent,emailReviewMissing);$('#email-state').after(emailReviewActions);
emailReviewActions.id='email-delivery-review';emailReviewActions.style.flexWrap='wrap';emailReviewActions.setAttribute('role','group');emailReviewActions.setAttribute('aria-label','Review email delivery');emailReviewSent.id='review-email-sent';emailReviewMissing.id='review-email-missing';
let emailLead = null, emailVersion = null, retryKind = null, correctionNeedsReview=false, emailSending=false, reviewEmailKind=null;
async function openSavedEmail(id){const data=await api('/api/leads/'+id);return openEmail(data.lead);}
async function openEmail(lead) {
  try {
    const data = await api(`/api/leads/${lead.id}/appointment-email`);
    emailLead = lead; emailVersion = data.version;
    correctionNeedsReview=!!data.correction_needs_review;
    emailSending=Object.values(data.send_states||{}).includes('sending');$('#correct-booking-email').disabled=emailSending;
    reviewEmailKind=['reminder','confirmation'].find(kind=>data.can_review_delivery?.[kind])||null;emailReviewActions.hidden=!reviewEmailKind;
    const reviewName=reviewEmailKind==='reminder'?'Reminder':'Confirmation';emailReviewSent.textContent=reviewName+' is already in Sent mail';emailReviewMissing.textContent=reviewName+': checked Sent mail, not delivered';
    $('#email-to').textContent = 'To: ' + data.to;
    $('#booking-correct-email').value=data.to;
    $('#email-subject').textContent = data.subject; $('#email-body').textContent = data.body;
    const htmlPreview=$('#email-html');htmlPreview.hidden=!data.html;htmlPreview.srcdoc=data.html||'';$('#email-body').hidden=!!data.html;
    $('#email-reminder-hint').textContent=lead.booking_mode==='phone'||lead.booking_ad_preview
      ? 'An email reminder goes out about 75 minutes before the call for bookings made far enough ahead.'
      : 'Zoom reminder · 24 hours before the call for bookings made far enough ahead.';
    $('#send-email').disabled = !!data.sent_at; $('#send-email').textContent = data.sent_at ? 'Confirmation sent' : 'Send confirmation';
    $('#confirm-reply').disabled = !data.sent_at || !!data.confirmed_at;
    $('#confirm-reply').textContent = data.confirmed_at ? 'Confirmed ✓' : 'Mark confirmed after reply';
    $('#email-state').textContent = data.confirmed_at ? 'Confirmed by reply (marked manually).' : data.sent_at ? 'Confirmation sent.' : 'Review the details, then send.';
    if (data.reminder_sent_at) $('#email-state').textContent += ' Reminder sent.';
    retryKind = data.send_states?.reminder === 'failed' ? 'reminder' : data.send_states?.confirmation === 'failed' ? 'confirmation' : null;
    if (retryKind) { $('#send-email').disabled = false; $('#send-email').textContent = 'Retry ' + retryKind; $('#email-state').textContent += ' Last ' + retryKind + ' send failed.'; }
    if (emailSending) { $('#send-email').disabled = true; $('#send-email').textContent = 'Sending / check Sent mail'; }
    $('#email-error').hidden = true; if (!emailDialog.open) emailDialog.showModal();
  } catch(e) { $('#error').textContent = e.message; $('#error').hidden = false; }
}
let emailBusy = false;
async function reviewEmailDelivery(delivered){
  if(emailBusy||!emailLead||!reviewEmailKind)return;
  const proof=prompt(delivered?'Record the matching recipient, subject and sent date you verified in Sent mail. This records the existing delivery.':'Describe the recipient, subject and date range you checked in Sent mail and verified were not delivered.');
  if(!proof?.trim())return;
  if(proof.trim().length<10||proof.trim().length>2000){$('#email-error').textContent='Describe the Sent mail check in 10–2,000 characters.';$('#email-error').hidden=false;return;}
  const lead=emailLead,version=emailVersion,kind=reviewEmailKind;emailBusy=true;emailReviewActions.inert=true;$('#send-email').disabled=true;$('#correct-booking-email').disabled=true;$('#confirm-reply').disabled=true;
  try{await api(`/api/leads/${lead.id}/appointment-email/review`,{method:'POST',body:JSON.stringify({version,kind,delivered,proof:proof.trim()})});await load();await openSavedEmail(lead.id);$('#email-state').textContent=delivered?'Existing '+kind+' delivery recorded from your Sent mail check.':'Sent mail check recorded. Retry only if you confirmed the message was not delivered.';}
  catch(e){await openSavedEmail(lead.id);$('#email-error').textContent=e.message;$('#email-error').hidden=false;}
  finally{emailBusy=false;emailReviewActions.inert=false;}
}
emailReviewSent.onclick=()=>reviewEmailDelivery(true);emailReviewMissing.onclick=()=>reviewEmailDelivery(false);
$('#close-email').onclick = () => { if (!emailBusy) emailDialog.close(); };
emailDialog.oncancel = event => { if (emailBusy) event.preventDefault(); };
$('#send-email').onclick = async () => {
  if (emailBusy||emailSending) return;
  if($('#booking-correct-email').value.trim()!==emailLead.email){$('#email-error').textContent='Use Save email & resend booking to apply the corrected address.';$('#email-error').hidden=false;return;}
  const reviewed=!!retryKind;
  if (reviewed && !confirm('Check your Sent mail and confirm this email was not delivered. Try sending it again?')) return;
  emailBusy = true; $('#send-email').disabled = true; $('#send-email').textContent = 'Sending…';
  try { await api(`/api/leads/${emailLead.id}/appointment-email`,{method:'POST',body:JSON.stringify({version:emailVersion,kind:retryKind || 'confirmation',retry:!!retryKind,reviewed_sent_mail:reviewed})}); await load(); await openSavedEmail(emailLead.id); }
  catch(e) { $('#email-error').textContent = e.message; $('#email-error').hidden = false; $('#send-email').textContent = 'Send attempted'; retryKind = retryKind || 'confirmation'; $('#send-email').disabled = false; $('#send-email').textContent = 'Retry ' + retryKind; }
  finally { emailBusy = false; }
};
$('#correct-booking-email').onclick = async () => {
  if(emailBusy||emailSending)return;
  const email=$('#booking-correct-email').value.trim();
  if(!$('#booking-correct-email').reportValidity() || !email)return;
  const reviewed=correctionNeedsReview||!!retryKind||email===emailLead.email;
  if(reviewed&&!confirm('Check Sent mail and confirm the corrected booking email was not delivered before sending it again.'))return;
  emailBusy=true; $('#correct-booking-email').disabled=true; $('#send-email').disabled=true; $('#confirm-reply').disabled=true;
  $('#correct-booking-email').textContent='Updating & sending…'; $('#email-error').hidden=true;
  try {
    await api(`/api/leads/${emailLead.id}/booking-email`,{method:'POST',body:JSON.stringify({version:emailVersion,email,reviewed_sent_mail:reviewed})});
    await load(); await openSavedEmail(emailLead.id);
    $('#email-state').textContent='Booking sent to '+email+'.';
  } catch(e) {
    await load(); await openSavedEmail(emailLead.id);
    correctionNeedsReview=true;
    $('#email-error').textContent=e.message+' Your correction is saved if the address above changed. Retry this button to finish.'; $('#email-error').hidden=false;
  } finally {emailBusy=false;$('#correct-booking-email').disabled=emailSending;$('#correct-booking-email').textContent='Save email & resend booking';}
};
$('#confirm-reply').onclick = async () => {
  $('#confirm-reply').disabled = true;
  try { await api(`/api/leads/${emailLead.id}/confirm-appointment`,{method:'POST',body:JSON.stringify({version:emailVersion})}); await load(); await openSavedEmail(emailLead.id); }
  catch(e) { $('#email-error').textContent = e.message; $('#email-error').hidden = false; $('#confirm-reply').disabled = false; }
};

let calendarDay = today(), calendarMonth = calendarDay.slice(0,7);
const dayDate = day => new Date(day + 'T12:00:00Z');
const vanDate = iso => new Intl.DateTimeFormat('en-CA',{timeZone:'Etc/GMT+7',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(iso));
const vanTime = iso => new Intl.DateTimeFormat('en-US',{timeZone:'Etc/GMT+7',hour:'numeric',minute:'2-digit'}).format(new Date(iso));
function appointments() { return [...leads.filter(l=>!l.is_test && l.status==='Call booked' && l.call_start_utc),...onboardingAppointments].sort((a,b)=>a.call_start_utc.localeCompare(b.call_start_utc)); }
let renderedAgendaDay='';
function renderDaySchedule(dayCalls){
  const agenda=$('#agenda'),previousScroll=renderedAgendaDay===calendarDay?agenda.scrollTop:0;
  agenda.replaceChildren();renderedAgendaDay=calendarDay;
  $('#agenda-summary').textContent=`${dayCalls.length} ${dayCalls.length===1?'meeting':'meetings'} · your time · hourly lines from 6 AM to 8 PM`;
  const grid=el('div','day-timeline-grid'),track=el('div','day-meeting-track'),inside=[],outside=[];
  for(const lead of dayCalls){
    const parts=Object.fromEntries(new Intl.DateTimeFormat('en-US',{timeZone:'Etc/GMT+7',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date(lead.call_start_utc)).map(p=>[p.type,p.value]));
    const start=Number(parts.hour)*60+Number(parts.minute);
    (start>=360&&start<1260?inside:outside).push({lead,start,end:start+(lead.duration_minutes||30)});
  }
  const height=(Math.max(1260,...inside.map(item=>item.end))-360)/60*84;
  grid.style.height=height+32+'px';track.style.height=height+'px';
  for(let hour=6;hour<=20;hour++){
    const line=el('div','day-hour-line');line.style.top=(hour-6)*84+16+'px';
    line.append(el('span','',`${hour%12||12} ${hour>=12?'PM':'AM'}`));grid.append(line);
  }
  // Meetings that overlap share columns; consecutive half-hour meetings use full width.
  let group=[],until=-1;
  function placeGroup(){
    const ends=[];
    for(const item of group){let column=ends.findIndex(end=>end<=item.start);if(column<0)column=ends.length;ends[column]=item.end;item.column=column;}
    for(const item of group){
      const {lead,start}=item,row=el('button','day-meeting');row.type='button';
      const label=`${vanTime(lead.call_start_utc)}–${vanTime(new Date(new Date(lead.call_start_utc).getTime()+(lead.duration_minutes||30)*60000).toISOString())}`;
      row.style.top=(start-360)/60*84+2+'px';row.style.height=Math.max(24,(lead.duration_minutes||30)/60*84-2)+'px';
      row.style.left=`calc(${item.column*100/ends.length}% + 3px)`;row.style.width=`calc(${100/ends.length}% - 6px)`;
      row.setAttribute('aria-label',lead.company+', '+label+', your time');row.title=lead.company+' · '+label;
      row.append(el('strong','',lead.company),el('span','',label));row.onclick=()=>lead.onboarding?window.BMTCustomerProfile.open(lead.id):openLead(lead);track.append(row);
    }
    group=[];
  }
  for(const item of inside){if(item.start>=until&&group.length)placeGroup();group.push(item);until=Math.max(item.end,group.length===1?-1:until);}
  if(group.length)placeGroup();grid.append(track);agenda.append(grid);agenda.scrollTop=previousScroll;
  const extra=$('#agenda-other');extra.replaceChildren();extra.hidden=!outside.length;
  if(outside.length)extra.append(el('h3','','Other meeting times'));
  for(const {lead} of outside){const row=el('button','lead-row');row.type='button';row.append(el('span','company',lead.company),el('span','sub',vanTime(lead.call_start_utc)+' · '+(lead.duration_minutes||30)+' minutes'));row.onclick=()=>lead.onboarding?window.BMTCustomerProfile.open(lead.id):openLead(lead);extra.append(row);}
}
function renderCalendar() {
  const first = dayDate(calendarMonth+'-01'), year=first.getUTCFullYear(), month=first.getUTCMonth();
  $('#calendar-month').textContent = first.toLocaleDateString('en-US',{timeZone:'UTC',month:'long',year:'numeric'});
  const offset=(first.getUTCDay()+6)%7, count=new Date(Date.UTC(year,month+1,0)).getUTCDate();
  const grid=$('#calendar-grid');grid.replaceChildren(); const calls=appointments();
  for(let i=0;i<Math.ceil((offset+count)/7)*7;i++) {
    const date=new Date(Date.UTC(year,month,i-offset+1,12)),key=date.toISOString().slice(0,10);
    const dayCalls=calls.filter(l=>vanDate(l.call_start_utc)===key);
    const button=el('button','calendar-day'+(date.getUTCMonth()!==month?' outside':'')+(key===calendarDay?' selected':'')+(key===today()?' today':''));
    button.type='button';button.setAttribute('aria-label',date.toLocaleDateString('en-US',{timeZone:'UTC',weekday:'long',month:'long',day:'numeric'})+`, ${dayCalls.length} appointments`);
    button.append(el('span','day-number',date.getUTCDate()));
    if(dayCalls.length)button.append(el('span','calendar-call',dayCalls.length===1 ? vanTime(dayCalls[0].call_start_utc) : dayCalls.length+' calls'));
    button.onclick=()=>{calendarDay=key;calendarMonth=key.slice(0,7);renderCalendar()};grid.append(button);
  }
  $('#agenda-title').textContent=dayDate(calendarDay).toLocaleDateString('en-US',{timeZone:'UTC',weekday:'long',month:'long',day:'numeric'});
  const dayCalls=calls.filter(l=>vanDate(l.call_start_utc)===calendarDay);
  renderDaySchedule(dayCalls);
}
function showPage(page) {
  $('#outreach-navigation').hidden=!['outreach','system','email-outreach'].includes(page)||['calling','called','booked','booking'].includes(location.hash.slice(1));
  if (['calling','called','booked','booking'].includes(location.hash.slice(1))) return;

  $('#called-page').hidden=true;
  $('#booked-page').hidden=true;
  pipeline=page; view='open'; prospectTier='all';
  if(mainWorkspace()&&(crmRefreshNeeded||loadedWorkspace!==page)&&workspaceLoading!==page)load();
  $('#leads-page').hidden=['calendar','stats','system','email-outreach','employees','sales-call','onboarding','practice','procedures','scripts','vision'].includes(page);$('#calendar-page').hidden=page!=='calendar';$('#stats-page').hidden=page!=='stats';$('#system-page').hidden=page!=='system';$('#email-outreach-page').hidden=page!=='email-outreach';$('#employees-page').hidden=page!=='employees';$('#sales-call-page').hidden=page!=='sales-call';$('#onboarding-page').hidden=page!=='onboarding';$('#practice-page').hidden=page!=='practice';$('#procedures-page').hidden=page!=='procedures';$('#scripts-page').hidden=page!=='scripts';$('#vision-page').hidden=page!=='vision';
  for (const [id,name] of [['nav-outreach','outreach'],['nav-leads','prospects'],['nav-customers','customers'],['nav-employees','employees'],['nav-calendar','calendar'],['nav-followups','followups'],['nav-stats','stats'],['nav-system','system'],['nav-email-outreach','email-outreach'],['nav-sales-call','sales-call'],['nav-onboarding','onboarding'],['nav-practice','practice'],['nav-procedures','procedures'],['nav-scripts','scripts'],['nav-vision','vision']]) $('#'+id).classList.toggle('active',page===name);
  $('#nav-outreach').classList.toggle('active',['outreach','system','email-outreach'].includes(page));
  for(const [id,name] of [['nav-outreach-conversations','outreach'],['nav-system','system'],['nav-email-outreach','email-outreach']]){
    const button=$('#'+id);button.classList.toggle('selected',page===name);
    if(page===name)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');
  }
  document.querySelectorAll('[data-view]').forEach(b=>b.classList.toggle('selected',b.dataset.view==='open'));
  if(page==='outreach')refreshInbox();
  if(page==='calendar')renderCalendar();else if(page==='stats')document.dispatchEvent(new Event('crm-stats-open'));else if(page==='email-outreach')document.dispatchEvent(new Event('crm-email-outreach-open'));else if(page==='system')document.dispatchEvent(new Event('crm-system-open'));else if(page==='employees')document.dispatchEvent(new Event('crm-employees-open'));else if(!['sales-call','onboarding','practice','procedures','scripts','vision'].includes(page)) render();
}
for (const [id,page] of [['nav-outreach','outreach'],['nav-leads','prospects'],['nav-customers','customers'],['nav-employees','employees'],['nav-calendar','calendar'],['nav-followups','followups'],['nav-stats','stats'],['nav-system','system'],['nav-email-outreach','email-outreach'],['nav-sales-call','sales-call'],['nav-onboarding','onboarding'],['nav-practice','practice'],['nav-procedures','procedures'],['nav-scripts','scripts'],['nav-vision','vision']]) $('#'+id).onclick=()=>{if(location.hash==='#'+page)showPage(page);else location.hash=page;};
$('#nav-outreach-conversations').onclick=()=>{if(location.hash==='#outreach')showPage('outreach');else location.hash='outreach';};
window.addEventListener('hashchange',()=>showPage(['outreach','email-outreach','customers','employees','calendar','followups','stats','system','sales-call','onboarding','practice','procedures','scripts','vision'].includes(location.hash.slice(1))?location.hash.slice(1):'prospects'));
showPage(pipeline);
$('#calendar-today').onclick=()=>{calendarDay=today();calendarMonth=calendarDay.slice(0,7);renderCalendar()};
for(const [id,delta] of [['previous-month',-1],['next-month',1]])$('#'+id).onclick=()=>{const d=dayDate(calendarMonth+'-01');d.setUTCMonth(d.getUTCMonth()+delta);calendarMonth=d.toISOString().slice(0,7);renderCalendar()};
