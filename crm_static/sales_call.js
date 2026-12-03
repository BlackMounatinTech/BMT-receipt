(() => {
 const $=s=>document.querySelector(s),picker=$('#sales-prospect'),form=$('#sales-facts-form'),opening=$('#sales-opening'),questions=$('#sales-questions-form');
 const keys=['services','service_areas','google_reviews','project_photos','sources'];
 let record=null,ticket=0,choiceTicket=0,saving=null,refreshTicket=0,definition=null,answerData={},coachData={},dirty=false,stale=false,timer=null,skipOpenRefresh=false;
 let practiceMode=false;try{practiceMode=sessionStorage.getItem('bmt-sales-practice-mode')==='1';}catch(_){}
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
 const storageKey=id=>'bmt-sales-facts:'+id;
 const error=message=>{const e=$('#sales-prospect-error');e.textContent=message||'';e.hidden=!message;};
 const state=t=>{$('#sales-facts-state').textContent=t;$('#sales-answer-state').textContent=t;};
 const practiceState='Fresh practice run · answers and check-ins stay on this page. Refresh starts blank.';
 const savePresentation=()=>practiceMode?Promise.resolve(true):window.BMTPresentation.save();
 function modeUI(){
  $('#sales-practice-notice').hidden=!practiceMode;$('#sales-return-saved').hidden=!practiceMode;
  $('#sales-fresh-practice').textContent=practiceMode?'Restart fresh practice run':'Fresh practice run';
 }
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
 function draft(){if(!practiceMode&&record&&dirty){try{localStorage.setItem(storageKey(record.lead_id),JSON.stringify({data:values(),answers:collect(),coaching:coachData,revision:record.revision}));}catch(_){}}}
 function changed(){clearTimeout(timer);dirty=!practiceMode;draw();coachUI?.markChanged();if(practiceMode){state(practiceState);return;}draft();state(stale?'Older local draft. Load saved answers before saving.':'Saving answers…');if(!stale)timer=setTimeout(save,900);}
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
 async function save(){
  if(practiceMode){clearTimeout(timer);state(practiceState);return true;}
  clearTimeout(timer);if(saving){const ok=await saving;if(!ok)return false;if(dirty&&!stale)return save();return !stale;}
  if(!record||!dirty)return true;if(stale){error('Your local draft is older than the saved worksheet. Load saved answers to review the current record.');return false;}
  const active=record,activeTicket=ticket,payload={revision:active.revision,data:values(),answers:collect(),coaching:JSON.parse(JSON.stringify(coachData))},snapshot=JSON.stringify([payload.data,payload.answers,payload.coaching]);
  saving=(async()=>{try{
   const result=await api('/api/leads/'+active.lead_id+'/sales-call',{method:'POST',body:JSON.stringify(payload)});
   if(record?.lead_id===active.lead_id&&ticket===activeTicket){record=result;dirty=JSON.stringify([values(),collect(),coachData])!==snapshot;
    if(dirty){draft();}else{coachData=result.coaching||coachData;localStorage.removeItem(storageKey(active.lead_id));state('Saved to '+result.company+'.');error('');}}
   return true;
  }catch(e){if(record?.lead_id===active.lead_id&&ticket===activeTicket){if(e.status===409)stale=true;error(e.message);draft();state('Not saved to the CRM. Draft kept on this device.');}return false;}finally{saving=null;}})();
  const ok=await saving;
  if(ok&&record?.lead_id===active.lead_id&&ticket===activeTicket&&dirty&&!stale)return save();
  return ok;
 }
 async function choose(id,{reload=false}={}){
  const intent=++choiceTicket;
  clearTimeout(timer);
  if(reload&&saving)await saving;
  if(!reload&&record&&(!(await save())||!(await savePresentation()))){if(intent===choiceTicket&&record)picker.value=String(record.lead_id);return false;}
  if(intent!==choiceTicket)return false;
  clearTimeout(timer);
  const current=++ticket;record=null;dirty=false;stale=false;answerData={};coachData={};coachUI?.load();form.reset();$('#sales-prospect-context').hidden=true;questions.hidden=true;$('#sales-questions-empty').hidden=false;$('#sales-followup-questions').replaceChildren();$('#sales-booked-details').replaceChildren();$('#sales-prospect-summary').textContent='';error('');draw();opportunityRecap();
  $('#sales-ryan-launch').hidden=true;$('#sales-presentation-open').href='/api/sales-presentation';$('#sales-presentation-download').href='/api/sales-presentation?download=1';
  if(!id){localStorage.removeItem('bmt-sales-prospect');document.dispatchEvent(new CustomEvent('crm-sales-prospect-selected',{detail:{id:''}}));return true;}
  try{
   const [data,defs]=await Promise.all([api('/api/leads/'+id+'/sales-call'),definition||api('/api/sales-call/questions')]);if(current!==ticket)return false;
   definition=defs;record=data;$('#sales-presentation-open').href='/api/leads/'+id+'/sales-presentation';$('#sales-presentation-download').href='/api/leads/'+id+'/sales-presentation?download=1';let d=data.data;answerData=practiceMode?{}:{...(data.answers||{})};coachData=practiceMode?{}:JSON.parse(JSON.stringify(data.coaching||{}));
   try{const saved=JSON.parse(localStorage.getItem(storageKey(id))||'null');if(!practiceMode&&saved&&!reload){d=saved.data;answerData=saved.answers||answerData;if(saved.coaching&&typeof saved.coaching==='object'&&!Array.isArray(saved.coaching))coachData=saved.coaching;dirty=true;stale=saved.revision!==data.revision;}}catch(_){}
   for(const k of keys)form.elements.namedItem(k).value=d[k]||'';
   if(!answerData.trade){const text=[data.company,d.services,data.research].join(' ');answerData.trade=/excavat|grading/i.test(text)?'Excavation':/concrete/i.test(text)?'Concrete':/deck|fenc|gazebo|pergola|carpentry/i.test(text)?'Carpentry':/landscap|hardscap|paver/i.test(text)?'Landscaping':'';}
   $('#sales-prospect-context').hidden=false;questions.hidden=false;$('#sales-questions-empty').hidden=true;$('#sales-prospect-summary').textContent=[data.company,data.contact,data.location].filter(Boolean).join(' · ');
   const launch=$('#sales-ryan-launch'),practiceLink=$('#sales-ryan-launch a'),practiceName=[data.contact,data.practice_company||data.company].filter(Boolean).join(' · ');
   launch.hidden=false;
   practiceLink.href='http://127.0.0.1:4318/?call=1&'+(data.practice_scenario?'scenario='+encodeURIComponent(data.practice_scenario):'lead_id='+encodeURIComponent(data.lead_id))+(practiceMode?'&fresh=1':'');
   practiceLink.textContent='Practice with '+practiceName;
   $('#sales-ryan-launch small').textContent=data.practice_scenario?'Fictional practice buyer. Keep this worksheet alongside the practice window. Test mode does not create real payments, customers, or meetings.':'Rehearse this prospect using saved company research and answers. This is a simulated conversation; unknown details are not verified facts. Keep this worksheet alongside the practice window.';
   bookedDetails(data);window.BMTBookedResearch?.brief($('#sales-research-brief'),data.company_research,data.research_checked_at);buildQuestions();coachUI?.load();modeUI();state(practiceMode?practiceState:stale?'Older local draft loaded. Load saved answers to review the latest CRM record.':dirty?'Local draft recovered. Save answers to sync.':'Saved company details and answers loaded.');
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
 async function setPracticeMode(next){
  $('#sales-fresh-practice').disabled=true;$('#sales-return-saved').disabled=true;
  try{
   if(next&&!practiceMode&&!await save())return false;
   clearTimeout(timer);practiceMode=next;
   try{if(next)sessionStorage.setItem('bmt-sales-practice-mode','1');else sessionStorage.removeItem('bmt-sales-practice-mode');}catch(_){}
   modeUI();return record?await choose(String(record.lead_id),{reload:true}):true;
  }finally{$('#sales-fresh-practice').disabled=false;$('#sales-return-saved').disabled=false;}
 }
 $('#sales-fresh-practice').onclick=()=>setPracticeMode(true);
 $('#sales-return-saved').onclick=()=>setPracticeMode(false);
 $('#sales-presentation-open').onclick=async e=>{if(!record)return;e.preventDefault();const id=record.lead_id;const popup=window.open('about:blank','bmt-sales-presentation');if(!await save()||!await savePresentation()){popup?.close();return;}const url='/api/leads/'+id+'/sales-presentation';if(popup)popup.location.href=url;else error('Allow pop-ups for the CRM, then open the presentation again.');};
 $('#sales-presentation-download').onclick=async e=>{if(!record)return;e.preventDefault();const id=record.lead_id;if(await save()&&await savePresentation())window.location.href='/api/leads/'+id+'/sales-presentation?download=1';};
 $('#sales-ryan-launch a').onclick=async e=>{
  e.preventDefault();if(!record)return;
  const url=e.currentTarget.href,popup=window.open('about:blank','_blank','popup,width=800,height=900');
  if(!popup){error('Allow pop-ups for the CRM, then open practice again.');return;}
  popup.opener=null;
  if(!await save()){popup.close();return;}
  popup.location.href=url;
 };
 picker.onchange=()=>choose(picker.value);form.oninput=changed;form.onsubmit=questions.onsubmit=e=>{e.preventDefault();save();};
 $('#sales-trade').onchange=()=>{collect();renderRows($('#sales-trade-questions'),definition.specific[$('#sales-trade').value]||[]);tradeHeading();changed();};
 document.addEventListener('crm-presentation-example-changed',e=>{if(record&&String(e.detail?.id)===String(record.lead_id))opportunityRecap(e.detail);});
 $('#sales-answers-reload').onclick=()=>{if(practiceMode){if(record)return choose(String(record.lead_id),{reload:true});return;}if(record&&(!dirty||confirm('Discard the local draft and load the saved answers?'))){localStorage.removeItem(storageKey(record.lead_id));choose(String(record.lead_id),{reload:true});}};
 $('#sales-prospects-refresh').onclick=refresh;
 window.BMTSalesCall={open:async id=>{const opened=await refresh({selectedId:String(id)});if(!opened)return false;if(location.hash!=='#sales-call'){skipOpenRefresh=true;location.hash='#sales-call';}return true;}};
 window.addEventListener('hashchange',()=>{if(location.hash==='#sales-call'){if(skipOpenRefresh){skipOpenRefresh=false;return;}refresh();}else{skipOpenRefresh=false;draft();if(dirty&&!stale)save();}});
 modeUI();window.addEventListener('beforeunload',draft);if(location.hash==='#sales-call')refresh();
})();
