(() => {
 const $=s=>document.querySelector(s),details=$('#sales-close-details'),schedule=$('#sales-onboarding-details'),workspace=$('#sales-close-workspace');
 const fields=['email','receipt_client_name','receipt_client_location','payment_plan','payment_reference','date','time','zone','host_id'];
 const input=k=>details.elements.namedItem(k)||schedule.elements.namedItem(k);
 let record=null,selected='',busy=false,ticket=0,preview=null,previewKind='',baseDate='';
 const daySlider=$('#sales-onboarding-day'),timeSlider=$('#sales-onboarding-time');
 const abandon=document.createElement('button');abandon.id='sales-abandon-onboarding';abandon.type='button';abandon.textContent='Release unused draft / choose another time';abandon.hidden=true;schedule.append(abandon);
 const error=m=>{$('#sales-close-error').textContent=m||'';$('#sales-close-error').hidden=!m;};
 const state=m=>$('#sales-close-state').textContent=m;
 const contractState=()=>record?.contract_status==='Signed'?'Contract signed.':'Contract awaiting signature.';
 const isTestRun=()=>window.BMTSalesCall?.isTestRun?.()===true;
 const testMessage='Test run: saving, emails, payment confirmation and booking are disabled. Choose Real meeting when this is an actual client call.';
 function requireRealMeeting(){if(isTestRun())throw Error(testMessage);}
 const modeDisabled=new Map();
 function restoreModeControls(){for(const [element,disabled] of modeDisabled)element.disabled=disabled;modeDisabled.clear();}
 function modeControls(){
  if(!isTestRun()){restoreModeControls();return;}
  for(const selector of ['#sales-close-details button[type="submit"]','#sales-onboarding-details button[type="submit"]','#sales-preview-payment','#sales-preview-package','#sales-close-send','#sales-confirm-payment','#sales-book-onboarding','#sales-receipt-upload button[type="submit"]','#sales-abandon-onboarding']){
   const element=$(selector);if(!element)continue;if(!modeDisabled.has(element))modeDisabled.set(element,!!element.disabled);element.disabled=true;
  }
  state(testMessage);
 }
 const key=id=>'bmt-close-draft:'+id;
 function values(){return Object.fromEntries(fields.map(k=>[k,input(k).value]));}
 function draft(){if(record&&!isTestRun())try{localStorage.setItem(key(record.lead_id),JSON.stringify({data:values(),revision:record.revision}));}catch(_){}}
 function invalidate(){preview=null;$('#sales-close-preview').hidden=true;draft();}
 function renderTime(){
  const z=input('zone').value;if(!BMTSalesTime.zones[z])return;
  input('date').value=BMTSalesTime.add(baseDate,Number(daySlider.value));input('time').value=BMTSalesTime.timeValue(Number(timeSlider.value));
  const days=Number(daySlider.value),label=(days===0?'Today · ':days===1?'Tomorrow · ':'')+new Intl.DateTimeFormat('en-US',{timeZone:'UTC',weekday:'short',month:'short',day:'numeric'}).format(new Date(input('date').value+'T12:00:00Z'));
  $('#sales-onboarding-date-label').textContent=label;$('#sales-onboarding-time-label').textContent=BMTSalesTime.clock(Number(timeSlider.value));
  daySlider.setAttribute('aria-valuetext',label);timeSlider.setAttribute('aria-valuetext',$('#sales-onboarding-time-label').textContent);$('#sales-onboarding-exact-date').value=input('date').value;
  try{const utc=BMTSalesTime.instant(input('date').value,input('time').value,z);$('#sales-onboarding-time-preview').textContent='Their time: '+BMTSalesTime.clock(Number(timeSlider.value))+' '+z+' · Your time: '+new Intl.DateTimeFormat('en-US',{timeZone:'Etc/GMT+7',dateStyle:'medium',timeStyle:'short'}).format(utc);}
  catch(e){$('#sales-onboarding-time-preview').textContent=e.message;}
 }
 function initializeTime(){
  const z=input('zone').value;$('#sales-company-zone').textContent=z?z+' · carried over from this prospect':'Not saved — set the company time zone on its lead record.';
  if(!BMTSalesTime.zones[z]){daySlider.disabled=timeSlider.disabled=$('#sales-time-earlier').disabled=$('#sales-time-later').disabled=true;return;}
  baseDate=BMTSalesTime.today(z);const saved=input('date').value||BMTSalesTime.add(baseDate,1);
  const days=Math.round((new Date(saved+'T12:00:00Z')-new Date(baseDate+'T12:00:00Z'))/86400000);daySlider.min=String(Math.min(0,days));daySlider.max=String(Math.max(14,days));daySlider.value=String(days);
  const t=(input('time').value||'09:00').split(':').map(Number);const minutes=t[0]*60+t[1];timeSlider.step=String(minutes%15===0?15:minutes%5===0?5:1);timeSlider.min=String(Math.min(360,minutes));timeSlider.max=String(Math.max(1200,minutes));timeSlider.value=String(minutes);$('#sales-onboarding-exact-date').min=baseDate;
  const locked=record.meeting?.state==='complete';daySlider.disabled=timeSlider.disabled=$('#sales-onboarding-exact-date').disabled=locked;$('#sales-time-earlier').disabled=$('#sales-time-later').disabled=locked;renderTime();
 }
 daySlider.oninput=timeSlider.oninput=()=>{renderTime();invalidate();};
 $('#sales-time-earlier').onclick=()=>{timeSlider.value=String(Math.max(Number(timeSlider.min),Number(timeSlider.value)-15));renderTime();invalidate();};
 $('#sales-time-later').onclick=()=>{timeSlider.value=String(Math.min(Number(timeSlider.max),Number(timeSlider.value)+15));renderTime();invalidate();};
 $('#sales-onboarding-exact-date').onchange=()=>{const date=$('#sales-onboarding-exact-date').value;if(!date||date<baseDate)return;const days=Math.round((new Date(date+'T12:00:00Z')-new Date(baseDate+'T12:00:00Z'))/86400000);daySlider.max=String(Math.max(14,days));daySlider.value=String(days);renderTime();invalidate();};
 function apply(data){
  restoreModeControls();
  record=data;selected=String(data.lead_id);const host=input('host_id');host.replaceChildren();for(const h of data.hosts)host.add(new Option(h.name,h.id));
  for(const k of fields)input(k).value=data.data[k]||'';
  const paid=!!data.data.payment_confirmed,hasReceipt=data.documents.some(d=>d.kind==='Receipt');input('email').readOnly=!!data.is_test;$('#sales-close-test-mode').hidden=!data.is_test;$('#sales-preview-package').textContent=data.is_test?'Preview test package email':'Preview receipt, contract & onboarding email';$('#sales-payment-checked').disabled=!!data.is_test;$('#sales-payment-status').textContent=paid?'Payment confirmed. '+(hasReceipt?'Receipt attached. ':'')+'Customer profile created. '+contractState():'Not confirmed yet. '+contractState();
  $('#sales-confirm-payment').disabled=paid||!!data.is_test;input('payment_plan').disabled=paid;$('#sales-book-onboarding').disabled=!!data.is_test||!paid||data.meeting?.state==='complete';
  for(const k of ['receipt_client_name','receipt_client_location'])input(k).readOnly=paid;
  const meeting=data.meeting;abandon.hidden=!meeting?.can_abandon;$('#sales-onboarding-status').textContent=meeting?meeting.state==='complete'?'Onboarding booked: '+new Intl.DateTimeFormat('en-US',{timeZone:meeting.timezone,dateStyle:'full',timeStyle:'short'}).format(new Date(meeting.start))+' · '+meeting.zone+' · 20 minutes':meeting.state==='abandoned'?'Unused draft released. Choose another onboarding time.':meeting.error||'Booking in progress. Check Zoom and Calendar.':'Not booked yet.';
  for(const k of ['date','time','zone','host_id'])input(k).disabled=meeting?.state==='complete';
  initializeTime();
  for(const e of $('#sales-receipt-upload').elements)e.disabled=!paid;
  const docs=$('#sales-close-documents');docs.replaceChildren();for(const d of data.documents){const a=document.createElement('a');a.textContent=d.kind==='Contract'?(d.signed?'Signed contract: '+d.filename:'Contract: BMT Marketing Services Agreement'+(d.default?' · included':'')):d.kind+': '+d.filename;a.href='/api/leads/'+data.lead_id+'/sales-close/document/'+d.kind;a.target='_blank';a.rel='noopener';const p=document.createElement('p');p.append(a);docs.append(p);}
  const sent=data.messages.filter(m=>m.state==='sent');state(sent.length?sent.map(m=>(m.kind==='payment'?'Payment email':'Package email')+' sent.').join(' '):'Send each email when you are ready.');modeControls();
 }
 async function choose(id){
  draft();const current=++ticket;record=null;selected=String(id||'');workspace.hidden=true;$('#sales-close-empty').hidden=!!id;preview=null;$('#sales-close-preview').hidden=true;error('');
  $('#sales-payment-checked').checked=false;$('#sales-receipt-upload').reset();
  if(!id)return;
  try{const data=await api('/api/leads/'+id+'/sales-close');if(current!==ticket)return;apply(data);workspace.hidden=false;
   try{const saved=JSON.parse(localStorage.getItem(key(id))||'null');if(!isTestRun()&&saved&&saved.revision===data.revision){for(const k of fields)if(k!=='zone'&&Object.hasOwn(saved.data,k)&&!(data.data.payment_confirmed&&['receipt_client_name','receipt_client_location'].includes(k)))input(k).value=saved.data[k]||'';initializeTime();}}catch(_){}
  }catch(e){if(current===ticket){workspace.hidden=false;error(e.message);}}
 }
 async function saveDetails(){
  requireRealMeeting();
  if(!record)throw Error('Choose a booked prospect first.');if(!input('email').reportValidity()||!input('payment_plan').reportValidity())throw Error('Choose the payment option and check the email.');
  const data=await api('/api/leads/'+record.lead_id+'/sales-close',{method:'POST',body:JSON.stringify({revision:record.revision,data:values()})});apply(data);localStorage.removeItem(key(data.lead_id));return data;
 }
 async function action(fn){
  if(busy||!record)return;if(isTestRun()){error(testMessage);state(testMessage);modeControls();return;}busy=true;workspace.inert=true;$('#sales-prospect').disabled=true;error('');state('Working…');
  try{await fn();}catch(e){error(e.message);draft();state('Not completed. Your saved details are kept.');}finally{busy=false;workspace.inert=false;$('#sales-prospect').disabled=false;modeControls();}
 }
 details.oninput=schedule.oninput=invalidate;
 details.onsubmit=schedule.onsubmit=e=>{e.preventDefault();action(async()=>{await saveDetails();state('Close details saved.');});};
 async function showPreview(kind){if(record.is_test&&kind==='package')kind='test';await saveDetails();requireRealMeeting();const p=await api('/api/leads/'+record.lead_id+'/sales-close/email/'+kind);preview=p;previewKind=kind;
  $('#sales-close-recipient').textContent='From: '+p.sender+' · To: '+p.to;$('#sales-close-subject').textContent=p.subject;$('#sales-close-body').textContent=p.body;$('#sales-close-attachments').textContent=p.attachments.map(d=>d.kind+': '+d.filename).join(' · ')||'No attachments';$('#sales-email-retry').checked=false;$('#sales-close-preview').hidden=false;state('Review the email, then click Send.');}
 $('#sales-preview-payment').onclick=()=>action(()=>showPreview('payment'));
 $('#sales-preview-package').onclick=()=>action(()=>showPreview('package'));
 $('#sales-close-send').onclick=()=>action(async()=>{
  if(!preview)throw Error('Preview the email first.');
  const p=preview,id=record.lead_id,kind=previewKind;
  if(await window.BMTSalesCall?.saveMeeting?.(id)===false)throw Error('Save the meeting before sending this email.');
  requireRealMeeting();
  if(!record||record.lead_id!==id||selected!==String(id))throw Error('The selected prospect changed. Preview the email again before sending.');
  const data=await api('/api/leads/'+id+'/sales-close/email/'+kind,{method:'POST',body:JSON.stringify({digest:p.digest,reviewed_sent_mail:$('#sales-email-retry').checked})});apply(data);preview=null;$('#sales-close-preview').hidden=true;state('Email sent to '+p.to+'.');
 });
 $('#sales-confirm-payment').onclick=()=>action(async()=>{
  if(!$('#sales-payment-checked').checked)throw Error('Check Stripe and tick the payment confirmation first.');
  await saveDetails();requireRealMeeting();apply(await api('/api/leads/'+record.lead_id+'/sales-close/payment',{method:'POST',body:JSON.stringify({revision:record.revision,payment_received:true})}));
  await choose(selected);state('Payment confirmed. Your BMT receipt is attached automatically. This company is now in Customers. '+contractState());
 });
 $('#sales-book-onboarding').onclick=()=>action(async()=>{await saveDetails();requireRealMeeting();const data=await api('/api/leads/'+record.lead_id+'/sales-close/book',{method:'POST',body:JSON.stringify({revision:record.revision})});apply(data);if(data.meeting?.state!=='complete')throw Error(data.meeting?.error||'Booking is incomplete. Check the meeting status.');await choose(selected);state('20-minute onboarding meeting created. Your receipt and contract are included. Preview the package email, then send it when ready.');});
 abandon.onclick=()=>action(async()=>{const pending=values();const result=await api('/api/leads/'+record.lead_id+'/sales-close/abandon-booking',{method:'POST',body:JSON.stringify({revision:record.revision,job_id:record.meeting?.id})});apply(result);for(const k of fields)input(k).value=pending[k];initializeTime();draft();state('Unused booking draft released. Choose and save another time.');});
 for(const [id,kind] of [['sales-receipt-upload','Receipt']]){
  const form=$('#'+id);form.onsubmit=e=>{e.preventDefault();if(!form.reportValidity())return;action(async()=>{const response=await fetch('/api/leads/'+record.lead_id+'/sales-close/document/'+kind,{method:'POST',headers:{'X-CSRF-Token':$('meta[name="csrf"]').content},body:new FormData(form)});const data=await response.json();if(!response.ok)throw Error(data.error||'Upload failed.');apply(data);invalidate();form.reset();state(kind+' attached.');});};
 }
 document.addEventListener('crm-sales-run-mode-changed',()=>{modeControls();if(!isTestRun()){error('');state(record?'Real meeting. Review the details before saving or sending.':'Choose a prospect to load the close.');}});
 document.addEventListener('crm-sales-prospect-selected',e=>choose(e.detail?.id||$('#sales-prospect').value));
 window.addEventListener('beforeunload',draft);
 if($('#sales-prospect').value)choose($('#sales-prospect').value);
})();
