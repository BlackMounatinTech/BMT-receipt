(() => {
 const $=s=>document.querySelector(s),picker=$('#sales-prospect'),form=$('#sales-facts-form'),opening=$('#sales-opening'),questions=$('#sales-questions-form');
 const keys=['services','service_areas','google_reviews','project_photos','sources'];
 let record=null,run=null,ticket=0,choiceTicket=0,refreshTicket=0,definition=null,answerData={},coachData={},skipOpenRefresh=false;
 let presentationWindow=null,presentationContext=null;
 let runMode='test';
 try{if(sessionStorage.getItem('bmt-sales-run-mode')==='real')runMode='real';}catch(_){}
 try{const requested=new URLSearchParams(location.search||'').get('run_mode');if(['test','real'].includes(requested))runMode=requested;}catch(_){}
 try{sessionStorage.setItem('bmt-sales-run-mode',runMode);}catch(_){}
 const isTestRun=()=>runMode==='test';
 const testState='Test run. Answers stay on this page; nothing is saved or sent.';
 function requireRealMeeting(){if(!isTestRun())return true;error('This is a test run. Choose Real meeting before saving anything to the CRM.');state(testState);return false;}
 function modeUI(){
  $('#sales-run-mode').value=runMode;
  $('#sales-run-notice').textContent=isTestRun()?'Test run · saving, emails, payment confirmation and booking are disabled. Your answers stay on this page.':'Real meeting · Save real meeting records these answers under the selected company. Emails send only when you click Send email.';
  for(const id of ['sales-meeting-save','sales-meeting-save-inline']){$('#'+id).disabled=isTestRun()||!record;$('#'+id).textContent=isTestRun()?'Test run — saving disabled':'Save real meeting';}
  $('#sales-facts-save').disabled=isTestRun()||!record;$('#sales-load-test-answers').hidden=!isTestRun();$('#sales-load-test-answers').disabled=!record;
  meetingRefreshUI();
 }
 const runs=new Map(),clone=value=>JSON.parse(JSON.stringify(value));
 const meetingId=()=>globalThis.crypto?.randomUUID?.()||'meeting-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
 const coachUI=window.BMTSalesCoachUI?.create({
  read:()=>record?{leadId:record.lead_id,company:record.practice_company||record.company,answers:collect(),coaching:coachData,discoveryInWorksheet:true}:null,
  onChange:next=>{coachData=next;changed();},
  onAnswer:(key,value)=>{
   if(!definition)return false;
   const allowed=new Set(['budget',...definition.common.map(r=>r[0]),...Object.values(definition.specific).flat().map(r=>r[0]),...definition.follow_up.map(r=>r[0])]);
   if(!allowed.has(key))return false;
   answerData[key]=value;for(const input of document.querySelectorAll('[data-sales-answer]'))if(input.dataset.salesAnswer===key)input.value=value;
   return true;
  }
 });
 const error=message=>{const e=$('#sales-prospect-error');e.textContent=message||'';e.hidden=!message;};
 const state=t=>{for(const id of ['sales-facts-state','sales-answer-state','sales-meeting-state'])$('#'+id).textContent=t;};
 const newState='New meeting. Answers and check-ins stay here until you save. Reloading starts blank.';
 const savePresentation=()=>isTestRun()?Promise.resolve(true):window.BMTPresentation.save();
 function runState(){if(isTestRun())return testState;return run?.stale?'This saved call changed elsewhere. Your entries are still here. Open saved answers to review it.':run?.meeting&&!run?.dirty?'Meeting '+run.meeting.number+' saved.':run?.dirty?'Meeting in progress. Save the meeting when you finish.':newState;}
 const values=()=>Object.fromEntries(keys.map(k=>[k,form.elements.namedItem(k).value.trim()]));
 function collect(){for(const input of document.querySelectorAll('[data-sales-answer]'))answerData[input.dataset.salesAnswer]=input.value;answerData.trade=$('#sales-trade').value;return {...answerData};}
 function paragraph(text){const p=document.createElement('p');p.textContent=text;opening.append(p);}
 function draw(){
  opening.replaceChildren();if(!record){paragraph('Choose a booked prospect above to load their opening.');return;}
  const name=(record.contact||'').trim().split(/\s+/)[0]||'there';
  paragraph(`“Hey ${name}, how’s it going?`);
  paragraph('Good. Let’s just jump right into this.');
  paragraph('I’m going to ask you a bunch of questions to see if your company is a good fit for us to work with, and to see if we could even help you.');
  paragraph('Then I’ll give you a brief introduction to myself and my company and our success with advertising. Then I’ll ask you a couple more questions. We’ll go through a slideshow. I’ll show you what our advertising looks like and what your advertising would look like, and we’ll go over the details at the end, including the management fee.');
  paragraph('How does that sound? Do you have any questions?');
  const d=values();
  paragraph(`I’ve already done some research on your company, ${record.practice_company||record.company}. I know that you’re located in ${record.location||'[location — confirm]'}. Your services include ${d.services||'[services — confirm]'}. Here are probably a few of your service areas: ${d.service_areas||'[service areas — confirm]'}.`);
  paragraph(record.company_research?.google.status==='unverified'?'[Google rating and review count — unverified in the latest research check.]':d.google_reviews?`I see that you have ${d.google_reviews} on Google.`:'[Google rating and review count — confirm before mentioning.]');
  if((!record.company_research||[record.company_research.facebook].some(p=>p.status==='verified'&&p.before_after==='yes'))&&d.project_photos==='Before-and-after photos verified')paragraph('I see that you definitely have some before-and-after photos.');
  else if((!record.company_research||[record.company_research.facebook].some(p=>p.status==='verified'&&p.usable_photos_seen>0))&&d.project_photos==='Completed-project photos verified')paragraph('I see that you have photos of your completed projects.');
  else if(!d.project_photos)paragraph('[Project photos — not checked yet. Confirm before mentioning.]');
  if(record.practice_scenario)paragraph('I see that you have 20+ completed-project photos on Facebook and are currently running Meta ads.');
  const research=record.company_research;
  if(research){for(const [name,p] of [['Facebook',research.facebook]]){if(p.status==='verified'&&p.usable_photos_seen)paragraph(`I counted at least ${p.usable_photos_seen} usable project photos on your ${name}.`);}
   if(research.ads.status==='running')paragraph('I can see that you’re currently running Meta ads.');
  }
  paragraph('Correct me if I got any of that wrong.');
  paragraph('But I do need to ask you more questions about your company, your goals, where you’re headed, and the types of jobs you actually want more of. That’ll give me a better understanding of your business so I can see what actually helps.');
  paragraph('Because when I give you our guarantee, I don’t want to be blowing smoke up your ass. I want you to understand your situation and be confident that we can deliver. Does that sound fair?”');
 }
 function remember(){if(!record||!run)return;run.data=values();run.answers=collect();run.coaching=clone(coachData);}
 function changed(){if(!run)return;remember();run.dirty=true;draw();coachUI?.markChanged();state(runState());meetingRefreshUI();}
 function preparedCurrent(){return !!run?.presentationPrepared&&run.presentationPrepared.source===JSON.stringify(displayContext());}
 function meetingRefreshUI(){
  const button=$('#sales-meeting-refresh'),notice=$('#sales-meeting-refresh-state');
  if(button)button.disabled=!record;
  if(!notice)return;
  notice.textContent=!record?'Choose a prospect before preparing the meeting.':preparedCurrent()?'Meeting refreshed from their answers and warmth ratings. The presentation and later guidance are ready.':run?.presentationPrepared?'Campaign answers changed. Refresh meeting to update the campaign before screen sharing.':'After the questions and check-ins, refresh the meeting here before screen sharing.';
 }
 function displayContext(){
  const answers=collect(),facts=values(),display=(key,limit,fallback='')=>String(answers[key]||fallback||'').trim().slice(0,limit);
  return {type:'bmt-presentation-context',leadId:record.lead_id,company:String(record.practice_company||record.company||'').slice(0,180),trade:display('trade',80),service:display('ideal_jobs',500,facts.services),area:display('service_area',250,facts.service_areas||record.location),job_value:display('project_value',160),capacity:display('capacity',160),inquiry:display('lead_quality',500)};
 }
 function refreshMeeting(){
  if(!record||!run){error('Choose a prospect before refreshing the meeting.');meetingRefreshUI();return false;}
  remember();
  if(coachUI?.refreshAll)coachUI.refreshAll();else coachUI?.refreshFrom?.('opening');
  const context=displayContext();run.presentationPrepared={source:JSON.stringify(context),context:clone(context)};
  opportunityRecap();
  // Only refresh the presentation belonging to this prospect. A company
  // switch must never send another company's details into the old window.
  if(presentationWindow&&!presentationWindow.closed&&String(presentationContext?.leadId)===String(record.lead_id)){
   presentationContext=clone(context);presentationWindow.postMessage(clone(context),location.origin);
  }
  error('');meetingRefreshUI();return true;
 }
 function renderRows(root,items){
  root.replaceChildren();for(const [key,prompt] of items){
   const row=document.createElement('div');row.className='onboarding-row';const label=document.createElement('label');label.textContent=prompt;label.htmlFor='sales-answer-'+key;
   const input=document.createElement('textarea');input.id=label.htmlFor;input.rows=2;input.maxLength=5000;input.dataset.salesAnswer=key;input.value=answerData[key]||'';input.oninput=changed;row.append(label,input);root.append(row);
  }
 }
 function opportunityRecap(example=window.BMTPresentation?.example?.()){
  const target=$('#sales-opportunity-recap'),settings=example?.settings;
  target.textContent='“For illustration, if you closed two of six qualified leads, that would be two additional jobs. We would use the project values you described to work through what that could mean for your business.”';
  if(!record)return;
  const plan=window.BMTCampaign?.prepare?.(run?.presentationPrepared?.context||displayContext());
  if(!plan?.hasJobValue&&(String(example?.id)!==String(record.lead_id)||!settings))return;
  const low=plan?.hasJobValue?plan.jobLow:Number(settings.job_low),high=plan?.hasJobValue?plan.jobHigh:Number(settings.job_high);
  if(!Number.isFinite(low)||!Number.isFinite(high)||low<=0||high<low)return;
  const money=n=>new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:0}).format(n);
  const basis=plan?.hasJobValue?'the project values you described':settings.basis==='confirmed'?'the job values you confirmed':'the illustrative job values';
  const value=low===high?money(low):`${money(low)} to ${money(high)}`;
  const revenue=low===high?money(2*low):`${money(2*low)} to ${money(2*high)}`;
  target.textContent=`“If you closed two of those six qualified leads, at ${basis} of ${value} USD per job, that would be ${revenue} USD in potential additional gross revenue for a month, before your costs. Your team quotes and closes the work.”`;
 }
 function buildQuestions(){
  const trade=$('#sales-trade');trade.replaceChildren(new Option('Choose contractor type',''));
  for(const t of definition.trades)trade.add(new Option(t,t));trade.value=answerData.trade||'';
  renderRows($('#sales-common-questions'),definition.common);renderRows($('#sales-trade-questions'),definition.specific[trade.value]||[]);renderRows($('#sales-followup-questions'),definition.follow_up);
 }
 function bookedDetails(data){
  const l=data.lead||{},root=$('#sales-booked-details');root.replaceChildren();
  const p=document.createElement('p');p.textContent=[data.contact,data.phone,data.email,data.location].filter(Boolean).join(' · ');root.append(p);
  if(data.call_start_utc){const p=document.createElement('p');p.textContent='Sales call: '+new Intl.DateTimeFormat('en-US',{timeZone:'Etc/GMT+7',dateStyle:'full',timeStyle:'short'}).format(new Date(data.call_start_utc))+' · your time';root.append(p);}
  if(data.website){const a=document.createElement('a');a.href=data.website;a.textContent='Company website ↗';a.target='_blank';a.rel='noopener';root.append(a);}
  const history=(data.history||[]).map(n=>n.text).join('\n\n');$('#sales-saved-research').textContent=[data.research,data.call_notes,history].filter(Boolean).join('\n\n');
 }
 const snapshot=entry=>JSON.stringify([entry.data,entry.answers,entry.coaching]);
 async function persist(entry,leadId){
  if(!requireRealMeeting())return false;
  if(entry.saving){if(!await entry.saving)return false;return persist(entry,leadId);}
  if(entry.stale){if(run===entry){error('This call changed elsewhere. Your entries are kept on this page. Open saved answers to review the latest record.');state(runState());}return false;}
  if(entry.savedSnapshot===snapshot(entry))return true;
  const payload={meeting_id:entry.id,revision:entry.revision,data:clone(entry.data),answers:clone(entry.answers),coaching:clone(entry.coaching)},sent=snapshot(entry);
  entry.saving=(async()=>{try{
   const result=await api('/api/leads/'+leadId+'/sales-call/meetings',{method:'POST',body:JSON.stringify(payload)});
   entry.revision=result.revision;entry.meeting=result.meeting;entry.savedSnapshot=sent;entry.dirty=snapshot(entry)!==sent;
   if(run===entry){record=result;error('');state(runState());}return true;
  }catch(e){if(e.status===409)entry.stale=true;if(run===entry){error(e.message);state('Meeting not saved. Your entries are still on this page.');}return false;}finally{entry.saving=null;}})();
  const ok=await entry.saving;if(ok&&snapshot(entry)!==entry.savedSnapshot)return persist(entry,leadId);return ok;
 }
 async function saveMeeting(expectedLeadId){
  if(!requireRealMeeting())return false;
  if(!record||!run){error('Choose a prospect before saving the meeting.');return false;}
  const id=String(record.lead_id);if(expectedLeadId!==undefined&&String(expectedLeadId)!==id){error('The selected meeting changed. Choose the intended prospect before continuing.');return false;}
  remember();const entry=run;state('Saving meeting…');const ok=await persist(entry,id);
  if(ok&&run===entry)state(runState());return ok&&run===entry&&String(record?.lead_id)===id;
 }
 async function saveFacts(){
  if(!requireRealMeeting())return false;
  if(!record||!run)return false;remember();const entry=run,id=record.lead_id;
  if(entry.saving&&!await entry.saving)return false;
  if(entry.stale){error('Open saved answers to review the latest record before saving.');return false;}
  if(!requireRealMeeting())return false;
  try{const result=await api('/api/leads/'+id+'/sales-call',{method:'POST',body:JSON.stringify({revision:entry.revision,data:clone(entry.data)})});entry.revision=result.revision;if(run===entry){record=result;error('');state('Company facts saved. Meeting answers stay on this page until you save the meeting.');}return true;}
  catch(e){if(e.status===409)entry.stale=true;if(run===entry){error(e.message);state('Company facts not saved. Your entries are still on this page.');}return false;}
 }
 async function choose(id,{fresh=false,loadSaved=false}={}){
  const intent=++choiceTicket;remember();
  if((fresh||loadSaved)&&run?.saving)await run.saving;
  if(intent!==choiceTicket)return false;
  const current=++ticket;record=null;run=null;answerData={};coachData={};coachUI?.load();form.reset();$('#sales-prospect-context').hidden=true;questions.hidden=true;$('#sales-questions-empty').hidden=false;$('#sales-followup-questions').replaceChildren();$('#sales-booked-details').replaceChildren();$('#sales-prospect-summary').textContent='';error('');draw();opportunityRecap();
  $('#sales-ryan-launch').hidden=true;$('#sales-presentation-open').href='/sales-presentation';$('#sales-presentation-download').href='/api/sales-presentation?download=1';modeUI();
  if(!id){localStorage.removeItem('bmt-sales-prospect');document.dispatchEvent(new CustomEvent('crm-sales-prospect-selected',{detail:{id:''}}));return true;}
  try{
   const [data,defs]=await Promise.all([api('/api/leads/'+id+'/sales-call'),definition||api('/api/sales-call/questions')]);if(current!==ticket)return false;
   definition=defs;record=data;const key=String(id);run=!fresh&&!loadSaved?runs.get(key):null;
   if(!run){run={id:meetingId(),revision:data.revision,data:clone(data.data),answers:loadSaved?clone(data.answers||{}):{},coaching:loadSaved?clone(data.coaching||{}):{},dirty:false,stale:false,saving:null,meeting:null,savedSnapshot:null};runs.set(key,run);}
   answerData=clone(run.answers);coachData=clone(run.coaching);const d=run.data;
   $('#sales-presentation-open').href='/sales-presentation/'+id;$('#sales-presentation-download').href='/api/leads/'+id+'/sales-presentation?download=1';
   for(const k of keys)form.elements.namedItem(k).value=d[k]||'';
   if(!answerData.trade){const text=[data.company,d.services,data.research].join(' ');answerData.trade=/excavat|grading/i.test(text)?'Excavation':/concrete/i.test(text)?'Concrete':/deck|fenc|gazebo|pergola|carpentry/i.test(text)?'Carpentry':/landscap|hardscap|paver/i.test(text)?'Landscaping':'';}
   $('#sales-prospect-context').hidden=false;questions.hidden=false;$('#sales-questions-empty').hidden=true;$('#sales-prospect-summary').textContent=[data.company,data.contact,data.location].filter(Boolean).join(' · ');
   const launch=$('#sales-ryan-launch'),practiceLink=$('#sales-ryan-launch a'),practiceName=[data.contact,data.practice_company||data.company].filter(Boolean).join(' · ');
   launch.hidden=false;practiceLink.href='http://127.0.0.1:4318/?call=1&'+(data.practice_scenario?'scenario='+encodeURIComponent(data.practice_scenario):'lead_id='+encodeURIComponent(data.lead_id))+'&fresh=1';practiceLink.textContent='Practice with '+practiceName;
   $('#sales-ryan-launch small').textContent=data.practice_scenario?'Fictional practice buyer. Keep this worksheet alongside the practice window. Test mode does not create real payments, customers, or meetings.':'Rehearse this prospect using saved company research. This is a simulated conversation; previous meeting answers are excluded.';
   bookedDetails(data);window.BMTBookedResearch?.brief($('#sales-research-brief'),data.company_research,data.research_checked_at);buildQuestions();modeUI();coachUI?.load();state(loadSaved&&!isTestRun()?'Saved answers opened. Reloading the page starts a new blank meeting.':runState());
   localStorage.setItem('bmt-sales-prospect',id);document.dispatchEvent(new CustomEvent('crm-sales-prospect-selected',{detail:{id}}));draw();return true;
  }catch(e){if(current===ticket)error(e.message);return false;}
 }
 async function refresh({selectedId=''}={}){
  const current=++refreshTicket;$('#sales-prospects-refresh').disabled=true;error('');
  try{
   const [data,test,ryan]=await Promise.all([api('/api/leads'),api('/api/sales-call/test',{method:'POST',body:'{}'}),api('/api/sales-call/ryan-test',{method:'POST',body:'{}'})]);if(current!==refreshTicket)return false;
   const selected=String(selectedId||picker.value||localStorage.getItem('bmt-sales-prospect')||'');
   const rows=data.leads.filter(l=>!l.is_test&&(l.status==='Won'||(l.status==='Call booked'&&l.call_start_utc))).sort((a,b)=>(a.call_start_utc||'9999').localeCompare(b.call_start_utc||'9999')||a.company.localeCompare(b.company));
   rows.unshift(ryan.lead,test.lead);
   if(selectedId&&!rows.some(r=>String(r.id)===selected))throw Error('This company is no longer available in Sales Call. Refresh its customer profile.');
   picker.replaceChildren(new Option(rows.length?'Choose a booked prospect or customer':'No booked prospects or customers yet',''));
   for(const r of rows)picker.add(new Option(r.is_test?(r.id===ryan.lead.id?'Test — Ryan AI · Cedar Ridge Concrete':'Test — Michael · michael@blackmountaintechnologies.ca'):r.company+(r.contact?' · '+r.contact:'')+(r.status==='Won'?' · Customer':''),r.id));
   const id=rows.some(r=>String(r.id)===selected)?selected:'';picker.value=id;return await choose(id);
  }catch(e){error(e.message);return false;}finally{if(current===refreshTicket)$('#sales-prospects-refresh').disabled=false;}
 }
 async function loadLastTestAnswers(){
  if(!isTestRun()){error('Choose Test run to load discarded practice answers.');return false;}
  if(!record||!run){error('Choose a prospect first.');return false;}
  remember();const id=String(record.lead_id),selectedTicket=ticket;$('#sales-load-test-answers').disabled=true;error('');
  const current=()=>isTestRun()&&String(record?.lead_id)===id&&ticket===selectedTicket;
  try{
   const discarded=await api('/api/leads/'+id+'/sales-call/meetings/discarded');if(!current())return false;
   const entries=Array.isArray(discarded.discarded_meetings)?discarded.discarded_meetings:[];
   const latest=[...entries].sort((a,b)=>String(b.discarded_at||b.saved_at||'').localeCompare(String(a.discarded_at||a.saved_at||'')))[0];
   if(!latest){state('No discarded test answers are available for this company.');return false;}
   const saved=await api('/api/leads/'+id+'/sales-call/meetings/discarded/'+encodeURIComponent(latest.id));if(!current())return false;
   if(!saved.answers||typeof saved.answers!=='object'||Array.isArray(saved.answers))throw Error('Those test answers could not be loaded.');
   run={id:meetingId(),revision:record.revision,data:clone(run.data),answers:clone(saved.answers),coaching:clone(saved.coaching||{}),dirty:true,stale:false,saving:null,meeting:null,savedSnapshot:null};runs.set(id,run);
   answerData=clone(run.answers);coachData=clone(run.coaching);buildQuestions();coachUI?.load();draw();modeUI();
   state('Last test answers loaded for practice only. Nothing has been saved or restored to real meeting history.');return true;
  }catch(e){if(current())error(e.message);return false;}finally{modeUI();}
 }
 $('#sales-load-test-answers').onclick=loadLastTestAnswers;
 $('#sales-run-mode').onchange=()=>{
  remember();runMode=$('#sales-run-mode').value==='real'?'real':'test';
  try{sessionStorage.setItem('bmt-sales-run-mode',runMode);}catch(_){}
  try{const url=new URL(location.href);url.searchParams.set('run_mode',runMode);history.replaceState(null,'',url);}catch(_){}
  error('');modeUI();state(runState());document.dispatchEvent(new CustomEvent('crm-sales-run-mode-changed',{detail:{mode:runMode}}));
 };
 $('#sales-new-meeting').onclick=()=>record?choose(String(record.lead_id),{fresh:true}):Promise.resolve(false);
 $('#sales-meeting-save').onclick=()=>saveMeeting();
 $('#sales-meeting-refresh').onclick=()=>refreshMeeting();
 $('#sales-presentation-open').onclick=e=>{
  if(!record)return;e.preventDefault();remember();const id=record.lead_id;
  // Opening remains read-only even when the operator skipped the preparation
  // button or changed an answer after using it. Never share a stale campaign.
  if(!preparedCurrent()&&!refreshMeeting())return;
  const context=clone(run.presentationPrepared.context);
  const popup=window.open('about:blank','bmt-sales-presentation');
  if(!popup){error('Allow pop-ups for the CRM, then open the presentation again.');return;}
  presentationWindow=popup;presentationContext=context;popup.location.href='/sales-presentation/'+id;
 };
 window.addEventListener('message',e=>{
  if(e.origin!==location.origin||!presentationWindow||e.source!==presentationWindow||e.data?.type!=='bmt-presentation-ready'||!presentationContext)return;
  // Discovery stays in this page until an explicit meeting save. Only the few
  // prospect-facing display fields pass to its presentation window.
  presentationWindow.postMessage({...presentationContext},location.origin);
 });
 $('#sales-presentation-download').onclick=async e=>{if(!record)return;e.preventDefault();remember();const id=record.lead_id;if(await savePresentation())window.location.href='/api/leads/'+id+'/sales-presentation?download=1';};
 $('#sales-ryan-launch a').onclick=e=>{e.preventDefault();if(!record)return;remember();const popup=window.open(e.currentTarget.href,'_blank','popup,width=800,height=900');if(!popup){error('Allow pop-ups for the CRM, then open practice again.');return;}popup.opener=null;};
 picker.onchange=()=>choose(picker.value);form.oninput=changed;form.onsubmit=e=>{e.preventDefault();return saveFacts();};questions.onsubmit=e=>{e.preventDefault();return saveMeeting();};
 $('#sales-trade').onchange=()=>{collect();renderRows($('#sales-trade-questions'),definition.specific[$('#sales-trade').value]||[]);changed();};
 document.addEventListener('crm-presentation-example-changed',e=>{if(record&&String(e.detail?.id)===String(record.lead_id))opportunityRecap(e.detail);});
 $('#sales-answers-reload').onclick=()=>record?choose(String(record.lead_id),{loadSaved:true}):Promise.resolve(false);
 $('#sales-prospects-refresh').onclick=refresh;
 window.BMTSalesCall={isTestRun,saveMeeting,refreshMeeting,presentationContext:()=>run?.presentationPrepared?clone(run.presentationPrepared.context):null,hasUnsaved:()=>{remember();return !!run&&run.savedSnapshot!==snapshot(run);},open:async id=>{const opened=await refresh({selectedId:String(id)});if(!opened)return false;if(location.hash!=='#sales-call'){skipOpenRefresh=true;location.hash='#sales-call';}return true;}};
 window.addEventListener('hashchange',()=>{if(location.hash==='#sales-call'){if(skipOpenRefresh){skipOpenRefresh=false;return;}refresh();}else{skipOpenRefresh=false;remember();}});
 // A full reload intentionally starts a new blank meeting. Only the selected
 // company persists; answers and check-ins live in this page until explicit save.
 modeUI();document.dispatchEvent(new CustomEvent('crm-sales-run-mode-changed',{detail:{mode:runMode}}));
 if(location.hash==='#sales-call')refresh();
})();
