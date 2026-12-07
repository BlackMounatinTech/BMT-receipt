(()=>{
const dialog=$('#customer-profile');let record=null,dirty=false,ticket=0,busy=false;
let salesLabels={};api('/api/sales-call/questions').then(r=>{salesLabels={...Object.fromEntries([...r.common,...Object.values(r.specific).flat(),...r.follow_up].map(([key,prompt])=>[key,prompt.split('\n')[0]])),...r.extra_labels,trade:'Contractor type'};}).catch(()=>{});
let onboardingLabels={};api('/api/onboarding/fields').then(r=>{onboardingLabels=Object.fromEntries(r.fields.map(f=>[f.key,f.label]));}).catch(()=>{});
const fields=['contract_url','invoice_url','payment_url','payment_reference','payment_plan','paid_at','notes','results_from','results_to','ad_spend','qualified_leads','quotes_sent','jobs_won','job_revenue','contract_status'];
const form=$('#customer-profile-form'),documentForm=$('#customer-document-form'),state=t=>$('#customer-profile-state').textContent=t;
const contractLabel=el('label','','Contract signature status'),contractStatus=el('select','');contractStatus.name='contract_status';contractStatus.id='customer-contract-status';
for(const value of ['Awaiting signature','Signed']){const option=el('option','',value);option.value=value;contractStatus.append(option);}contractLabel.append(contractStatus);form.prepend(contractLabel);
const history=el('section','');history.id='customer-results-history';form.after(history);
const continueClose=el('button','','Continue close');continueClose.id='customer-continue-close';continueClose.type='button';$('#customer-open-onboarding').parentElement.append(continueClose);
const signedOption=el('option','','Signed contract (received and signed)');signedOption.value='Signed contract';documentForm.elements.namedItem('kind').append(signedOption);
function lock(value){form.inert=value;documentForm.inert=value;for(const id of ['customer-profile-close','customer-edit-contact','customer-open-onboarding','customer-continue-close'])$('#'+id).disabled=value;}
function documents(){const root=$('#customer-documents');root.replaceChildren();for(const d of record.documents){const a=el('a','',d.kind+': '+d.filename);a.href='/api/customers/'+record.lead.id+'/documents/'+d.id;root.append(a,document.createElement('br'));}if(!record.documents.length)root.textContent='No documents attached yet.';}
function resultsHistory(){
 history.replaceChildren();const rows=record.results_history||[];
 if(!rows.length)return;
 const details=el('details',''),summary=el('summary','','Saved result periods and versions ('+rows.length+')'),wrap=el('div','stats-table-wrap'),table=el('table','stats-table'),head=el('tr','');
 for(const label of ['Period','Ad spend USD','Qualified leads','Quotes','Jobs won','Job revenue USD','Recorded']){const cell=el('th','',label);cell.scope='col';head.append(cell);}const thead=el('thead','');thead.append(head);table.append(thead);const body=el('tbody','');
 for(const row of rows){const d=row.data||{},tr=el('tr',''),values=[[d.results_from,d.results_to].filter(Boolean).join(' – ')||'Period not recorded',d.ad_spend,d.qualified_leads,d.quotes_sent,d.jobs_won,d.job_revenue,(row.created_at?new Date(row.created_at).toLocaleString():'')+(row.legacy?' · Earlier saved period':' · Version '+row.profile_revision)];for(const value of values)tr.append(el('td','',value??''));body.append(tr);}
 table.append(body);wrap.append(table);details.append(summary,wrap);history.append(details);
}
function render(){
 $('#customer-profile-title').textContent=record.lead.company;$('#customer-profile-contact').textContent=[record.lead.contact,record.lead.email,record.lead.phone].filter(Boolean).join(' · ');
 for(const k of fields)form.elements[k].value=k==='contract_status'?(record.contract_status||record.data[k]||'Awaiting signature'):(record.data[k]??'');
 const metrics=$('#customer-profile-metrics');metrics.replaceChildren();for(const [label,value]of [['Logged calls',record.calls],['Qualified leads',record.data.qualified_leads??'—'],['Jobs won',record.data.jobs_won??'—']])metrics.append(el('div','stats-card',label+': '+value));
 const prefs=$('#customer-ad-preferences');prefs.replaceChildren();if(record.onboarding){for(const[k,v]of Object.entries(record.onboarding.data)){if(v)prefs.append(el('p','',(onboardingLabels[k]||k.replaceAll('_',' '))+': '+v));}}else prefs.textContent='Complete their onboarding worksheet to save advertising preferences here.';
 if(record.discovery&&Object.values(record.discovery).some(Boolean)){prefs.append(el('h3','','Sales call answers'));for(const[k,v]of Object.entries(record.discovery)){if(v)prefs.append(el('p','',(salesLabels[k]||k.replaceAll('_',' '))+': '+v));}}
 const meetingHistory=el('div','');
 prefs.append(meetingHistory);
 window.BMTSalesMeetingHistory?.show(meetingHistory,record.lead.id);
 documents();resultsHistory();dirty=false;state('');
}
async function open(id){
 if(busy)return false;if(dirty&&!confirm('Discard unsaved profile changes?'))return false;
 const n=++ticket;record=null;dirty=false;dialog.showModal();lock(true);$('#customer-profile-title').textContent='Loading customer…';$('#customer-profile-contact').textContent='';$('#customer-profile-metrics').replaceChildren();$('#customer-ad-preferences').replaceChildren();$('#customer-documents').replaceChildren();history.replaceChildren();form.reset();state('Loading customer…');
 try{const r=await api('/api/customers/'+id);if(n!==ticket)return false;record=r;render();return true;}catch(e){if(n===ticket)state(e.message);return false;}finally{if(n===ticket)lock(false);}
}
function close(){if(busy)return;if(dirty&&!confirm('Discard unsaved profile changes?'))return;dirty=false;++ticket;lock(false);dialog.close();}
$('#customer-profile-close').onclick=close;dialog.addEventListener('cancel',e=>{e.preventDefault();close();});form.oninput=()=>{dirty=true;};
form.onsubmit=async e=>{
 e.preventDefault();if(!record||busy)return;
 const id=record.lead.id,n=ticket,revision=record.revision,data={};for(const k of fields)data[k]=form.elements[k].value;
 busy=true;lock(true);
 try{const result=await api('/api/customers/'+id,{method:'POST',body:JSON.stringify({data,revision})});if(n!==ticket||record?.lead.id!==id)return;record=result;render();state('Customer profile saved.');}catch(e){if(n===ticket)state(e.message);}finally{busy=false;if(n===ticket)lock(false);}
};
$('#customer-edit-contact').onclick=()=>{if(!record||busy)return;if(dirty&&!confirm('Discard unsaved changes?'))return;dirty=false;++ticket;dialog.close();openLead(record.lead);};
$('#customer-open-onboarding').onclick=async()=>{if(!record||busy)return;if(dirty&&!confirm('Discard unsaved changes?'))return;dirty=false;++ticket;dialog.close();await window.BMTOnboarding.open(record.lead.id);};
continueClose.onclick=async()=>{
 if(!record||busy)return;if(dirty&&!confirm('Discard unsaved profile changes and continue the close?'))return;
 const id=record.lead.id,n=ticket;busy=true;lock(true);
 try{if(!window.BMTSalesCall)throw Error('Sales Call is still loading. Try again.');if(await window.BMTSalesCall.open(id)===false)throw Error('Could not open Sales Call. Your profile changes are kept. Refresh the customer and try again.');dirty=false;++ticket;dialog.close();}catch(e){if(n===ticket)state(e.message);}finally{busy=false;lock(false);}
};
documentForm.onsubmit=async e=>{
 e.preventDefault();if(!record||busy)return;
 const f=e.currentTarget,id=record.lead.id,n=ticket,uploadKind=f.elements.namedItem('kind').value;busy=true;lock(true);
 try{const response=await fetch('/api/customers/'+id+'/documents',{method:'POST',headers:{'X-CSRF-Token':$('meta[name="csrf"]').content},body:new FormData(f)});const r=await response.json();if(!response.ok)throw Error(r.error||'Upload failed');if(n!==ticket||record?.lead.id!==id)return;
  if(!dirty){record=r;render();state('Document attached.');}else{record.documents=r.documents;record.contract_status=r.contract_status||r.data?.contract_status||record.contract_status;if(uploadKind==='Signed contract')contractStatus.value=record.contract_status||'Signed';documents();state('Document attached. Your unsaved profile changes are kept; reload and review if saving reports a conflict.');}f.reset();
 }catch(e){if(n===ticket)state(e.message);}finally{busy=false;if(n===ticket)lock(false);}
};
window.addEventListener('beforeunload',e=>{if(dirty||busy){e.preventDefault();e.returnValue='';}});
window.BMTCustomerProfile={open};
})();
