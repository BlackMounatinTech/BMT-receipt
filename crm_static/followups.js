(() => {
 let rows=[],selected=null,filter='all',sort='due',busy=false,request=0,lastRemoved=null,root,errorMessage='',promoting=null,notice='';
 try{lastRemoved=JSON.parse(localStorage.getItem('bmt-followup-deleted')||'null');}catch{}
 const E=(tag,cls,text)=>{const e=document.createElement(tag);e.className=cls||'';if(text!=null)e.textContent=text;return e;};
 const today=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'America/Vancouver',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
 const dateLabel=d=>d?new Date(d+'T12:00:00Z').toLocaleDateString('en-US',{timeZone:'UTC',dateStyle:'medium'}):'No date set';
 const stamp=d=>d?new Date(d).toLocaleString('en-US',{timeZone:'America/Vancouver',dateStyle:'medium',timeStyle:'short'}):'No calls logged';
 const key=id=>'bmt-followup-draft:'+id;
 const promotionKey=id=>'bmt-prospect-promotion:'+id;
 const promotionDraft=l=>{try{return JSON.parse(localStorage.getItem(promotionKey(l.id)))||{reason:'',tier:'2'};}catch{return {reason:'',tier:'2'};}};
 const rememberPromotion=()=>{const reason=document.getElementById('fu-promotion-reason'),tier=document.getElementById('fu-promotion-tier');if(promoting&&reason&&tier)try{localStorage.setItem(promotionKey(promoting),JSON.stringify({reason:reason.value,tier:tier.value}));}catch{}};
 const draft=l=>{try{return JSON.parse(localStorage.getItem(key(l.id)))||{notes:l.call_notes,date:l.follow_up||''};}catch{return {notes:l.call_notes,date:l.follow_up||''};}};
 const remember=()=>{const l=rows.find(x=>x.id===selected),n=document.getElementById('fu-notes'),d=document.getElementById('fu-date');if(l&&n&&d){try{localStorage.setItem(key(l.id),JSON.stringify({notes:n.value,date:d.value}));}catch{}}};
 async function send(action,extra={}){
  if(busy)return false;const l=rows.find(x=>x.id===selected);if(!l)return false;
  remember();const d=draft(l);errorMessage='';busy=true;draw();
  try{
   const r=await api('/api/followups/'+l.id,{method:'POST',body:JSON.stringify({action,revision:l.revision,note_version:l.note_version,notes:d.notes,follow_up:d.date,...extra})});
   if(action==='promote'){localStorage.removeItem(promotionKey(l.id));promoting=null;notice=l.company+' moved to Active prospects · Tier '+extra.prospect_tier+'. Your reason is saved in their profile notes.';if(typeof markCRMStale==='function')markCRMStale();}
   localStorage.removeItem(key(l.id));if(action==='remove'){lastRemoved={id:l.id,revision:r.revision,company:l.company};localStorage.setItem('bmt-followup-deleted',JSON.stringify(lastRemoved));}
   if(action!=='save'){const shown=show(),i=shown.findIndex(x=>x.id===l.id);selected=shown[i+1]?.id||shown[0]?.id;}
   await load();document.dispatchEvent(new Event('crm-call-counts-refresh'));return true;
  }catch(e){showError(e.message);return false;}finally{busy=false;draw();}
 }
 function showError(message){errorMessage=message;const e=document.getElementById('fu-error');if(e){e.textContent=message;e.hidden=false;}}
 function button(text,fn,cls=''){const b=E('button',cls,text);b.type='button';b.disabled=busy;b.onclick=fn;return b;}
 function show(){const query=document.getElementById('search').value.trim().toLowerCase();return rows.filter(l=>(filter==='all'||filter==='due'&&l.follow_up&&l.follow_up<=today()||filter==='upcoming'&&l.follow_up>today()||filter==='undated'&&!l.follow_up)&&(!query||[l.company,l.contact,l.phone,l.email,l.location,l.need,l.call_notes].join(' ').toLowerCase().includes(query))).sort((a,b)=>sort==='company'?a.company.localeCompare(b.company):sort==='attempts'?b.call_count-a.call_count:(a.follow_up||'9999').localeCompare(b.follow_up||'9999')||a.company.localeCompare(b.company));}
 function draw(){
  if(!root||location.hash!=='#followups')return;root.replaceChildren();
  const tools=E('div','fu-toolbar');for(const [id,label] of [['all','All'],['due','Due / overdue'],['upcoming','Upcoming'],['undated','No date']]){const b=button(label,()=>{remember();filter=id;draw();});b.setAttribute('aria-pressed',String(filter===id));tools.append(b);}
  const label=E('label','','Sort');const select=E('select');select.setAttribute('aria-label','Sort follow-ups');for(const [v,t] of [['due','Next follow-up first'],['attempts','Most calls first'],['company','Company A–Z']])select.add(new Option(t,v));select.value=sort;select.onchange=()=>{remember();sort=select.value;draw();};label.append(select);tools.append(label);root.append(tools);
  root.append(E('p','booking-hint','Callbacks before a company has expressed interest, such as “call the owner on Monday.” Move them to Active prospects once interested, or deliberately choose a strong fit and record your reason. They leave this queue and you manage their next steps there.'));
  if(notice){const status=E('p','fu-promotion-notice',notice);status.setAttribute('role','status');root.append(status);}
  if(lastRemoved){const undo=E('div','fu-undo');undo.append(E('span','',lastRemoved.company+' moved to Called.'),button('Undo',async()=>{if(busy)return;busy=true;try{await api('/api/followups/'+lastRemoved.id,{method:'POST',body:JSON.stringify({action:'restore',revision:lastRemoved.revision})});selected=lastRemoved.id;lastRemoved=null;localStorage.removeItem('bmt-followup-deleted');await load();}catch(e){showError(e.message);}finally{busy=false;draw();}}));root.append(undo);}
  const err=E('p','error');err.id='fu-error';err.hidden=!errorMessage;err.textContent=errorMessage;err.setAttribute('role','alert');root.append(err);
  const shown=show();if(!shown.some(l=>l.id===selected))selected=shown[0]?.id;
  const caption=E('p','booking-hint',shown.length+' of '+rows.length+' follow-ups');root.append(caption);
  if(!shown.length){root.append(E('p','empty','No follow-ups match this view.'));return;}
  const layout=E('div','fu-layout'),list=E('nav','fu-list');list.setAttribute('aria-label','Follow-up companies');
  for(const l of shown){const b=button('',()=>{remember();selected=l.id;draw();},'fu-list-item'+(l.id===selected?' selected':''));b.setAttribute('aria-current',String(l.id===selected));b.append(E('strong','',l.company),E('span','',dateLabel(l.follow_up)+' · '+l.call_count+(l.call_count===1?' call':' calls')));b.append(E('p','fu-note-preview',draft(l).notes?.trim()||'No callback notes yet'));list.append(b);}
  const l=shown.find(x=>x.id===selected),card=E('section','fu-card');card.setAttribute('aria-label','Selected follow-up');
  card.append(E('h2','',l.company));
  const d=draft(l),notesLabel=E('label','','Follow-up notes'),notes=E('textarea');notes.id='fu-notes';notes.rows=4;notes.maxLength=10000;notes.value=d.notes;notes.disabled=busy;notes.oninput=remember;notesLabel.append(notes);notesLabel.className='fu-priority-notes';card.append(notesLabel);
  const phone=E('a','call-phone',l.phone||'No phone number saved');if(l.phone)phone.href='tel:'+l.phone.replace(/[^+\d]/g,'');card.append(phone);
  card.append(E('p','',l.contact||'Contact name not saved'),E('p','booking-hint',l.location||'Location not saved'));
  if(l.meeting_followup_reason)card.append(E('p','booking-hint',l.meeting_followup_reason==='reschedule_pending'?'Awaiting a new meeting time':'Missed meeting · follow up'));
  const contacts=E('div','fu-contact');if(l.email){const a=E('a','',l.email);a.href='mailto:'+l.email;contacts.append(a);}else contacts.append(E('span','booking-hint','Email not saved'));
  if(l.website&&/^https?:\/\//i.test(l.website)){const a=E('a','','Company website');a.href=l.website;a.target='_blank';a.rel='noopener';contacts.append(a);}card.append(contacts);
  try{const zone=BMTLeadTime.zoneFor(l);if(zone){const c=BMTLeadTime.clock(zone);card.append(E('p','booking-hint','Their time: '+c.time+' · '+c.label));}const h=BMTBusinessHours.describe(l.business_hours,BMTLeadTime.zoneFor(l));card.append(E('p','booking-hint',[h.text,h.today].filter(Boolean).join(' · ')));}catch{}
  card.append(E('div','fu-history-summary',l.call_count+' logged calls · Last: '+stamp(l.last_called_at)+(l.last_call_outcome?' · '+l.last_call_outcome:'')));
  if(l.need){const research=E('details');research.append(E('summary','','Advertising notes'),E('p','fu-research',l.need));card.append(research);}
  const date=E('input');date.id='fu-date';date.type='date';date.value=d.date;date.disabled=busy;date.onchange=remember;const dateLabelEl=E('label','','Follow-up date (optional)');dateLabelEl.append(date);card.append(dateLabelEl);
  const actions=E('div','fu-actions');
  const returnedMeeting=l.booking_job?.state==='complete' && !!l.meeting_followup_reason && l.status!=='Call booked';
  if(l.booking_job&&!returnedMeeting){
   card.append(E('p','booking-hint','A booking already exists: '+l.booking_job.state.replaceAll('_',' ')+'. Review it before recording another call.'));
   actions.append(button('Continue booking',async()=>{remember();try{await window.BMTBooking.review(l,'followups');}catch(e){showError(e.message);}},'primary'),button('Edit contact details',()=>{remember();openLead(l);}));
  }else actions.append(button('Save notes / date',()=>send('save')),button('No answer · next',()=>send('No answer')),button('Follow up · next',()=>send('Follow up')),button('Not interested · next',()=>send('Not interested')),button('Book sales call',async()=>{const id=l.id;if(await send('save')){const updated=rows.find(x=>x.id===id);if(updated)try{if(returnedMeeting){await openLead(updated);field('status').value='Call booked';callFields();field('call_date').focus();}else await window.BMTBooking.open(updated,draft(updated).notes,'followups');}catch(e){showError(e.message);}}},'primary'),button('Edit contact details',()=>{remember();openLead(l);}),button(l.stage==='Prospect'?'Move to Tier 2':'Remove from Follow-ups',()=>send(l.stage==='Prospect'?'nurture':'remove')));card.append(actions);
  card.append(E('p','booking-hint','Notes stay on this device while typing. Save notes or record an outcome to sync them to the CRM.'));
  if(l.call_history.length){const history=E('details');history.append(E('summary','','Recent call attempts'));for(const e of l.call_history)history.append(E('p','booking-hint',stamp(e.created_at)+' · '+e.outcome));card.append(history);}
  if(l.stage==='Cold'&&!l.booking_job){
   const promotion=E('section','fu-promote');
   if(promoting!==l.id)promotion.append(button('Move to Active Prospects',()=>{remember();promoting=l.id;draw();document.getElementById('fu-promotion-reason')?.focus();},'primary'));
   else{
    const saved=promotionDraft(l);promotion.append(E('h3','','Move to Active Prospects'),E('p','','Choose this company because they expressed interest or because you see a strong fit. Your reason will be saved in their profile notes.'));
    const reasonLabel=E('label','','Why are you choosing them?'),reason=E('textarea');reason.id='fu-promotion-reason';reason.rows=4;reason.maxLength=4000;reason.value=saved.reason;reason.placeholder='Example: They have not expressed interest yet, but I believe we can provide strong value because…';reason.disabled=busy;reason.oninput=rememberPromotion;reasonLabel.append(reason);
    const tierLabel=E('label','','Prospect tier'),tier=E('select');tier.id='fu-promotion-tier';for(const [value,label] of [['2','Tier 2 · Nurture'],['1','Tier 1 · Ready to book']])tier.add(new Option(label,value));tier.value=saved.tier;tier.disabled=busy;tier.onchange=rememberPromotion;tierLabel.append(tier);
    promotion.append(reasonLabel,tierLabel,button('Move prospect',()=>{rememberPromotion();const draft=promotionDraft(l);if(!draft.reason.trim()){showError('Add why you are choosing this company before moving it.');document.getElementById('fu-promotion-reason')?.focus();return;}return send('promote',{reason:draft.reason,prospect_tier:Number(draft.tier)});},'primary'),button('Cancel move',()=>{rememberPromotion();promoting=null;draw();}));
   }
   card.append(promotion);
  }
  layout.append(list,card);root.append(layout);
 }
 async function load(){const mine=++request;const data=await api('/api/followups');if(mine!==request)return;rows=data.leads.filter(l=>l.stage!=='Prospect');const summary=document.getElementById('summary');if(location.hash==='#followups')summary.textContent=rows.length+' follow-ups · '+rows.filter(l=>l.follow_up&&l.follow_up<=today()).length+' due / overdue · '+rows.filter(l=>!l.follow_up).length+' without a date';draw();}
 window.BMTFollowups={open(node){root=node;load().catch(e=>{node.textContent='Could not load follow-ups: '+e.message;});}};
})();
