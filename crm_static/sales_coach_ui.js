(function (root, factory) {
 'use strict';
 const ui=factory(root);
 if(typeof module==='object'&&module.exports)module.exports=ui;
 else root.BMTSalesCoachUI=ui;
})(typeof window!=='undefined'?window:globalThis,function(root){
 'use strict';
 function create({read,onChange,onAnswer=()=>false,document:doc=root.document,engine=root.BMTSalesCoach}){
  if(!engine||!doc)return {load(){},markChanged(){},refreshAll(){},refreshFrom(){}};
  const stages=engine.STAGES,labels=engine.STAGE_LABELS,topics=engine.CONCERN_LABELS;
  const checkins=Object.fromEntries(stages.map(s=>[s,doc.querySelector('[data-sales-checkin="'+s+'"]')]));
  const guides=Object.fromEntries(stages.map(s=>[s,doc.querySelector('[data-sales-guidance="'+s+'"]')]));
  const queue=doc.querySelector('#sales-open-concerns'),notices={},responseInputs={};let editingGuide=null;
  const el=(tag,text,cls)=>{const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
  const section=(data,stage)=>({warmth:null,discussed:false,concerns:[],resolved:[],notes:'',responses:{},...(data.coaching?.[stage]||{})});
  function update(stage,patch){const data=read();if(!data)return;onChange({...data.coaching,[stage]:{...section(data,stage),...patch}});}
  function button(text,action){const b=el('button',text);b.type='button';b.onclick=action;return b;}
  function checkbox(text,checked,change){
   const label=el('label',undefined,'sales-coach-check'),input=el('input');input.type='checkbox';input.checked=checked;
   input.onchange=()=>change(input.checked);label.append(input,el('span',text));return label;
  }
  function hash(text){let value=2166136261;for(let i=0;i<text.length;i++){value^=text.charCodeAt(i);value=Math.imul(value,16777619);}return (value>>>0).toString(36);}
  function responseKey(q,responses){
   const base='q_'+q.key.replace(/[^a-z0-9_-]/gi,'_').toLowerCase().slice(0,48)+'_'+hash(q.prompt);
   let key=base,n=1;while(responses[key]&&responses[key].prompt!==q.prompt)key=base+'_'+n++;
   return key;
  }
  function renderCheckin(stage){
   const host=checkins[stage],data=read();if(!host)return;host.replaceChildren();host.hidden=!data;if(!data)return;
   host.className='sales-checkin';const saved=section(data,stage),top=el('div',undefined,'sales-checkin-heading');
   let body=host;
   if(stage==='objections'||stage==='close'){
    body=el('details',undefined,'sales-coach-optional');body.open=saved.concerns.length>0||!!saved.notes;
    body.append(el('summary','Optional notes and topics to revisit'));host.append(body);
   }
   top.append(el('h3','Section check-in (optional)'),checkbox('Discussed',saved.discussed,checked=>update(stage,{discussed:checked})));
   body.append(top);
   if(stage==='opening')host.append(el('p','Use these only if helpful. You can leave every check-in blank and continue the call.','sales-coach-hint'));
   const warmth=el('fieldset',undefined,'sales-warmth'),options=el('div',undefined,'sales-warmth-options');
   warmth.append(el('legend','Warmth'));
   for(const [value,title] of [[null,'Not rated'],[1,'1 · Unsure'],[2,'2 · Interested'],[3,'3 · Engaged']]){
    const label=el('label',undefined,'sales-warmth-choice'),input=el('input');input.type='radio';input.name='sales-warmth-'+stage;
    input.value=value===null?'':String(value);input.checked=saved.warmth===value;input.dataset.coachWarmth=stage;
    input.onchange=()=>{if(input.checked)update(stage,{warmth:value});};label.append(input,el('span',title));options.append(label);
   }
   warmth.append(options);body.append(warmth);
   const details=el('details',undefined,'sales-coach-topics');details.open=saved.concerns.length>0;
   details.append(el('summary','Topics to revisit'+(saved.concerns.length?' · '+saved.concerns.length:'')));
   const flags=el('div',undefined,'sales-coach-topic-grid');
   for(const [kind,title] of Object.entries(topics)){
    const label=checkbox(title,saved.concerns.includes(kind),checked=>{
     const current=section(read(),stage),concerns=current.concerns.filter(k=>k!==kind),resolved=current.resolved.filter(k=>k!==kind);
     if(checked)concerns.push(kind);update(stage,{concerns,resolved});
    });label.querySelector('input').dataset.coachConcern=kind;flags.append(label);
   }
   details.append(flags);body.append(details);
   const label=el('label','What should we dig deeper on later?'),notes=el('textarea');notes.id='sales-checkin-notes-'+stage;label.htmlFor=notes.id;
   notes.rows=2;notes.maxLength=3000;notes.value=saved.notes;notes.placeholder='Use their words. What is still unclear or holding them back?';notes.dataset.coachNotes=stage;
   notes.oninput=()=>update(stage,{notes:notes.value});body.append(label,notes);
   if(stage==='close'){
    const label=el('label','What they said about next steps'),select=el('select');select.id='sales-close-position';label.htmlFor=select.id;
    for(const [value,text] of [['','Not asked yet'],['open','Open to discussing next steps'],['considering','Still considering'],['not_now','Not now / follow up'],['no','Does not want to proceed']]){
     const option=el('option',text);option.value=value;select.append(option);
    }
    select.value=saved.position||'';select.onchange=()=>{update(stage,{position:select.value});refreshFrom('opening');syncPosition(true);};host.append(label,select);
   }
  }
  function renderQueue(){
   const data=read();if(!queue)return;queue.replaceChildren();queue.hidden=!data;if(!data)return;
   const open=engine.openConcerns(data.coaching),openKinds=new Set(open.map(c=>c.kind));
   const all=Object.keys(topics).filter(kind=>stages.some(s=>section(data,s).concerns.includes(kind)));
   queue.append(el('h3','Topics to work through'+(open.length?' · '+open.length+' open':'')));
   queue.append(el('p',all.length?'Mark a topic answered after you have discussed it and checked that it is clear.':'Flag topics in a section check-in. They will appear here for later in the call.','sales-coach-hint'));
   const answered=el('details',undefined,'sales-coach-answered');answered.append(el('summary','Answered topics'));
   for(const kind of all){
    const sources=stages.filter(s=>section(data,s).concerns.includes(kind)),isOpen=openKinds.has(kind),item=el('div',undefined,'sales-concern-item');
    const check=checkbox(topics[kind]+' · answered',!isOpen,checked=>{
     const current=read();if(!current)return;const next={...current.coaching};
     for(const stage of sources){const s=section(current,stage),resolved=s.resolved.filter(k=>k!==kind);if(checked)resolved.push(kind);next[stage]={...s,resolved};}
     onChange(next);refreshFrom('opening');
    });check.querySelector('input').dataset.coachResolved=kind;item.append(check,el('small','Raised in '+sources.map(s=>labels[s]).join(', ')));
    const notes=sources.map(s=>section(data,s).notes?labels[s]+': '+section(data,s).notes:'').filter(Boolean).join('\n');
    if(notes)item.append(el('p',notes,'sales-concern-notes'));
    (isOpen?queue:answered).append(item);
   }
   if(all.some(kind=>!openKinds.has(kind)))queue.append(answered);
  }
  function answerBox(stage,key,prompt,answer,onInput){
   const row=el('div',undefined,'sales-coach-answer'),label=el('label',prompt),input=el('textarea');
   input.id='sales-coach-response-'+stage+'-'+key;label.htmlFor=input.id;input.value=answer||'';input.rows=2;input.maxLength=5000;
   input.dataset.coachResponse=key;input.oninput=()=>onInput(input.value);row.append(label,input);responseInputs[stage][key]=input;return row;
  }
  function renderGuide(stage){
   const host=guides[stage],data=read();if(!host)return;host.replaceChildren();host.hidden=!data;if(!data)return;
   host.className='sales-guidance';responseInputs[stage]={};const saved=section(data,stage),result=engine.suggest({...data,stage}),header=el('div',undefined,'sales-guidance-heading');
   const position=section(data,'close').position;
   const reviewNumbers=stage==='objections'&&!['no','not_now'].includes(position)&&!engine.openConcerns(data.coaching).some(c=>c.kind==='budget');
   if(data.discoveryInWorksheet&&!reviewNumbers&&!result.questions.length&&!Object.values(saved.responses).some(value=>value.answer?.trim())){host.hidden=true;delete notices[stage];return;}
   header.append(el('h3',stage==='presentation'?'Anything to clarify':stage==='close'?'Next step':stage==='objections'?'Talk it through':'Suggested follow-up questions'));host.append(header);
   if(reviewNumbers){
    const numbers=button('Work through the numbers',()=>{
     const current=read();if(!current||current.leadId!==data.leadId||['no','not_now'].includes(section(current,'close').position))return;
     if(engine.openConcerns(current.coaching).some(c=>c.kind==='budget'))return;
     const s=section(current,stage);update(stage,{concerns:[...s.concerns.filter(k=>k!=='budget'),'budget'],resolved:s.resolved.filter(k=>k!=='budget')});
     refreshFrom(stage);
    });numbers.className='text-button';numbers.dataset.coachNumbers=stage;header.append(numbers);
   }
   host.append(el('p',result.focus,'sales-coach-focus'));
   const notice=el('p','Updated from the answers and check-ins recorded so far.','sales-coach-hint');notice.setAttribute('role','status');notices[stage]=notice;host.append(notice);
   const visible=new Set();
   function write(key,prompt,value,answerKey){
    const current=read();if(!current||current.leadId!==data.leadId)return;const s=section(current,stage),responses={...s.responses};
    if(!responses[key]&&Object.keys(responses).length>=30){notice.textContent='Keep additional detail in the section notes below.';return;}
    responses[key]={prompt,answer:value};const previous=editingGuide;editingGuide=stage;
    try{if(answerKey)onAnswer(answerKey,value);update(stage,{responses});}finally{editingGuide=previous;}
    limitResponses(stage,responses);
   }
   for(const q of result.questions){
    const key=responseKey(q,saved.responses);visible.add(key);
    const row=answerBox(stage,key,q.prompt,saved.responses[key]?.answer,value=>write(key,q.prompt,value,q.answerKey));
    if(q.key.startsWith('budget_'))row.querySelector('textarea').placeholder='Their own estimate or uncertainty; leave unknown amounts unknown.';
    row.append(el('small',q.why,'sales-coach-why'));host.append(row);
   }
   limitResponses(stage,saved.responses);
   const history=Object.entries(saved.responses).filter(([key,value])=>!visible.has(key)&&value.answer.trim());
   if(history.length){
    const earlier=el('details',undefined,'sales-coach-history');earlier.append(el('summary','Earlier questions and answers · '+history.length));
    for(const [key,value] of history){
     const pair=el('div',undefined,'sales-coach-previous'),answer=el('p',value.answer);
     const edit=button('Edit recorded answer',()=>{
      const current=read();if(!current||current.leadId!==data.leadId)return;
      const savedAnswer=section(current,stage).responses[key]?.answer||'';
      const row=answerBox(stage,key,value.prompt,savedAnswer,next=>{write(key,value.prompt,next);answer.textContent=next;});
      row.append(el('small','Edit this recorded response here. Current business facts remain editable in the standard questions.','sales-coach-hint'));
      answer.hidden=true;edit.hidden=true;pair.append(row);
     });
     pair.append(el('p',value.prompt,'sales-coach-previous-prompt'),answer,edit);earlier.append(pair);
    }
    host.append(earlier);
   }
  }
  function limitResponses(stage,responses){
   if(Object.keys(responses).length<30)return;
   for(const [key,input] of Object.entries(responseInputs[stage]||{}))if(!responses[key]){input.disabled=true;input.placeholder='Use the section notes for additional detail.';}
  }
  function foldStandard(stage){
   if(stage==='questions'&&read()?.discoveryInWorksheet)return;
   const selector={questions:'#sales-standard-discovery',objections:'#sales-standard-followup'}[stage];
   if(!selector)return;
   const target=doc.querySelector(selector);
   if(target)target.open=false;
  }
  function syncPosition(changed=false){
   const data=read(),tools=doc.querySelector('#sales-close-tools');if(!data||!tools)return;
   const position=section(data,'close').position;
   // A position is not payment consent. The operator opens these tools after
   // agreement; changing a position must never open them automatically.
   if(changed||position==='no'||position==='not_now'||position==='considering')tools.open=false;
  }
  function refreshFrom(stage){
   const index=stages.indexOf(stage);for(const target of stages)if(stages.indexOf(target)>=index){renderGuide(target);foldStandard(target);}
   renderQueue();syncPosition();
  }
  function markChanged(){
   let focused=editingGuide;
   if(!focused&&doc.activeElement)for(const stage of stages){
    let node=doc.activeElement;while(node){if(node===guides[stage]){focused=stage;break;}node=node.parentNode;}if(focused)break;
   }
   for(const stage of stages){
    if(stage===focused){if(notices[stage])notices[stage].textContent='Answer recorded. Other sections are up to date.';}
    else renderGuide(stage);
   }
   renderQueue();syncPosition();
  }
  function load(){
   for(const key of Object.keys(notices))delete notices[key];
   for(const stage of stages){renderCheckin(stage);renderGuide(stage);}renderQueue();syncPosition();
  }
  return {load,markChanged,refreshFrom,refreshAll:()=>refreshFrom('opening')};
 }
 return {create};
});
