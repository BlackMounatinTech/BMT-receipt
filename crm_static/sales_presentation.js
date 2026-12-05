(() => {
 const dialog=document.querySelector('#photo-dialog'),full=document.querySelector('#photo-full'),caption=document.querySelector('#photo-caption');
 for(const button of document.querySelectorAll('[data-photo]'))button.addEventListener('click',()=>{full.src=button.dataset.photo;full.alt=button.dataset.caption;caption.textContent=button.dataset.caption;dialog.showModal();});
 document.querySelector('#photo-close').addEventListener('click',()=>dialog.close());
 dialog.addEventListener('click',event=>{if(event.target===dialog){const box=dialog.getBoundingClientRect();if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)dialog.close();}});
 const fullscreen=document.querySelector('#present-toggle');
 if(!document.documentElement.requestFullscreen)fullscreen.hidden=true;
 fullscreen.addEventListener('click',async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();}catch(_){fullscreen.textContent='Full screen unavailable';}});
 document.addEventListener('fullscreenchange',()=>fullscreen.textContent=document.fullscreenElement?'Exit full screen':'Full screen');
 // A prepared campaign is a read-only view of the current worksheet. These
 // fields never save a meeting or expose private check-in notes.
 const initialText=selector=>document.querySelectorAll(selector)[0]?.textContent||'';
 let context={leadId:Number(document.body.dataset.leadId)||null,service:initialText('[data-prospect-service]'),area:initialText('[data-prospect-area]'),job_value:initialText('[data-job-value]')},hasInitialContext=false;
 try{const initial=JSON.parse(document.querySelector('#campaign-context')?.textContent||'null');if(initial&&typeof initial==='object'&&!Array.isArray(initial)&&String(initial.leadId??'')===document.body.dataset.leadId){context={...context,...initial};hasInitialContext=true;}}catch(_){}
 const knownAreas=context.knownAreas;
 const text=(selector,value)=>{for(const target of document.querySelectorAll(selector))target.textContent=value;};
 let photoTicket=0;
 async function refreshProspectPhoto(){
  const leadId=document.body.dataset.leadId,image=document.querySelector('[data-prospect-photo]'),placeholder=document.querySelector('[data-prospect-photo-placeholder]');
  if(!/^\d+$/.test(leadId)||!image||!placeholder||typeof window.fetch!=='function')return;
  const ticket=++photoTicket;
  try{
   const response=await window.fetch(`/api/leads/${leadId}/presentation-data`,{cache:'no-store'});
   if(!response.ok)return;
   const data=await response.json();if(ticket!==photoTicket||!Array.isArray(data.photos))return;
   const ownPath=new RegExp(`^/api/leads/${leadId}/presentation-photos/[a-f0-9]{32}$`);
   const photo=data.photos.find(photo=>photo?.creative_ready===true&&typeof photo.url==='string'&&ownPath.test(photo.url));
   if(photo){image.src=photo.url;image.alt=typeof photo.caption==='string'?photo.caption.slice(0,180):'Project photo';image.hidden=false;placeholder.hidden=true;}
   else{image.hidden=true;image.removeAttribute('src');image.alt='';placeholder.hidden=false;}
  }catch(_){/* A failed read leaves this prospect's current photo intact. */}
 }
 function renderCampaign(){
  const plan=window.BMTCampaign?.prepare?.({...context,knownAreas});if(!plan)return;
  text('[data-campaign-headline]',plan.headline);text('[data-campaign-ad-body]',plan.adBody);
  text('[data-prospect-service]',plan.service);text('[data-campaign-services]',plan.adServices);text('[data-prospect-area]',plan.area||'Service area to confirm');text('[data-prospect-inquiry]',plan.inquiry);
  text('[data-job-value]',plan.jobValueLabel);text('[data-two-job-revenue]',plan.twoJobLabel);text('[data-three-job-revenue]',plan.threeJobLabel||'Confirm job value to calculate');text('[data-revenue-explanation]',plan.revenueExplanation);
  for(const [wins,prefix] of [[2,'two'],[3,'three']]){
   const scenario=plan.closeScenarios?.find(row=>row.wins===wins);
   for(const [budget,suffix] of [[900,'low'],[1500,'high']]){
    const multiple=scenario?.totalMarketingMultiples?.find(row=>row.adBudget===budget);
    text(`[data-${prefix}-spend-${suffix}-multiple]`,multiple?.label||'Confirm job value');
   }
  }
  for(const target of document.querySelectorAll('[data-capacity-note]')){target.textContent=plan.capacityNote;target.hidden=!plan.capacityNote;}
 }
 if(hasInitialContext)renderCampaign();
 window.addEventListener('message',event=>{
  if(!window.opener||event.origin!==location.origin||event.source!==window.opener||event.data?.type!=='bmt-presentation-context')return;
  if(String(event.data.leadId)!==document.body.dataset.leadId)return;
  const next={...context};
  for(const key of ['company','trade','service','area','job_value','capacity','inquiry'])if(typeof event.data[key]==='string')next[key]=event.data[key].slice(0,key==='job_value'?500:300);
  context=next;renderCampaign();refreshProspectPhoto();
 });
 if(window.opener)window.opener.postMessage({type:'bmt-presentation-ready'},location.origin);
})();
