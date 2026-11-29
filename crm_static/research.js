/* Published hours stay separate from call notes and sales information. */
globalThis.BMTResearchHours=(()=>{
 function minute(value,end=false){
  const match=String(value).trim().toLowerCase().replace(/\./g,'').match(/^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$/);
  if(!match)throw Error('Use a time such as 7 AM or 07:00.');
  let hour=Number(match[1]),min=Number(match[2]||0);
  if(min>59||hour>24||match[3]&&(hour<1||hour>12)||hour===24&&(!end||min!==0))throw Error('Check the opening and closing times.');
  if(match[3])hour=hour%12+(match[3]==='pm'?12:0);
  return hour*60+min;
 }
 function periods(value){
  const lines=String(value).split(/[,;\n]+/).map(s=>s.trim()).filter(Boolean);
  if(!lines.length||lines.length>4)throw Error('Enter one to four opening periods, such as 7 AM–5 PM.');
  return lines.map(line=>{const parts=line.split(/\s*(?:-|–|—|\bto\b)\s*/i);if(parts.length!==2)throw Error('Separate opening and closing times with a dash.');const a=minute(parts[0]),b=minute(parts[1],true);if(a===b)throw Error('For a full day, choose Open 24 hours.');return[a,b];});
 }
 const clock=n=>String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0');
 return{minute,periods,clock};
})();
if(typeof module!=='undefined')module.exports=BMTResearchHours;
(()=>{
 if(typeof document==='undefined')return;
 const dialog=document.getElementById('hours-editor'),form=document.getElementById('hours-form');
 let lead=null,onSaved=null,busy=false,ticket=0;
 const $=id=>document.getElementById(id),fields=[];
 const make=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;};
 const zone=$('hours-zone');zone.append(new Option('Choose company time zone',''));
 for(const [name,value]of Object.entries(BMTLeadTime.labels))zone.append(new Option(name,value));
 for(const [index,day]of ['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'].entries()){
  const row=make('div');row.className='hours-editor-day';
  const label=make('label',day),status=make('select');status.id='hours-day-'+index;label.htmlFor=status.id;
  for(const [value,text]of [['unknown','Unverified'],['open','Published hours'],['closed','Closed'],['full','Open 24 hours']])status.append(new Option(text,value));
  label.append(status);const hoursLabel=make('label','Opening periods'),input=make('input');input.id='hours-periods-'+index;hoursLabel.htmlFor=input.id;input.placeholder='7 AM–5 PM';input.maxLength=160;hoursLabel.append(input);
  status.onchange=()=>{input.disabled=status.value!=='open';input.required=status.value==='open';};
  row.append(label,hoursLabel);$('hours-days').append(row);fields.push({index,status,input});
 }
 async function open(company,done){
  if(busy)return;const mine=++ticket;lead=null;onSaved=done;form.reset();form.inert=true;$('hours-error').textContent='';$('hours-state').textContent='Loading company hours…';$('hours-company').textContent=company.company;dialog.showModal();
  try{
   const data=await api('/api/leads');if(mine!==ticket)return;
   lead=data.leads.find(l=>l.id===company.id);if(!lead)throw Error('Company not found.');
   let h={};try{h=JSON.parse(lead.business_hours||'{}');}catch{}
   zone.value=BMTLeadTime.zoneFor(lead)||'';$('hours-source').value=h.source||'';$('hours-source-url').value=h.source_url||'';
   for(const {index,status,input}of fields){const p=h.weekly?.[String(index)];status.value=!Array.isArray(p)?'unknown':!p.length?'closed':p.length===1&&p[0][0]===0&&p[0][1]===1440?'full':'open';input.value=Array.isArray(p)?p.map(([a,b])=>BMTResearchHours.clock(a)+'–'+BMTResearchHours.clock(b)).join(', '):'';status.onchange();}
   $('hours-state').textContent=h.checked_at?'Last recorded check: '+h.checked_at+' · Save only after checking the source again.':'Save the published hours, or explicitly leave them unverified if unavailable.';
  }catch(e){$('hours-error').textContent=e.message;}
  finally{if(mine===ticket)form.inert=false;}
 }
 function close(){if(busy)return;++ticket;dialog.close();}
 $('hours-close').onclick=close;dialog.addEventListener('cancel',e=>{e.preventDefault();close();});
 form.onsubmit=async e=>{
  e.preventDefault();if(busy||!lead)return;$('hours-error').textContent='';
  try{
   const weekly={};for(const {index,status,input}of fields){if(status.value==='open')weekly[index]=BMTResearchHours.periods(input.value);else if(status.value==='closed')weekly[index]=[];else if(status.value==='full')weekly[index]=[[0,1440]];}
   let source=$('hours-source').value.trim();if(!Object.keys(weekly).length&&!/unverified|not published|unknown|unavailable/i.test(source))source='Hours unverified: '+source;
   busy=true;form.inert=true;$('hours-close').disabled=true;$('hours-state').textContent='Saving hours…';
   const result=await api('/api/leads/'+lead.id+'/hours',{method:'POST',body:JSON.stringify({revision:lead.revision,zone:zone.value,checked_now:$('hours-checked').checked,business_hours:{weekly,source,source_url:$('hours-source-url').value.trim()}})});
   const callback=onSaved;dialog.close();lead=result.lead;
   if(callback)await callback(result.lead);document.dispatchEvent(new CustomEvent('crm-research-updated',{detail:{lead:result.lead}}));
  }catch(error){$('hours-error').textContent=error.message;}
  finally{busy=false;form.inert=false;$('hours-close').disabled=false;}
 };
 window.BMTResearch={open};
})();
