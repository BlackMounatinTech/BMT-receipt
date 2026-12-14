/* Calling lists and booking flow. All remote mutations have explicit user actions. */
(() => {
  let listId = localStorage.getItem('bmt-call-list') || '', queue = [], position = 0;
  let bookingReturn='calling';
  let listTicket=0, listCatalog=null, loadedListId='';
  const listCache=new Map();
  let cursorRevision=null,cursorSeen=-1,cursorReady=false,cursorBusy=false,cursorPolling=false,cursorApplying=false,cursorConnecting=false,cursorPending=null;
  const cursorCompleted=new Set();
  const cursorStatus=text=>{$('#call-link-status').textContent=text;};
  let callBusy = false, importReady = false, connections = null, jobs = [], currentJob = null, bookingLead = null;
  const outcomeNeedsReview = new Set();
  const callChangeKey = 'bmt-last-call-outcome';
  const current = () => queue[position];
  const error = (id, message) => { $('#'+id).textContent = message || ''; $('#'+id).hidden = !message; };
  const pages = ['calling','called','booked','booking','leads','calendar','stats','system','email-outreach','employees','sales-call','onboarding','practice','procedures','scripts','vision'];
  let noteTimer=null, noteWrites=Promise.resolve(), displayedLeadId=null;
  const noteKey=id=>'bmt-call-notes:'+id;
  function localDraft(id){try{return JSON.parse(localStorage.getItem(noteKey(id))||'null');}catch{return null;}}
  function noteState(message){$('#call-note-state').textContent=message;}
  function rememberDraft(lead,text){
    localStorage.setItem(noteKey(lead.id),JSON.stringify({text,version:lead.note_version||0}));
    noteState('Saving…');clearTimeout(noteTimer);
    noteTimer=setTimeout(()=>flushNotes().catch(e=>error('call-error',e.message)),500);
  }
  async function flushNotes(){
    clearTimeout(noteTimer);
    const lead=queue.find(l=>l.id===displayedLeadId);
    if(!lead)return noteWrites;
    const draft=localDraft(lead.id);
    if(!draft)return noteWrites;
    const text=draft.text;
    const operation=noteWrites.catch(()=>{}).then(async()=>{
      const pending=localDraft(lead.id);
      if(!pending)return;
      if(text===lead.call_notes){if(pending.text===text){localStorage.removeItem(noteKey(lead.id));if(displayedLeadId===lead.id)noteState('Saved');}return;}
      try{
        const saved=await api(`/api/calling/leads/${lead.id}/notes`,{method:'POST',body:JSON.stringify({text,version:pending.version})});
        for(const item of queue.filter(l=>l.id===lead.id)){item.call_notes=text;item.note_version=saved.version;}
        lead.call_notes=text;lead.note_version=saved.version;
        const latest=localDraft(lead.id);
        if(latest?.text===text)localStorage.removeItem(noteKey(lead.id));
        else if(latest)localStorage.setItem(noteKey(lead.id),JSON.stringify({...latest,version:saved.version}));
        if(displayedLeadId===lead.id){noteState(localDraft(lead.id)?'Saving…':'Saved');$('#restore-call-notes').hidden=true;}
      }catch(e){
        const latest=localDraft(lead.id);
        if(latest)localStorage.setItem(noteKey(lead.id),JSON.stringify({...latest,failed:true}));
        clearTimeout(noteTimer);
        if(displayedLeadId===lead.id){noteState('Not saved to server · draft kept in this browser');$('#restore-call-notes').hidden=false;}
        throw e;
      }
    });
    noteWrites=operation;return operation;
  }
  $('#call-note').oninput=()=>{if(current())rememberDraft(current(),$('#call-note').value);};
  $('#restore-call-notes').onclick=async()=>{
    if(!current()||!confirm('Replace the draft in this box with the notes last saved on the server? Copy your draft first if you want to keep it.'))return;
    localStorage.removeItem(noteKey(current().id));noteWrites=Promise.resolve();await refreshLists();
  };
  function showCounts(counts) {
    $('#calls-today').textContent=counts.today.toLocaleString();
    $('#calls-total').textContent=counts.total.toLocaleString();
    $('#meetings-booked').textContent=counts.booked.toLocaleString();
    $('#deals-closed').textContent=counts.closes.toLocaleString();
    $('#counter-error').hidden=true;
  }
  async function refreshCounts() {
    try{showCounts(await api('/api/calling/counts'));}
    catch(e){$('#counter-error').textContent='Counter unavailable — refresh to retry.';$('#counter-error').hidden=false;}
  }
  $('#new-call-day').onclick=async()=>{
    if(callBusy || !confirm('Reset today’s cold call count to zero? Your overall total and call history will stay.'))return;
    $('#new-call-day').disabled=true;
    try{showCounts(await api('/api/calling/new-day',{method:'POST',body:'{}'}));}
    catch(e){$('#counter-error').textContent=e.message;$('#counter-error').hidden=false;}
    finally{$('#new-call-day').disabled=false;}
  };
  function page(name) {
    pages.forEach(p => $('#'+p+'-page').hidden = p !== name);
    if (['calling','called','booked','booking'].includes(name)) {
      document.querySelectorAll('.main-nav button').forEach(b => b.classList.toggle('active',b.id===(name==='called'?'nav-called':name==='booked'?'nav-booked':'nav-calling')));
    }
  }
  async function refreshLists({restart=false,fromCursor=false}={}) {
    const ticket=++listTicket;
    if(!listCatalog||restart||!listCatalog.lists.some(l=>l.id===listId))listCatalog=await api('/api/calling/lists?summary=1');
    if(ticket!==listTicket)return;
    const data=listCatalog;
    const select = $('#call-list'); select.replaceChildren(new Option('Choose a list',''));
    const visibleLists=data.lists;
    visibleLists.forEach(l=>select.append(new Option(l.total==null?l.name:`${l.name} · ${l.total} to call`,l.id)));
    if (!visibleLists.some(l => l.id===listId)) listId = visibleLists[0]?.id || '';
    select.value = listId;
    $('#call-list-description').textContent=visibleLists.find(l=>l.id===listId)?.description||'';
    if (listId) {
      const oldId = restart ? null : current()?.id || Number(localStorage.getItem('bmt-call-position:'+listId));
      const loaded=fromCursor&&listCache.has(listId)?listCache.get(listId):(await api('/api/calling/lists/'+listId+'?booking=1')).leads;
      if(ticket!==listTicket)return;
      queue=loaded;loadedListId=listId;listCache.set(listId,queue);
      jobs=loaded.map(l=>l.booking_job).filter(Boolean);
      const found = queue.findIndex(l => l.id===oldId);
      position = found >= 0 ? found : Math.max(0,queue.findIndex(l => !l.outcome && !['Won','Lost','Call booked'].includes(l.status)));
      localStorage.setItem('bmt-call-list',listId);
    } else queue=[];
    outcomeNeedsReview.clear();
    renderCard();
  }
  function cursorBlocked(){return callBusy||navigating||cursorBusy||document.querySelectorAll('dialog[open]').length||!!localDraft(displayedLeadId)||document.activeElement===$('#call-note');}
  async function acceptCursor(remote,{force=false}={}){
    if(remote.unchanged||remote.revision<cursorSeen)return true;
    cursorSeen=remote.revision;
    for(const id of remote.completed_lead_ids||[])cursorCompleted.add(id);
    cursorPending=remote;
    if(!force&&cursorBlocked()){
      cursorStatus('Next company ready on the other screen · finish your notes first.');return false;
    }
    if(cursorApplying)return false;
    cursorApplying=true;
    try{
      for(const [id,rows] of listCache)listCache.set(id,rows.filter(l=>!cursorCompleted.has(l.id)));
      queue=queue.filter(l=>!cursorCompleted.has(l.id));
      if(remote.list_id&&(!listCatalog||loadedListId!==remote.list_id||(!queue.length&&remote.lead_id))){
        if(queue.length)listCache.set(loadedListId,queue);
        listId=remote.list_id;await refreshLists({fromCursor:true});
      }
      if(remote.lead_id){
        let found=queue.findIndex(l=>l.id===remote.lead_id);
        if(found<0&&remote.lead){queue.unshift(remote.lead);found=0;}
        if(found<0){cursorStatus('Shared company is unavailable. Refresh to review it.');return false;}
        if(remote.lead)Object.assign(queue[found],remote.lead);
        position=found;
      }else position=queue.length;
      listCache.set(listId,queue);cursorRevision=remote.revision;cursorReady=true;
      cursorPending=null;cursorCompleted.clear();
      renderCard();cursorStatus('Phone & laptop linked');return true;
    }finally{cursorApplying=false;}
  }
  async function pollCallCursor(force=false){
    if(cursorPolling||cursorApplying||cursorConnecting||(!force&&(document.hidden||location.hash!=='#calling'||cursorBusy||callBusy||navigating)))return;
    cursorPolling=true;
    try{
      if(cursorPending&&!cursorBlocked())await acceptCursor(cursorPending);
      const remote=await api('/api/calling/cursor'+(!force&&cursorReady&&cursorSeen>=0?'?after='+cursorSeen:''));
      if(remote.revision===0&&!cursorReady){await openCalling();return;}
      if(!remote.unchanged)await acceptCursor(remote);
      else if(!cursorPending)cursorStatus('Phone & laptop linked');
    }catch(e){cursorStatus('Link unavailable · current company kept. Retrying…');}
    finally{cursorPolling=false;}
  }
  async function publishCurrent(){
    if(!cursorReady||cursorBusy)return false;
    cursorBusy=true;
    try{
      const remote=await api('/api/calling/cursor',{method:'POST',body:JSON.stringify({revision:cursorRevision,list_id:listId,lead_id:current()?.id||null})});
      return await acceptCursor(remote,{force:true});
    }catch(e){
      if(e.status===409){cursorBusy=false;await pollCallCursor(true);if(cursorPending)await acceptCursor(cursorPending,{force:true});return false;}
      cursorReady=false;cursorStatus('Link unavailable · current company kept. Retrying…');return false;
    }finally{cursorBusy=false;}
  }
  async function openCalling(){
    page('calling');
    if(cursorReady){if(current())renderCard();await pollCallCursor();return;}
    if(cursorConnecting)return;
    cursorConnecting=true;
    try{
      cursorStatus('Linking phone & laptop…');
      const remote=await api('/api/calling/cursor');
      if(remote.revision>0){await acceptCursor(remote,{force:true});return;}
      if(!current())await refreshLists();
      cursorRevision=remote.revision;cursorSeen=remote.revision;cursorReady=true;
      await publishCurrent();
    }finally{cursorConnecting=false;}
  }
  async function followPending(){
    if(!cursorPending)return false;
    await flushNotes();await acceptCursor(cursorPending,{force:true});return true;
  }
  setInterval(pollCallCursor,1000);
  function jobFor(lead) { return jobs.find(j => j.lead_id===lead?.id); }
  function clearQueueForLoad() {
    queue=[];position=0;displayedLeadId=null;
    $('#call-card').hidden=true;$('#call-empty').hidden=true;
    $('#call-progress').textContent='Loading calling list…';
  }
  document.addEventListener('visibilitychange',()=>{
    if(document.hidden||location.hash!=='#calling')return;
    // Returning from the phone dialer must not erase a usable company or notes.
    if(current())updateCompanyClock();
    pollCallCursor();
  });
  window.addEventListener('storage',event=>{
    if(event.key===callChangeKey)return pollCallCursor(true);
  });
  function updateCompanyClock(){
    const zone=current()&&BMTLeadTime.zoneFor(current());
    const clock=zone&&BMTLeadTime.clock(zone);
    $('#company-clock').textContent=clock?`Their time: ${clock.time} · ${BMTLeadTime.labelFor(current())} · ${clock.label} vs Vancouver`:'Company time zone unverified.';
    const hours=BMTBusinessHours.describe(current()?.business_hours,zone);
    const status=$('#business-hours-status');status.textContent=hours.text;status.dataset.state=hours.state;
    $('#business-hours-today').textContent=hours.today||'';
    $('#business-hours-details').hidden=!hours.week.length;
    $('#business-hours-week').textContent=hours.week.join('\n');
    const source=$('#business-hours-source');
    source.textContent=hours.source?`${hours.source}${hours.checkedAt?' · '+hours.checkedAt.slice(0,10):''}`:'';
    if(/^https?:\/\//.test(hours.sourceUrl))source.href=hours.sourceUrl;else source.removeAttribute('href');
  }
  $('#call-edit-hours').onclick=async()=>{
    if(!current()||callBusy||!await canLeave())return;
    await window.BMTResearch.open(current(),async()=>{await refreshLists();});
  };
  setInterval(()=>{if(!document.hidden&&current())updateCompanyClock();},15000);
  function renderCard() {
    const lead = current(); $('#call-card').hidden = !lead; $('#call-empty').hidden = !!lead;
    $('#call-previous').disabled = !lead || position===0; $('#call-next').disabled = !lead || position>=queue.length-1;
    $('#call-progress').textContent = lead ? `${position+1} of ${queue.length} remaining` : '';
    if (!lead) {
      $('#call-empty h2').textContent=listId?'No uncalled leads in this list.':'Choose a calling list.';
      $('#call-empty p').textContent=listId?'Already-called companies are in Called. Choose another list or refresh.':'Choose Early Morning, Morning, Daytime, Evening, Saturday or Sunday.';
      return;
    }
    localStorage.setItem('bmt-call-position:'+listId,String(lead.id));
    $('#call-company').textContent = lead.company;
    const favorite=$('#call-favorite'), saved=lead.stage==='Prospect';
    favorite.textContent=saved?'★ Saved to Active prospects':'☆ Star for Active prospects';
    favorite.setAttribute('aria-pressed',String(saved));
    favorite.disabled=callBusy||saved||['Won','Lost','Call booked'].includes(lead.status);

    $('#call-location').textContent = lead.location || 'Location not recorded';
    updateCompanyClock();
    $('#call-status').textContent = lead.outcome || lead.status;
    const last=lead.last_called_at||lead.called_at;
    $('#previous-call-banner').hidden=!last;
    $('#previous-call-details').textContent=last?`${new Intl.DateTimeFormat('en-US',{timeZone:'Etc/GMT+7',dateStyle:'full',timeStyle:'short'}).format(new Date(last))} · ${lead.last_call_outcome||lead.outcome||'Call logged'} · your time`:'';
    const homeTime=n=>{const h=Math.floor(n/60)%24,m=n%60;return `${h%12||12}${m?':'+String(m).padStart(2,'0'):''} ${h>=12?'PM':'AM'}`;};
    $('#call-opening-home').textContent=lead.research_needed?'Opening time unverified — check the published hours before calling':lead.opening_minute===0&&lead.closing_minute===1440?`Open 24 hours in your time · ${lead.schedule_date}`:Number.isFinite(lead.opening_minute)?`Hours in your time: ${homeTime(lead.opening_minute)}–${homeTime(lead.closing_minute)} · ${lead.schedule_date}`:'';
    $('#call-phone').textContent = lead.phone || 'No phone number';
    $('#call-phone').href = 'tel:'+lead.phone.replace(/[^+\d]/g,'');
    $('#call-contact').textContent = [lead.contact,lead.email].filter(Boolean).join(' · ');
    // Import provenance stays in the lead profile, not on the dialing card.
    $('#call-research').textContent = '';
    $('#call-research').hidden = true;
    $('#call-dm-context').hidden=!lead.dm_context;$('#call-dm-context').textContent=lead.dm_context?'Call context: '+lead.dm_context:'';
    const site=$('#call-website');site.hidden=!/^https?:\/\//.test(lead.website||'');
    if(!site.hidden)site.href=lead.website;else site.removeAttribute('href');
    displayedLeadId=lead.id;
    const draft=localDraft(lead.id);
    $('#call-note').value=draft?.text ?? lead.call_notes ?? '';
    noteState(draft?draft.failed?'Not saved to server · draft kept in this browser':'Draft kept in this browser · saving…':'Saved');
    $('#restore-call-notes').hidden=!draft;
    if(draft&&!draft.failed){clearTimeout(noteTimer);noteTimer=setTimeout(()=>flushNotes().catch(e=>error('call-error',e.message)),500);}
    $('#call-followup-state').textContent=lead.status==='Follow-up'||lead.follow_up?'Needs follow-up':'';
    const job = jobFor(lead), locked = outcomeNeedsReview.has(lead.id) || !!job || ['Won','Lost','Call booked'].includes(lead.status);
    document.querySelectorAll('[data-outcome],#call-followup-button,#call-book').forEach(b=>b.disabled=locked);
    $('#call-job-state').textContent = job ? job.state==='complete' ? 'Meeting booked · confirmation sent.' : job.error || 'Booking in progress. Open it to review the next step.' : '';
    $('#resume-booking').hidden = !job; $('#resume-booking').textContent = job?.state==='complete' ? 'View booking' : 'Review booking';
    error('call-error','');
  }
  async function canLeave() {$('#call-note').disabled=true;try{await flushNotes();return true;}catch(e){error('call-error',e.message);return false;}finally{$('#call-note').disabled=false;}}
  async function next() {if(position<queue.length-1)position++;await publishCurrent();}
  let navigating=false;
  async function move(delta){if(callBusy||navigating||cursorBusy||cursorApplying)return;navigating=true;try{if(await followPending())return;if(await canLeave()){position=Math.max(0,Math.min(queue.length-1,position+delta));renderCard();await publishCurrent();}}finally{navigating=false;}}
  $('#call-previous').onclick=()=>move(-1);
  $('#call-next').onclick=()=>move(1);
  $('#call-list').onchange=async()=>{
    const selected=$('#call-list').value;
    if(callBusy||navigating||cursorBusy||cursorApplying||!await canLeave()){$('#call-list').value=listId;return;}
    navigating=true;
    try{
      if(queue.length)listCache.set(listId,queue);
      listId=selected;clearQueueForLoad();await refreshLists({fromCursor:true});await publishCurrent();
    }catch(e){await pollCallCursor(true);if(cursorPending)await acceptCursor(cursorPending,{force:true});error('call-error',e.message);}
    finally{navigating=false;}
  };
  $('#refresh-calls').onclick=async()=>{
    if(callBusy||cursorBusy||cursorApplying||!await canLeave())return;
    try{await refreshLists({restart:true});if(!cursorReady)await openCalling();else await publishCurrent();}
    catch(e){error('call-error',e.message);}
  };
  $('#call-details').onclick=()=>{if(current())openLead(current());};
  $('#call-favorite').onclick=async()=>{
    const lead=current();
    if(callBusy||navigating||cursorBusy||cursorApplying||!lead||lead.stage==='Prospect')return;
    callBusy=true;$('#call-favorite').disabled=true;
    try{
      await flushNotes();
      const saved=await api(`/api/calling/leads/${lead.id}/favorite`,{method:'POST',body:JSON.stringify({revision:lead.revision})});
      Object.assign(lead,saved);markCRMStale();
    }catch(e){error('call-error',e.message+' Refresh to check the saved company.');}
    finally{callBusy=false;if(current()?.id===lead.id){const message=$('#call-error').textContent;renderCard();error('call-error',message);}}
  };

  async function record(outcome) {
    if(callBusy||cursorBusy||cursorApplying || $('#call-list').value!==listId || !current() || outcomeNeedsReview.has(current().id))return;
    callBusy=true;document.querySelectorAll('.call-outcomes button').forEach(b=>b.disabled=true);$('#call-note').disabled=true;$('#call-list').disabled=true;
    const lead=current(),sourceList=listId,note=$('#call-note').value;
    let saved=false,attempted=false;
    try {
      await flushNotes();
      if(await followPending())return;
      if(!cursorReady){await pollCallCursor(true);return;}
      attempted=true;
      const nextIds=[...queue.slice(position+1),...queue.slice(0,position)].map(l=>l.id);
      const result=await api(`/api/calling/lists/${sourceList}/${lead.id}/outcome`,{method:'POST',body:JSON.stringify({revision:lead.revision,outcome,note,cursor_revision:cursorRevision,next_ids:nextIds})});
      saved=true;outcomeNeedsReview.add(lead.id);markCRMStale();
      if(result.cursor){
        await acceptCursor(result.cursor,{force:true});
        localStorage.setItem(callChangeKey,lead.id+':'+lead.revision);refreshCounts();return;
      }
      const nextLead=queue[position+1]||queue[position-1];
      if(nextLead)localStorage.setItem('bmt-call-position:'+sourceList,String(nextLead.id));
      clearQueueForLoad();
      localStorage.setItem(callChangeKey,lead.id+':'+lead.revision);
      await refreshLists();refreshCounts();

    } catch(e){
      if(e.status===409){await pollCallCursor(true);if(cursorPending)await acceptCursor(cursorPending,{force:true});return;}
      if(saved)$('#call-progress').textContent='';
      if(attempted&&e.uncertain){outcomeNeedsReview.add(lead.id);markCRMStale();}
      error('call-error',saved?'Call outcome saved. Could not load the next company. Click Refresh to continue. '+e.message:e.message+(attempted&&e.uncertain?' Click Refresh to check this company before recording another outcome.':''));
    }
    finally{callBusy=false;$('#call-note').disabled=false;$('#call-list').disabled=false; if(current()?.id===lead.id){const msg=$('#call-error').textContent;renderCard();$('#call-note').value=note;error('call-error',msg);}}
  }
  document.querySelectorAll('[data-outcome]').forEach(b=>b.onclick=()=>record(b.dataset.outcome));
  $('#call-followup-button').onclick=()=>record('Follow up');
  $('#nav-calling').onclick=()=>{if(location.hash==='#calling')route();else location.hash='calling';};
  $('#nav-called').onclick=()=>{if(location.hash==='#called')route();else location.hash='called';};
  $('#nav-booked').onclick=()=>{if(location.hash==='#booked')route();else location.hash='booked';};
  const returningMeetings=new Set();
  async function returnMeeting(lead,reason,actions){
    const attemptKey=lead.id+':'+lead.revision;
    if(returningMeetings.has(attemptKey))return;
    returningMeetings.add(attemptKey);actions.querySelectorAll('button').forEach(button=>button.disabled=true);error('booked-error','');
    let saved=false;
    try{
      await api(`/api/leads/${lead.id}/meeting-followup`,{method:'POST',body:JSON.stringify({revision:lead.revision,reason,prospect_tier:reason==='reschedule_pending'?1:2})});
      saved=true;await load();await refreshBooked();$('#search').value='';location.hash='prospects';showPage('prospects');
    }catch(e){
      error('booked-error',saved?'Moved to Active prospects. Refresh to load the updated list.':e.message);
      if(!saved&&!e.uncertain){returningMeetings.delete(attemptKey);actions.querySelectorAll('button').forEach(button=>button.disabled=false);}
    }
  }
  function callbackHref(number){
    const extension=number.match(/[ ,]*(?:ext\.?|x|#) *(\d{1,8})$/i);
    const line=extension?number.slice(0,extension.index):number;
    return 'tel:'+line.replace(/[^+0-9]/g,'')+(extension?';ext='+extension[1]:'');
  }
  async function refreshBooked(){
    $('#refresh-booked').disabled=true;error('booked-error','');
    try{
      const [data,pending]=await Promise.all([api('/api/leads?view=calendar'),api('/api/booking/jobs')]);jobs=pending.jobs;
      const rows=data.leads.filter(lead=>!lead.is_test&&lead.status==='Call booked'&&lead.call_start_utc).sort((a,b)=>a.call_start_utc.localeCompare(b.call_start_utc));
      $('#booked-count').textContent=`${rows.length} booked ${rows.length===1?'meeting':'meetings'}`;
      const root=$('#booked-list');root.replaceChildren();
      if(!rows.length)root.append(el('p','empty','No booked meetings yet.'));
      for(const lead of rows){
        const card=el('section','called-card'),heading=el('div','called-card-heading');
        const info=el('div','');info.append(el('h2','',lead.company),el('p','booking-hint',[lead.contact,lead.booking_mode==='phone'?'':lead.phone,lead.email].filter(Boolean).join(' · ')));
        heading.append(info,el('span','badge',lead.confirmed_at?'Confirmed':lead.confirmation_sent_at?'Confirmation sent':'Confirmation not sent'));card.append(heading);
        card.append(el('p','booked-time','Your time: '+new Intl.DateTimeFormat('en-US',{timeZone:'Etc/GMT+7',dateStyle:'full',timeStyle:'short'}).format(new Date(lead.call_start_utc))));
        const zone=BMTLeadTime.labels[lead.call_zone]||BMTLeadTime.zoneFor(lead);
        if(zone)card.append(el('p','booking-hint','Their time: '+new Intl.DateTimeFormat('en-US',{timeZone:zone,dateStyle:'medium',timeStyle:'short'}).format(new Date(lead.call_start_utc))+' · '+(lead.call_zone||zone)+' · 30 minutes'));
        const actions=el('div','called-actions'),details=el('button','','View lead & history');details.type='button';details.onclick=()=>openLead(lead);actions.append(details);
        const editMeeting=el('button','','Edit meeting');editMeeting.type='button';editMeeting.onclick=()=>openLead(lead);actions.append(editMeeting);
        for(const [reason,label] of [['reschedule_pending','Needs reschedule'],['no_show','No-show']]){const followup=el('button','meeting-return',label);followup.type='button';followup.onclick=()=>returnMeeting(lead,reason,actions);actions.append(followup);}
        const sales=el('button','','Open sales call');sales.type='button';sales.onclick=()=>window.BMTSalesCall.open(lead.id);actions.append(sales);
        const job=jobFor(lead);
        if(job){const booking=el('button','','View booking');booking.type='button';booking.onclick=()=>{bookingReturn=location.hash.slice(1)||'booked';bookingLead=lead;$('#booking-company').textContent=lead.company;showResult(job);location.hash='booking';page('booking');};actions.append(booking);}
        const email=el('button','','Edit email / resend');email.type='button';email.onclick=()=>openEmail(lead);actions.append(email);
        if(lead.booking_mode==='phone'){
          const number=lead.booking_phone||lead.phone;
          if(number){const call=el('a','', 'Call '+number);call.href=callbackHref(number);actions.prepend(call);}
        }else if(lead.zoom_url){const zoom=el('a','','Open Zoom ↗');zoom.href=lead.zoom_url;zoom.target='_blank';zoom.rel='noopener noreferrer';actions.prepend(zoom);}
        card.append(actions);window.BMTBookedResearch?.attach(lead,card);root.append(card);
      }
      await refreshCounts();
    }catch(e){error('booked-error',e.message);}
    finally{$('#refresh-booked').disabled=false;}
  }
  $('#refresh-booked').onclick=refreshBooked;
  let calledRows=[];
  const calledOutcome=row=>row.last_call_outcome==='Booked'?'Book meeting':row.last_call_outcome;
  function renderCalled(){
    const query=$('#called-search').value.trim().toLowerCase(),outcome=$('#called-outcome').value;
    const shown=calledRows.filter(row=>(!outcome||calledOutcome(row)===outcome)&&(!query||[row.company,row.phone,row.contact,row.call_notes].join(' ').toLowerCase().includes(query)));
    $('#called-count').textContent=`${shown.length} of ${calledRows.length} previously called companies`;
    const root=$('#called-list');root.replaceChildren();
    if(!shown.length)root.append(el('p','empty',calledRows.length?'No companies match these filters.':'No called companies yet.'));
    for(const lead of shown){
      const card=el('section','called-card'),heading=el('div','called-card-heading');
      const info=el('div','');info.append(el('h2','',lead.company),el('p','booking-hint',[lead.contact,lead.location].filter(Boolean).join(' · ')));
      heading.append(info,el('span','badge',lead.returned_to_called_at?'Called · follow-up removed':calledOutcome(lead)));card.append(heading);
      card.append(el('p','called-stamp',lead.last_called_at?'Last called: '+new Intl.DateTimeFormat('en-US',{timeZone:'Etc/GMT+7',dateStyle:'medium',timeStyle:'short'}).format(new Date(lead.last_called_at))+' · your time':'Last call date not recorded'));
      if(lead.phone){const phone=el('a','',lead.phone);phone.href='tel:'+lead.phone.replace(/[^+\d]/g,'');card.append(phone);}
      if(lead.call_notes)card.append(el('p','called-notes',lead.call_notes));
      const actions=el('div','called-actions'),details=el('button','','View lead & history');details.type='button';details.onclick=()=>openLead(lead);actions.append(details);
      const job=jobFor(lead);
      if(job){const booking=el('button','','View booking');booking.type='button';booking.onclick=()=>{bookingReturn=location.hash.slice(1)||'booked';bookingLead=lead;$('#booking-company').textContent=lead.company;showResult(job);location.hash='booking';page('booking');};actions.append(booking);}
      card.append(actions);root.append(card);
    }
  }
  async function refreshCalled(){
    $('#refresh-called').disabled=true;error('called-error','');
    try{const [data,pending]=await Promise.all([api('/api/calling/called'),api('/api/booking/jobs')]);calledRows=data.leads;jobs=pending.jobs;renderCalled();await refreshCounts();}
    catch(e){error('called-error',e.message);}
    finally{$('#refresh-called').disabled=false;}
  }
  $('#refresh-called').onclick=refreshCalled;$('#called-search').oninput=renderCalled;$('#called-outcome').onchange=renderCalled;
  async function route() {
    const target=location.hash.slice(1);
    if(!await canLeave()){if(globalThis.history?.replaceState)history.replaceState(null,'','#calling');else location.hash='calling';page('calling');return;}
    if(target==='calling') {
      try{await openCalling();}catch(e){cursorStatus('Link unavailable · current company kept. Retrying…');error('call-error',e.message);}
    } else if(target==='called'){page('called');await refreshCalled();}
    else if(target==='booked'){page('booked');await refreshBooked();}
    else if(target==='booking' && bookingLead) page('booking');
    else if(target==='booking'){location.hash='calling';}
    else {$('#calling-page').hidden=true;$('#called-page').hidden=true;$('#booked-page').hidden=true;$('#booking-page').hidden=true;$('#nav-calling').classList.remove('active');$('#nav-called').classList.remove('active');$('#nav-booked').classList.remove('active');}
  }
  window.addEventListener('hashchange',route);

  const importDialog=$('#import-dialog'), importForm=$('#import-form');
  $('#upload-sheet').onclick=()=>{importForm.reset();importReady=false;$('#import-submit').textContent='Preview import';$('#import-preview').textContent='';error('import-error','');importDialog.showModal();};
  $('#close-import').onclick=()=>{if(!callBusy)importDialog.close();};
  importDialog.oncancel=e=>{if(callBusy)e.preventDefault();};
  importForm.oninput=()=>{importReady=false;$('#import-submit').textContent='Preview import';$('#import-preview').textContent='';};
  importForm.onsubmit=async e=>{
    e.preventDefault();if(callBusy)return;callBusy=true;$('#import-submit').disabled=true;error('import-error','');
    try {
      const data=new FormData(importForm);data.set('commit',String(importReady));
      const response=await fetch('/api/calling/import',{method:'POST',headers:{'X-CSRF-Token':$('meta[name=csrf]').content},body:data});
      const result=await readAPIResponse(response,{method:'POST'});
      if(importReady){listId='schedule:research';queue=[];await load();await refreshLists();importDialog.close();location.hash='calling';}
      else {$('#import-preview').textContent=`${result.total} callable leads: ${result.new} new, ${result.existing} existing contacts reused. ${result.duplicates} duplicate rows and ${result.excluded} closed/booked contacts skipped.`;importReady=true;$('#import-submit').textContent='Import leads';}
    } catch(e){error('import-error',e.message);}
    finally{callBusy=false;$('#import-submit').disabled=false;}
  };
  async function connectionInfo() {connections=await api('/api/booking/connections');return connections;}
  $('#connection-button').onclick=async()=>{
    try {
      const c=await connectionInfo(),root=$('#connections-status');root.replaceChildren();
      for(const [label,ready] of [['Zoom',c.zoom],['Google Calendar',c.google],['Email sender: '+c.sender,c.email],['Callers',c.hosts.length]])root.append(el('p','',label+' — '+(ready?'Configured':'Needs setup')));
      root.append(el('p','booking-hint','Configured means credentials are present. A successful booking verifies the live connections.'));
      $('#connections-dialog').showModal();
    }catch(e){error('call-error',e.message);}
  };
  $('#close-connections').onclick=()=>$('#connections-dialog').close();

  const bookingForm=$('#booking-form'),bf=n=>bookingForm.elements.namedItem(n);
  let bookingBaseDate='';
  const research = bookingResearch(bookingForm, updateBookingFormat, applyBookingZone);
  function updateBookingFormat(){
    const phone=bf('booking_mode').value==='phone';
    const method=phone?'phone':'Zoom';
    const ready=phone?connections?.ready:connections?.zoom_ready;
    $('#booking-callback-field').hidden=!phone;
    bf('phone').disabled=!phone;bf('phone').required=phone;
    $('#booking-host-label').textContent=phone?'Who will call':'Zoom host';
    const invite=phone?'The host calls the customer’s callback number.':'The calendar invite and confirmation include the Zoom link.';
    $('#booking-instructions').textContent='30 minutes. '+invite+' The confirmation includes both ad examples. A reminder goes out about 75 minutes before the call when booked far enough ahead.';
    $('#booking-connections').textContent=ready?'Confirmation from '+connections.sender:
      (!phone&&connections?.ready?'Connect Zoom to book a Zoom call.':'Connect Google Calendar and the sending email, and configure a host'+(phone?'.':' and Zoom.'));
    $('#create-booking').disabled=!ready||!bf('zone').value||callBusy||research.blocked();
    $('#create-booking').textContent='Book '+method+' call & send '+(research.sendWithoutPhoto()?'without a project photo':'confirmation');
  }
  $('#booking-format').onchange=updateBookingFormat;
  const daySlider=$('#booking-day-slider'),timeSlider=$('#booking-time-slider');
  function calendarDate(date,days=0){
    const value=new Date(date+'T12:00:00Z');value.setUTCDate(value.getUTCDate()+days);
    return value.toISOString().slice(0,10);
  }
  function renderBookingSliders(){
    bf('date').value=calendarDate(bookingBaseDate,Number(daySlider.value));
    const minutes=Number(timeSlider.value),hour=Math.floor(minutes/60),minute=minutes%60;
    bf('time').value=String(hour).padStart(2,'0')+':'+String(minute).padStart(2,'0');
    const days=Number(daySlider.value),prefix=days===0?'Today · ':days===1?'Tomorrow · ':'';
    const dateLabel=prefix+new Intl.DateTimeFormat('en-US',{timeZone:'UTC',weekday:'short',month:'short',day:'numeric',year:'numeric'}).format(new Date(bf('date').value+'T12:00:00Z'));
    const timeLabel=`${hour%12||12}:${String(minute).padStart(2,'0')} ${hour>=12?'PM':'AM'}`;
    $('#booking-date-label').textContent=dateLabel;$('#booking-time-label').textContent=timeLabel;
    daySlider.setAttribute('aria-valuetext',dateLabel);timeSlider.setAttribute('aria-valuetext',timeLabel);
    $('#booking-exact-date').value=bf('date').value;
    $('#booking-day-back').disabled=days===0;$('#booking-day-forward').disabled=days===Number(daySlider.max);
    $('#booking-time-back').disabled=minutes===0;$('#booking-time-forward').disabled=minutes===1425;
    previewTime();
  }
  function initializeBookingSliders(zone, savedDate, savedTime){
    const parts=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date()).map(p=>[p.type,p.value]));
    bookingBaseDate=`${parts.year}-${parts.month}-${parts.day}`;
    const next=Math.ceil((Number(parts.hour)*60+Number(parts.minute)+30)/15)*15;
    daySlider.max='3';daySlider.value=next>1425?'1':'0';timeSlider.value=String(next>1425?600:next);
    if(savedDate && savedTime){
      const days=Math.max(0,Math.round((Date.parse(savedDate+'T12:00:00Z')-Date.parse(bookingBaseDate+'T12:00:00Z'))/86400000));
      daySlider.max=String(Math.max(3,days));daySlider.value=String(days);
      const [hour,minute]=savedTime.split(':').map(Number);timeSlider.value=String(hour*60+minute);
    }
    $('#booking-exact-date').min=bookingBaseDate;$('#booking-exact-date').closest('details').open=false;renderBookingSliders();
  }
  daySlider.oninput=renderBookingSliders;timeSlider.oninput=renderBookingSliders;
  for(const [id,slider,amount] of [['booking-day-back',daySlider,-1],['booking-day-forward',daySlider,1],['booking-time-back',timeSlider,-15],['booking-time-forward',timeSlider,15]]){
    $('#'+id).onclick=()=>{slider.value=String(Math.max(Number(slider.min),Math.min(Number(slider.max),Number(slider.value)+amount)));renderBookingSliders();};
  }
  $('#booking-exact-date').onchange=()=>{
    const date=$('#booking-exact-date').value;
    if(!date||date<bookingBaseDate){$('#booking-exact-date').value=bf('date').value;return;}
    const days=Math.round((new Date(date+'T12:00:00Z')-new Date(bookingBaseDate+'T12:00:00Z'))/86400000);
    daySlider.max=String(Math.max(3,days));daySlider.value=String(days);renderBookingSliders();
  };
  function applyBookingZone(lead) {
    const zone=BMTLeadTime.zoneFor(lead), label=BMTLeadTime.labelFor(lead);
    const previous=bf('zone').value;
    bf('zone').value=zone ? label : '';
    $('#booking-zone-summary').textContent=zone ? 'Meeting times are shown in '+label+' time.' :
      'The company’s time zone is unverified. Use Gather Information to check its location before booking.';
    $('#booking-sliders').hidden=!zone;
    if(zone && (previous!==label || !bookingBaseDate)){
      initializeBookingSliders(zone,bf('date').value,bf('time').value);
    }
    previewTime();
  }
  async function openBooking(lead,note='',returnTo='calling'){
    if(callBusy)return;
    bookingReturn=returnTo;bookingLead=lead;currentJob=null;bookingForm.reset();
    bf('contact').value=lead.contact||'';bf('email').value=lead.email||'';bf('phone').value=lead.booking_phone||lead.phone||'';bf('note').value=note;
    bf('booking_project').value=lead.booking_project||'';bf('booking_area').value=lead.booking_area||'';
    $('#booking-heading').textContent='Book meeting';
    bookingBaseDate='';applyBookingZone(lead);
    $('#booking-company').textContent=bookingLead.company;$('#booking-result').hidden=true;bookingForm.hidden=false;error('booking-error','');
    try {
      const c=await connectionInfo();bf('host_id').replaceChildren(new Option('Choose a host',''));
      c.hosts.forEach(h=>bf('host_id').add(new Option(h.name+' · '+h.email,h.id)));
      if(c.hosts.length===1)bf('host_id').value=c.hosts[0].id;
      research.open(lead.id);updateBookingFormat();location.hash='booking';page('booking');previewTime();
    }catch(e){if(returnTo!=='calling')throw e;error('call-error',e.message);}
  }
  async function pendingBooking(leadId){jobs=(await api('/api/booking/jobs?lead_id='+leadId)).jobs;return jobs.find(j=>j.lead_id===leadId)||null;}
  async function reviewBooking(lead,returnTo='calling'){
    if(callBusy)return;const job=await pendingBooking(lead.id);if(!job)throw Error('No unfinished booking was found. Refresh this company and try again.');
    bookingLead=lead;bookingReturn=returnTo;$('#booking-company').textContent=lead.company;showResult(job);location.hash='booking';page('booking');
  }
  window.BMTBooking={open:openBooking,pending:pendingBooking,review:reviewBooking};
  $('#call-book').onclick=async()=>{if(!callBusy&&await canLeave())await openBooking(current(),$('#call-note').value);};
  document.addEventListener('crm-call-counts-refresh',refreshCounts);
  function previewTime(){
    const d=bf('date').value,t=bf('time').value,z=bf('zone').value;
    if(!d||!t||!z){$('#booking-time-preview').textContent='';return;}
    try{const utc=BMTSalesTime.instant(d,t,z);$('#booking-time-preview').textContent=`Their time: ${d} ${t} ${z} · Your time: `+new Intl.DateTimeFormat('en-US',{timeZone:'Etc/GMT+7',dateStyle:'medium',timeStyle:'short'}).format(utc)+' Vancouver';}
    catch(e){$('#booking-time-preview').textContent=e.message;}
  }
  bookingForm.oninput=e=>{previewTime();
    if(['booking_project','booking_area'].includes(e.target.name))research.fieldsChanged();
    if(e.target.name==='note'&&bookingLead){$('#call-note').value=bf('note').value;rememberDraft(bookingLead,bf('note').value);}};
  $('#booking-edit-email').onclick=async()=>{
    try{const data=await api('/api/leads/'+currentJob.lead_id);await openEmail(data.lead);}
    catch(e){$('#booking-result-state').textContent=e.message;}
  };
  function showResult(job){
    research.close();currentJob=job;bookingForm.hidden=true;$('#booking-result').hidden=false;
    const phoneBooking=job.booking_mode==='phone',number=job.phone||bookingLead?.booking_phone||bookingLead?.phone;
    $('#booking-heading').textContent=phoneBooking?'Phone booking':'Zoom booking';
    $('#booking-result-title').textContent=job.state==='complete'?(phoneBooking?'Phone call booked':'Zoom call booked'):'Booking needs attention';
    let details='Google Calendar invitation and BMT confirmation sent.';
    if(job.start&&BMTLeadTime.labels[job.zone]){
      const time=new Intl.DateTimeFormat('en-US',{timeZone:BMTLeadTime.labels[job.zone],dateStyle:'medium',timeStyle:'short'}).format(new Date(job.start));
      const appointment=phoneBooking?job.host+' will call '+number:job.host+' will meet the customer on Zoom';
      details=appointment+' · '+time+' '+job.zone+'. '+details;
    }
    $('#booking-result-state').textContent=job.state==='complete'?details:job.error||'Booking in progress. Check the provider before retrying.';
    const call=$('#booking-call');call.hidden=!phoneBooking||!number;
    if(!call.hidden){call.textContent='Call '+number;call.href=callbackHref(number);}else call.removeAttribute('href');
    for(const [id,url]of[['booking-zoom',phoneBooking?'':job.zoom_url],['booking-calendar',job.event_url]]){const link=$('#'+id);link.hidden=!url;if(url)link.href=url;else link.removeAttribute('href');}
    $('#booking-edit-email').hidden=job.state!=='complete';
    $('#booking-review-delivered').hidden=!job.can_review_confirmation;
    $('#booking-review-not-delivered').hidden=!job.can_review_confirmation;
    $('#booking-retry').hidden=job.state==='complete'||job.state==='review'||(job.busy&&!job.can_resume_calendar);
    $('#booking-abandon').hidden=job.state!=='failed'||!!job.zoom_url||!!job.event_id||!!job.event_url||!!job.busy;
    $('#booking-next').textContent=bookingReturn!=='calling'?'Back to '+bookingReturn.replace('prospects','active prospects'):job.state==='complete'?'Next lead →':'Back to calling';
  }
  bookingForm.onsubmit=async e=>{
    e.preventDefault();if(callBusy||$('#create-booking').disabled)return;callBusy=true;bookingForm.inert=true;$('#booking-research-controls').inert=true;$('#create-booking').disabled=true;$('#create-booking').textContent='Booking…';
    try{
      const data=Object.fromEntries(new FormData(bookingForm));Object.assign(data,{booking_photo_id:research.photoId(),revision:bookingLead.revision,list_id:bookingReturn==='calling'?listId:null});
      const job=await api(`/api/leads/${bookingLead.id}/book`,{method:'POST',body:JSON.stringify(data)});
      $('#call-note').value='';showResult(job);await load();await refreshLists();
    }catch(e){error('booking-error',e.message+' If the connection was interrupted, return to Calling and review the booking before trying again.');}
    finally{callBusy=false;bookingForm.inert=false;$('#booking-research-controls').inert=false;updateBookingFormat();}
  };
  $('#resume-booking').onclick=()=>{bookingReturn='calling';bookingLead=current();$('#booking-company').textContent=bookingLead.company;showResult(jobFor(bookingLead));location.hash='booking';page('booking');};
  $('#booking-retry').onclick=async()=>{
    if(callBusy)return;
    const reviewed=currentJob.confirmation_review_required?confirm('Check Sent mail for this exact confirmation first. Continue only if you confirmed it was not delivered. If it is already there, cancel and choose “Confirmation is already in Sent mail”.'):false;
    if(currentJob.confirmation_review_required&&!reviewed)return;
    callBusy=true;$('#booking-retry').disabled=true;
    try{showResult(await api(`/api/booking/jobs/${currentJob.id}/resume`,{method:'POST',body:JSON.stringify({reviewed_sent_mail:reviewed})}));await load();await refreshLists();}
    catch(e){$('#booking-result-state').textContent=e.message;}
    finally{callBusy=false;$('#booking-retry').disabled=false;}
  };
  $('#booking-review-delivered').onclick=async()=>{
    if(callBusy||!currentJob)return;
    const proof=prompt('After checking Sent mail, record the matching recipient, subject and sent date. This marks the existing email delivered without sending another one.');
    if(!proof?.trim())return;
    callBusy=true;$('#booking-review-delivered').disabled=true;
    try{showResult(await api(`/api/booking/jobs/${currentJob.id}/review-confirmation`,{method:'POST',body:JSON.stringify({version:currentJob.booking_version,delivered:true,proof:proof.trim()})}));await load();await refreshLists();}
    catch(e){$('#booking-result-state').textContent=e.message;}
    finally{callBusy=false;$('#booking-review-delivered').disabled=false;}
  };
  $('#booking-review-not-delivered').onclick=async()=>{
    if(callBusy||!currentJob)return;
    const proof=prompt('Check Sent mail for the matching recipient, subject and meeting date. If the confirmation is absent, record what you checked. Continuing will retry the existing confirmation.');
    if(!proof?.trim())return;
    callBusy=true;$('#booking-review-not-delivered').disabled=true;
    try{
      const reviewed=await api(`/api/booking/jobs/${currentJob.id}/review-confirmation`,{method:'POST',body:JSON.stringify({version:currentJob.booking_version,delivered:false,proof:proof.trim()})});
      showResult(await api(`/api/booking/jobs/${reviewed.id}/resume`,{method:'POST',body:JSON.stringify({reviewed_sent_mail:true})}));await load();await refreshLists();
    }catch(e){$('#booking-result-state').textContent=e.message;}
    finally{callBusy=false;$('#booking-review-not-delivered').disabled=false;}
  };
  $('#booking-back').onclick=()=>{if(callBusy)return;if(!bookingForm.hidden && !confirm('Leave this booking without sending?'))return;location.hash=bookingReturn;};
  $('#booking-next').onclick=async()=>{if(callBusy)return;if(currentJob?.state==='complete'&&current()?.id===bookingLead?.id)await next();location.hash=bookingReturn;};
  $('#booking-abandon').onclick=async()=>{
    if(callBusy)return;callBusy=true;
    try{await api(`/api/booking/jobs/${currentJob.id}/abandon`,{method:'POST',body:'{}'});await refreshLists();location.hash=bookingReturn;}
    catch(e){$('#booking-result-state').textContent=e.message;}
    finally{callBusy=false;}
  };
  window.addEventListener('beforeunload',e=>{
    const lead=queue.find(l=>l.id===displayedLeadId),draft=lead&&localDraft(lead.id);
    if(draft)fetch(`/api/calling/leads/${lead.id}/notes`,{method:'POST',keepalive:true,headers:{'Content-Type':'application/json','X-CSRF-Token':$('meta[name=csrf]').content},body:JSON.stringify({text:draft.text,version:draft.version})}).catch(()=>{});
    if(callBusy||draft){e.preventDefault();e.returnValue='';}
  });
  document.addEventListener('crm-leads-updated',refreshCounts);
  refreshCounts();
  setInterval(()=>{if(!document.hidden)refreshCounts();},30000);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshCounts();});
  route();
})();
