(() => {
 const dialog=document.querySelector('#photo-dialog'),full=document.querySelector('#photo-full'),caption=document.querySelector('#photo-caption');
 for(const button of document.querySelectorAll('[data-photo]'))button.addEventListener('click',()=>{full.src=button.dataset.photo;full.alt=button.dataset.caption;caption.textContent=button.dataset.caption;dialog.showModal();});
 document.querySelector('#photo-close').addEventListener('click',()=>dialog.close());
 dialog.addEventListener('click',event=>{if(event.target===dialog){const box=dialog.getBoundingClientRect();if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)dialog.close();}});
 const fullscreen=document.querySelector('#present-toggle');
 if(!document.documentElement.requestFullscreen)fullscreen.hidden=true;
 fullscreen.addEventListener('click',async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();}catch(_){fullscreen.textContent='Full screen unavailable';}});
 document.addEventListener('fullscreenchange',()=>fullscreen.textContent=document.fullscreenElement?'Exit full screen':'Full screen');
 // The worksheet can provide its current display fields without saving a test
 // meeting. Ignore any other window, origin or prospect. Never render HTML.
 window.addEventListener('message',event=>{
  if(event.origin!==location.origin||event.source!==window.opener||event.data?.type!=='bmt-presentation-context')return;
  if(String(event.data.leadId)!==document.body.dataset.leadId)return;
  const clean=value=>typeof value==='string'?value.trim().replace(/\s+/g,' ').slice(0,200):'';
  const service=clean(event.data.service),area=clean(event.data.area);
  if(service)for(const target of document.querySelectorAll('[data-prospect-service]'))target.textContent=service;
  if(area)for(const target of document.querySelectorAll('[data-prospect-area]'))target.textContent=area;
 });
 if(window.opener)window.opener.postMessage({type:'bmt-presentation-ready'},location.origin);
})();
