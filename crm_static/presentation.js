(() => {
 const make=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n;};
 let current=null;
 const editors=new WeakMap();
 function attach(root,id,{examples=false,meeting=false}={}){
  const editor={};editors.set(root,editor);
  const active=()=>root.isConnected&&editors.get(root)===editor;
  root.replaceChildren();let data=null,dirty=false,busy=false,uploading=false,saveExample=null;
  let photoControls=[];
  const testRun=()=>(meeting||examples)&&window.BMTSalesCall?.isTestRun?.()===true;
  const testMessage='Test run: project photos are read-only. Choose Real meeting to save changes.';
  const blocked=()=>{if(!active())return true;if(!testRun())return false;state.textContent=testMessage;return true;};
  const state=make('p','Loading presentation photos…','booking-hint'),photos=make('div','','presentation-photos'),form=make('form'),inputs={};
  root.append(photos);
  const upload=make('details');upload.append(make('summary','Add a project photo'));
  const file=make('input');file.type='file';file.accept='image/jpeg,image/png,image/webp';
  const source=make('input');source.type='url';source.placeholder='https://their-company.com/projects';source.maxLength=2000;
  const service=make('input');service.placeholder='Concrete patios, deck construction, excavation…';service.maxLength=80;
  const caption=make('input');caption.placeholder='Completed driveway, patio, excavation…';caption.maxLength=180;
  for(const [text,input] of [['Photo file',file],['Company page where this photo was found',source],['What the project shows',caption],['Service shown in this photo',service]]){const l=make('label',text);l.append(input);upload.append(l);}
  const add=make('button','Save photo');add.type='button';upload.append(add,make('p','Use this company’s actual work. Photos are saved to this prospect and appear in their presentation. JPG, PNG or WebP, under 3 MB. At least 800 pixels on the short side and 1,200 on the long side.','booking-hint'));root.append(upload);
  if(examples){
   root.append(make('h3','Job-value example'),make('p','Illustration: close two of six qualified leads. Two jobs × the agreed job value = potential gross revenue before costs.','booking-hint'));
   const grid=make('div','','presentation-inputs');
   for(const [key,label] of [['job_low','Job value, low (USD)'],['job_high','Job value, high (USD)']]){
    const input=make('input');input.type='number';input.min=key.startsWith('job_')?'1':'0';input.step='1';if(key==='close_percent')input.max='100';inputs[key]=input;const l=make('label',label);l.append(input);grid.append(l);input.oninput=()=>{dirty=true;state.textContent='Example changes not yet saved.';};
   }
   const basis=make('select');basis.append(new Option('Illustrative job values','illustrative'),new Option('Job values confirmed with prospect','confirmed'));inputs.basis=basis;const label=make('label','Source of job values');label.append(basis);grid.append(label);basis.onchange=()=>{dirty=true;};
   const save=make('button','Save example');saveExample=save;save.type='submit';form.append(grid,make('p','These are scenario inputs, not a forecast from the ad budget. Their stated job value and contractor type also carry over from the discovery worksheet.','booking-hint'),save);root.append(form);
  }
  root.append(state);
  const example=()=>data?{id,settings:{...data.settings}}:null;
  const announceExample=()=>{const detail=example();if(detail)document.dispatchEvent(new CustomEvent('crm-presentation-example-changed',{detail}));};
  function refreshMode(){
   const readOnly=testRun();form.inert=readOnly||busy;upload.inert=readOnly||uploading;
   for(const input of [file,source,service,caption,...Object.values(inputs)])input.disabled=readOnly||busy||uploading;
   add.disabled=readOnly||busy||uploading;if(saveExample)saveExample.disabled=readOnly||busy||uploading;
   for(const item of photoControls)item.button.disabled=readOnly||item.fixed||item.pending;
   if(readOnly)state.textContent=testMessage;else if(state.textContent===testMessage)state.textContent=data?'Project photos loaded.':'Loading presentation photos…';
  }
  function draw(){
   if(!active())return;
   const draft=dirty?Object.fromEntries(Object.entries(inputs).map(([k,i])=>[k,i.value])):null;
   photos.replaceChildren();photoControls=[];
   for(const p of data.photos){const card=make('div','','presentation-photo'),img=make('img');img.src=p.url;img.alt=p.caption;const link=make('a','Photo source ↗');link.href=p.source_url;link.target='_blank';link.rel='noopener';const remove=make('button','Remove photo');remove.type='button';const removal={button:remove,fixed:false,pending:false};photoControls.push(removal);remove.onclick=async()=>{if(blocked())return;removal.pending=true;refreshMode();try{data=await api(`/api/leads/${id}/presentation-photos`,{method:'POST',body:JSON.stringify({op:'remove',id:p.id})});draw();state.textContent='Photo removed from the presentation.';}catch(e){state.textContent=e.message;}finally{removal.pending=false;refreshMode();}};const select=make('button',!p.creative_ready?'Higher resolution needed':data.photos.find(x=>x.creative_ready)?.id===p.id?'Used in preview':'Use in preview');select.type='button';const selection={button:select,fixed:!p.creative_ready||data.photos.find(x=>x.creative_ready)?.id===p.id,pending:false};photoControls.push(selection);select.onclick=async()=>{if(blocked()||selection.fixed)return;selection.pending=true;refreshMode();try{data=await api(`/api/leads/${id}/presentation-photos`,{method:'POST',body:JSON.stringify({op:'select',id:p.id})});draw();state.textContent='Preview photo selected.';}catch(e){state.textContent=e.message;}finally{selection.pending=false;refreshMode();}};card.append(img,make('p',p.caption),make('p',`${p.width} × ${p.height} pixels`),link,select,remove);photos.append(card);}
   if(!data.photos.length)photos.append(make('p','No presentation photos saved yet. Gather more information on Booked can research and attach project photos, or add a photo below.','booking-hint'));
   for(const [k,input] of Object.entries(inputs))input.value=draft?draft[k]:data.settings[k];
   refreshMode();announceExample();
  }
  async function save(){
   if(blocked())return false;
   if(uploading){state.textContent='Wait for the project photo to finish saving.';return false;}
   if(!data){state.textContent='Wait for the presentation inputs to load.';return false;}
   if(!examples||!dirty)return true;
   if(busy){state.textContent='Wait for the current save to finish.';return false;}
   busy=true;refreshMode();
   const submitted=JSON.stringify(Object.fromEntries(Object.entries(inputs).map(([k,i])=>[k,i.value])));
   try{const settings={opportunities_low:6,opportunities_high:6,close_percent:100/3,...Object.fromEntries(Object.entries(inputs).map(([k,i])=>[k,k==='basis'?i.value:Number(i.value)]))};data=await api(`/api/leads/${id}/presentation-data`,{method:'POST',body:JSON.stringify({revision:data.revision,settings})});dirty=JSON.stringify(Object.fromEntries(Object.entries(inputs).map(([k,i])=>[k,i.value])))!==submitted;state.textContent=dirty?'The submitted example was saved. Your newer changes still need saving.':'Presentation example saved.';announceExample();return !dirty;}catch(e){state.textContent=e.message;return false;}finally{busy=false;refreshMode();}
  }
  form.onsubmit=e=>{e.preventDefault();save();};
  add.onclick=async()=>{
   if(blocked())return;
   if(!file.files[0]||!source.value||!caption.value){state.textContent='Choose a project photo and fill in its source and description.';return;}
   if(file.files[0].size>3000000){state.textContent='Choose a photo under 3 MB.';return;}
   if(uploading||busy)return;
   const selected=file.files[0],metadata={source_url:source.value,caption:caption.value,service:service.value};
   uploading=true;refreshMode();state.textContent='Saving project photo…';
   try{
    const encoded=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=reject;reader.readAsDataURL(selected);});
    if(blocked())return;
    const result=await api(`/api/leads/${id}/presentation-photos`,{method:'POST',body:JSON.stringify({image_base64:encoded,...metadata})});
    // Preserve unsaved numerical inputs when adding a photo.
    const values=Object.fromEntries(Object.entries(inputs).map(([k,i])=>[k,i.value]));data=result;draw();if(dirty)for(const [k,v] of Object.entries(values))inputs[k].value=v;
    file.value='';source.value='';caption.value='';service.value='';upload.open=false;state.textContent='Photo saved. Open the presentation to see the ad concept.';
   }catch(e){state.textContent=e.message;}finally{uploading=false;refreshMode();}
  };
  api(`/api/leads/${id}/presentation-data`).then(d=>{if(!active())return;data=d;draw();state.textContent=testRun()?testMessage:'Project photos are saved separately for this prospect.';}).catch(e=>{if(active())state.textContent=e.message;});
  refreshMode();return {save,example,refreshMode};
 }
 document.addEventListener('crm-sales-prospect-selected',e=>{const root=document.querySelector('#sales-presentation-editor');root.hidden=!e.detail.id;current=null;if(e.detail.id)current=attach(root,e.detail.id,{meeting:true});else{editors.delete(root);root.replaceChildren();}});
 document.addEventListener('crm-sales-run-mode-changed',()=>current?.refreshMode?.());
 window.BMTPresentation={attach,save:()=>current?current.save():Promise.resolve(true),example:()=>current?.example?.()||null};
})();
