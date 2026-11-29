/* Compact inbox. Refresh never resets the page or sends messages. */
window.OutreachInboxTable=(()=>{
 let page=0,lastKey='',lastPage=0,handoff=null;
 const $=s=>document.querySelector(s),el=(tag,cls,text)=>{const e=document.createElement(tag);e.className=cls||'';if(text!==undefined)e.textContent=text;return e;};
 function render(rows,{key,open,pushed,revealId}){
  const root=$('#lead-list'),size=50;
  const oldWrap=root.querySelector?.('.outreach-table-wrap'),sameView=key===lastKey;
  const oldScroll={top:oldWrap?.scrollTop||0,left:oldWrap?.scrollLeft||0};
  if(!sameView){page=0;lastKey=key;}
  if(revealId){const index=rows.findIndex(row=>row.id===revealId);if(index>=0)page=Math.floor(index/size);}
  page=Math.max(0,Math.min(page,Math.ceil(rows.length/size)-1));
  const preserveScroll=sameView&&page===lastPage;lastPage=page;
  root.replaceChildren();
  if(!rows.length){const box=el('div','empty');box.append(el('h2','','No conversations in this view.'),el('p','','Unanswered outreach is under Waiting, then Old outreach after three days. Nothing is deleted.'));root.append(box);return;}
  root.append(el('p','outreach-scroll-hint','Scroll sideways for all columns. The action buttons stay on the right.'));
  const wrap=el('div','outreach-table-wrap'),table=el('table','outreach-table'),thead=el('thead'),tr=el('tr');
  wrap.tabIndex=0;wrap.setAttribute('role','region');wrap.setAttribute('aria-label','Outreach conversations. Scroll for more rows and columns.');
  for(const text of ['Company','Platform','Conversation','Last activity','Latest message','Actions']){const th=el('th','',text);th.scope='col';tr.append(th);}thead.append(tr);table.append(thead);
  const body=el('tbody');
  for(const lead of rows.slice(page*size,(page+1)*size)){
   const row=el('tr',lead.new_reply?'unread':'');
   const company=el('td'),name=el('button','outreach-company',lead.company);name.type='button';name.onclick=()=>open(lead);company.append(name);if(lead.contact)company.append(el('small','',lead.contact));if(lead.location)company.append(el('small','',lead.location));
   const platform=el('td','',lead.contact_method||'Not recorded');
   const listId=OutreachList.handoffListId(lead),warm=listId==='warm-leads',completed=!!lead.dm_call_handoff?.completed;
   const state=el('td');if(lead.new_reply)state.append(el('span','badge new-reply','New reply'));state.append(el('span','',listId?OutreachList.callListName(listId)+' · '+(warm&&!lead.has_human_reply&&lead.conversation_state==='Waiting on them'?'Pending · No human reply yet':lead.conversation_state):lead.outreach_archived?'Old outreach':lead.conversation_state));
   const date=el('td','outreach-date',activityLabel(lead.last_activity_at));date.title='First contacted: '+OutreachList.label(lead.last_dm_contacted_at||lead.last_contacted_at);
   const last=lead.last_message,preview=el('td','outreach-preview'),excerpt=el('span','outreach-message-text',last?((last.direction==='inbound'?'Them: ':'You: ')+last.text).slice(0,200):'No captured message');excerpt.title=excerpt.textContent;preview.append(excerpt);
   const actions=el('td','outreach-row-actions'),view=el('button','','Open');view.type='button';view.onclick=()=>open(lead);actions.append(view);
   const unavailable=['Closed','Meeting booked'].includes(lead.conversation_state)||['Won','Lost','Call booked'].includes(lead.status);
   const push=el('button','',listId==='dm-leads'?(completed?'Return to DM leads':'In DM leads'):warm?'Move to DM leads':'Push to call list');push.type='button';push.disabled=listId==='dm-leads'&&!completed||unavailable;push.onclick=()=>showHandoff(lead,pushed,'dm-leads');actions.append(push);
   if(listId!=='dm-leads'){const select=el('button','',warm?(completed?'Return to Warm Leads':'In Warm Leads'):'Add to Warm Leads');select.type='button';select.disabled=warm&&!completed||unavailable;select.onclick=()=>showHandoff(lead,pushed,'warm-leads');actions.append(select);}
   row.append(company,platform,state,date,preview,actions);body.append(row);
  }
  table.append(body);wrap.append(table);root.append(wrap);
  if(preserveScroll&&oldWrap){wrap.scrollTop=oldScroll.top;wrap.scrollLeft=oldScroll.left;}
  const pager=el('div','outreach-pagination'),previous=el('button','','Previous'),next=el('button','','Next');previous.type=next.type='button';previous.disabled=page===0;next.disabled=(page+1)*size>=rows.length;
  previous.onclick=()=>{page--;render(rows,{key,open,pushed});};next.onclick=()=>{page++;render(rows,{key,open,pushed});};
  pager.append(previous,el('span','',`${page*size+1}–${Math.min(rows.length,(page+1)*size)} of ${rows.length}`),next);root.append(pager);
 }
 function showHandoff(lead,done,listId){
  const manual=listId==='warm-leads';handoff={lead,done,listId};
  $('#dm-handoff-title').textContent=manual?'Add to Warm Leads':OutreachList.handoffListId(lead)==='warm-leads'?'Move to DM leads':'Push to DM leads';
  $('#dm-handoff-purpose').textContent=manual?(lead.has_human_reply?'Manually selected for a call.':'Manually selected for a call. No human reply is recorded.'):'Confirm their agreement before adding them to DM leads.';
  $('#dm-handoff-company').textContent=lead.company;$('#dm-handoff-phone').value=lead.phone||'';
  const promoting=!manual&&OutreachList.handoffListId(lead)==='warm-leads'||!!lead.dm_call_handoff?.completed;
  const summary=$('#dm-handoff-summary');summary.value=promoting?'':lead.dm_call_handoff?.summary||(lead.last_message?.direction==='inbound'&&lead.last_message.classification!=='Auto-reply'?lead.last_message.text.slice(0,800):'');summary.placeholder=manual?'Why are you selecting this company, and when should you call?':'What did you discuss, what did they agree to, and when should you call?';
  const zone=$('#dm-handoff-zone');zone.replaceChildren();for(const [name,value] of [['Choose company time zone',''],...Object.entries(BMTLeadTime.labels).filter(([name])=>name!=='Vancouver')]){const option=el('option','',name);option.value=value;zone.append(option);}zone.value=BMTLeadTime.zoneFor(lead);
  let hours;try{hours=typeof lead.business_hours==='string'?JSON.parse(lead.business_hours):lead.business_hours;}catch{}
  const days=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'];$('#dm-handoff-hours').textContent=hours?.source?days.map((day,i)=>day+': '+BMTBusinessHours.intervals(hours.weekly?.[String(i)])).join('\n')+'\n'+hours.source:'Hours not checked yet. Research and save them before moving this lead.';
  const source=$('#dm-handoff-hours-source');source.hidden=!hours?.source_url;source.href=hours?.source_url||'';
  $('#dm-handoff-edit-hours').onclick=()=>{
   const context=$('#dm-handoff-summary').value,phone=$('#dm-handoff-phone').value,agreed=$('#dm-handoff-agreed').checked,current=handoff;
   window.BMTResearch.open(current.lead,updated=>{Object.assign(current.lead,updated);showHandoff(current.lead,current.done,current.listId);$('#dm-handoff-summary').value=context;$('#dm-handoff-phone').value=phone;$('#dm-handoff-agreed').checked=agreed;});
  };
  $('#dm-handoff-agreement').hidden=manual;$('#dm-handoff-agreed').checked=false;$('#dm-handoff-agreed').required=!manual;
  $('#dm-handoff-error').textContent='';$('#dm-handoff-submit').textContent=manual?'Add to Warm Leads':'Push to DM leads';$('#dm-handoff-submit').disabled=false;$('#dm-handoff').showModal();
 }
 $('#dm-handoff-close').onclick=()=>$('#dm-handoff').close();
 $('#dm-handoff-form').onsubmit=async e=>{
  e.preventDefault();if(!handoff)return;const current=handoff,manual=current.listId==='warm-leads';$('#dm-handoff-error').textContent='';
  if(!manual&&!$('#dm-handoff-agreed').checked){$('#dm-handoff-error').textContent='Confirm that they agreed to a phone call.';return;}
  $('#dm-handoff-submit').disabled=true;
  try{const result=await api('/api/outreach-inbox/'+current.lead.id+'/call-list',{method:'POST',body:JSON.stringify({revision:current.lead.revision,phone:$('#dm-handoff-phone').value,summary:$('#dm-handoff-summary').value,zone:$('#dm-handoff-zone').value,list_id:current.listId,new_call_cycle:!!current.lead.dm_call_handoff?.completed,manually_selected:manual,agreed:!manual&&$('#dm-handoff-agreed').checked})});$('#dm-handoff').close();await current.done(result.list_id||current.listId);}
  catch(err){$('#dm-handoff-error').textContent=err.message;}
  finally{$('#dm-handoff-submit').disabled=false;}
 };
 return {render};
})();
