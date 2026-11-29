(() => {
 const choices=[['cold','practice-cold'],['sales','practice-sales']];
 for(const [name,id] of choices)document.getElementById(id).onclick=()=>{
  if(name==='sales'){const frame=document.getElementById('practice-ryan');if(!frame.getAttribute('src'))frame.src=frame.dataset.src;}
  for(const [kind,button] of choices){
   document.getElementById(button).setAttribute('aria-pressed',String(kind===name));
   document.getElementById('practice-'+kind+'-panel').hidden=kind!==name;
  }
 };
})();
