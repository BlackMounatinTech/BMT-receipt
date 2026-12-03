(() => {
 const $=s=>document.querySelector(s),picker=$('#sales-prospect'),form=$('#sales-facts-form'),opening=$('#sales-opening'),questions=$('#sales-questions-form');
 const keys=['services','service_areas','google_reviews','project_photos','sources'];
 let record=null,run=null,ticket=0,choiceTicket=0,refreshTicket=0,definition=null,answerData={},coachData={},skipOpenRefresh=false;
 const runs=new Map(),clone=value=>JSON.parse(JSON.stringify(value));
 const meetingId=()=>globalThis.crypto?.randomUUID?.()||'meeting-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
 const coachUI=window.BMTSalesCoachUI?.create({
  read:()=>record?{leadId:record.lead_id,company:record.practice_company||record.company,answers:collect(),coaching:coachData}:null,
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
 const savePresentation=()=>window.BMTPresentation.save();
 function runState(){return run?.stale?'This saved call changed elsewhere. Your entries are still here. Open saved answers to review it.':run?.meeting&&!run?.dirty?'Meeting '+run.meeting.number+' saved.':run?.dirty?'Meeting in progress. Save the meeting when you finish.':newState;}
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
 function changed(){if(!run)return;remember();run.dirty=true;draw();coachUI?.markChanged();state(runState());}
 function renderRows(root,items){
  root.replaceChildren();for(const [key,prompt] of items){
   const row=document.createElement('div');row.className='onboarding-row';const label=document.createElement('label');label.textContent=prompt;label.htmlFor='sales-answer-'+key;
   const input=document.createElement('textarea');input.id=label.htmlFor;input.rows=2;input.maxLength=5000;input.dataset.salesAnswer=key;input.value=answerData[key]||'';input.oninput=changed;row.append(label,input);root.append(row);
  }
 }
 function tradeHeading(){
  const trade=$('#sales-trade').value;
  $('#sales-trade-heading').textContent=trade?`Details about their ${trade==='Carpentry'?'decks, fences and outdoor builds':trade.toLowerCase()+' jobs'}`:'Details about the jobs you want';
 }
 function opportunityRecap(example=window.BMTPresentation?.example?.()){
  const target=$('#sales-opportunity-recap'),settings=example?.settings;
  target.textContent='“Let’s put some numbers against the jobs you described. Six qualified opportunities at a 50% close rate would be three extra jobs. At the job values we discussed, what would that extra work mean for your business and your crew?”';
  if(!record||String(example?.id)!==String(record.lead_id)||!settings)return;
  const low=Number(settings.job_low),high=Number(settings.job_high);
  if(!Number.isFinite(low)||!Number.isFinite(high)||low<=0||high<low)return;
  const money=n=>new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:0}).format(n);
  const basis=settings.basis==='confirmed'?'the job values you confirmed':'the illustrative job values';
  target.textContent=`“Let’s put some numbers against the jobs you described. Six qualified opportunities at an assumed 50% close rate would be three jobs. At ${basis} of ${money(low)} to ${money(high)} USD per job, that would be ${money(3*low)} to ${money(3*high)} USD in potential additional gross revenue for a month, before your costs. If your crew can take on those jobs, what would that change for your company?”`;
 }
 function buildQuestions(){
  const trade=$('#sales-trade');trade.replaceChildren(new Option('Choose contractor type',''));
  for(const t of definition.trades)trade.add(new Option(t,t));trade.value=answerData.trade||'';
  renderRows($('#sales-common-questions'),definition.common);renderRows($('#sales-trade-questions'),definition.specific[trade.value]||[]);renderRows($('#sales-followup-questions'),definition.follow_up);tradeHeading();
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
  if(!record||!run){error('Choose a prospect before saving the meeting.');return false;}
  const id=String(record.lead_id);if(expectedLeadId!==undefined&&String(expectedLeadId)!==id){error('The selected meeting changed. Choose the intended prospect before continuing.');return false;}
  remember();const entry=run;state('Saving meeting…');const ok=await persist(entry,id);
  if(ok&&run===entry)state(runState());return ok&&run===entry&&String(record?.lead_id)===id;
 }
 async function saveFacts(){
  if(!record||!run)return false;remember();const entry=run,id=record.lead_id;
  if(entry.saving&&!await entry.saving)return false;
  if(entry.stale){error('Open saved answers to review the latest record before saving.');return false;}
  try{const result=await api('/api/leads/'+id+'/sales-call',{method:'POST',body:JSON.stringify({revision:entry.revision,data:clone(entry.data)})});entry.revision=result.revision;if(run===entry){record=result;error('');state('Company facts saved. Meeting answers stay on this page until you save the meeting.');}return true;}
  catch(e){if(e.status===409)entry.stale=true;if(run===entry){error(e.message);state('Company facts not saved. Your entries are still on this page.');}return false;}
 }
 async function choose(id,{fresh=false,loadSaved=false}={}){
  const intent=++choiceTicket;remember();
  if((fresh||loadSaved)&&run?.saving)await run.saving;
  if(intent!==choiceTicket)return false;
  const current=++ticket;record=null;run=null;answerData={};coachData={};coachUI?.load();form.reset();$('#sales-prospect-context').hidden=true;questions.hidden=true;$('#sales-questions-empty').hidden=false;$('#sales-followup-questions').replaceChildren();$('#sales-booked-details').replaceChildren();$('#sales-prospect-summary').textContent='';error('');draw();opportunityRecap();
  $('#sales-ryan-launch').hidden=true;$('#sales-presentation-open').href='/api/sales-presentation';$('#sales-presentation-download').href='/api/sales-presentation?download=1';$('#sales-meeting-save').disabled=!id;
  if(!id){localStorage.removeItem('bmt-sales-prospect');document.dispatchEvent(new CustomEvent('crm-sales-prospect-selected',{detail:{id:''}}));return true;}
  try{
   const [data,defs]=await Promise.all([api('/api/leads/'+id+'/sales-call'),definition||api('/api/sales-call/questions')]);if(current!==ticket)return false;
   definition=defs;record=data;const key=String(id);run=!fresh&&!loadSaved?runs.get(key):null;
   if(!run){run={id:meetingId(),revision:data.revision,data:clone(data.data),answers:loadSaved?clone(data.answers||{}):{},coaching:loadSaved?clone(data.coaching||{}):{},dirty:false,stale:false,saving:null,meeting:null,savedSnapshot:null};runs.set(key,run);}
   answerData=clone(run.answers);coachData=clone(run.coaching);const d=run.data;
   $('#sales-presentation-open').href='/api/leads/'+id+'/sales-presentation';$('#sales-presentation-download').href='/api/leads/'+id+'/sales-presentation?download=1';
   for(const k of keys)form.elements.namedItem(k).value=d[k]||'';
   if(!answerData.trade){const text=[data.company,d.services,data.research].join(' ');answerData.trade=/excavat|grading/i.test(text)?'Excavation':/concrete/i.test(text)?'Concrete':/deck|fenc|gazebo|pergola|carpentry/i.test(text)?'Carpentry':/landscap|hardscap|paver/i.test(text)?'Landscaping':'';}
   $('#sales-prospect-context').hidden=false;questions.hidden=false;$('#sales-questions-empty').hidden=true;$('#sales-prospect-summary').textContent=[data.company,data.contact,data.location].filter(Boolean).join(' · ');
   const launch=$('#sales-ryan-launch'),practiceLink=$('#sales-ryan-launch a'),practiceName=[data.contact,data.practice_company||data.company].filter(Boolean).join(' · ');
   launch.hidden=false;practiceLink.href='http://127.0.0.1:4318/?call=1&'+(data.practice_scenario?'scenario='+encodeURIComponent(data.practice_scenario):'lead_id='+encodeURIComponent(data.lead_id))+'&fresh=1';practiceLink.textContent='Practice with '+practiceName;
   $('#sales-ryan-launch small').textContent=data.practice_scenario?'Fictional practice buyer. Keep this worksheet alongside the practice window. Test mode does not create real payments, customers, or meetings.':'Rehearse this prospect using saved company research. This is a simulated conversation; previous meeting answers are excluded.';
   bookedDetails(data);window.BMTBookedResearch?.brief($('#sales-research-brief'),data.company_research,data.research_checked_at);buildQuestions();coachUI?.load();state(loadSaved?'Saved answers opened. Reloading the page starts a new blank meeting.':runState());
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
 $('#sales-new-meeting').onclick=()=>record?choose(String(record.lead_id),{fresh:true}):Promise.resolve(false);
 $('#sales-meeting-save').onclick=()=>saveMeeting();
 $('#sales-presentation-open').onclick=async e=>{if(!record)return;e.preventDefault();remember();const id=record.lead_id,popup=window.open('about:blank','bmt-sales-presentation');if(!await savePresentation()){popup?.close();return;}const url='/api/leads/'+id+'/sales-presentation';if(popup)popup.location.href=url;else error('Allow pop-ups for the CRM, then open the presentation again.');};
 $('#sales-presentation-download').onclick=async e=>{if(!record)return;e.preventDefault();remember();const id=record.lead_id;if(await savePresentation())window.location.href='/api/leads/'+id+'/sales-presentation?download=1';};
 $('#sales-ryan-launch a').onclick=e=>{e.preventDefault();if(!record)return;remember();const popup=window.open(e.currentTarget.href,'_blank','popup,width=800,height=900');if(!popup){error('Allow pop-ups for the CRM, then open practice again.');return;}popup.opener=null;};
 picker.onchange=()=>choose(picker.value);form.oninput=changed;form.onsubmit=e=>{e.preventDefault();return saveFacts();};questions.onsubmit=e=>{e.preventDefault();return saveMeeting();};
 $('#sales-trade').onchange=()=>{collect();renderRows($('#sales-trade-questions'),definition.specific[$('#sales-trade').value]||[]);tradeHeading();changed();};
 document.addEventListener('crm-presentation-example-changed',e=>{if(record&&String(e.detail?.id)===String(record.lead_id))opportunityRecap(e.detail);});
 $('#sales-answers-reload').onclick=()=>record?choose(String(record.lead_id),{loadSaved:true}):Promise.resolve(false);
 $('#sales-prospects-refresh').onclick=refresh;
 window.BMTSalesCall={saveMeeting,hasUnsaved:()=>{remember();return !!run&&run.savedSnapshot!==snapshot(run);},open:async id=>{const opened=await refresh({selectedId:String(id)});if(!opened)return false;if(location.hash!=='#sales-call'){skipOpenRefresh=true;location.hash='#sales-call';}return true;}};
 window.addEventListener('hashchange',()=>{if(location.hash==='#sales-call'){if(skipOpenRefresh){skipOpenRefresh=false;return;}refresh();}else{skipOpenRefresh=false;remember();}});
 // A full reload intentionally starts a new blank meeting. Only the selected
 // company persists; answers and check-ins live in this page until explicit save.
 if(location.hash==='#sales-call')refresh();
})();
