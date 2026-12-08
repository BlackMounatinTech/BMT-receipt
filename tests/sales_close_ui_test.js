const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const nodes={},storage=new Map(),handlers={};
class Element{constructor(){this.value='';this.children=[];this.hidden=false;this.checked=false;}replaceChildren(...x){this.children=x;}append(...x){this.children.push(...x);}add(x){this.children.push(x);}setAttribute(k,v){this[k]=v;}reportValidity(){return true;}reset(){this.value='';}}
class Option{constructor(text,value){this.text=text;this.value=String(value);}}
const $=q=>nodes[q]||(nodes[q]=new Element()),inputs={};for(const k of ['email','receipt_client_name','receipt_client_location','payment_plan','payment_reference','date','time','zone','host_id'])inputs[k]=new Element();
$('#sales-close-details').elements={namedItem:k=>['email','receipt_client_name','receipt_client_location','payment_plan','payment_reference'].includes(k)?inputs[k]:null};$('#sales-onboarding-details').elements={namedItem:k=>['date','time','zone','host_id'].includes(k)?inputs[k]:null};
$('#sales-prospect').value='';$('#sales-receipt-upload').elements=[new Element(),new Element()];
const server={lead_id:1,company:'One',contact:'Pat',data:{email:'pat@example.com',receipt_client_name:'Pat Example',receipt_client_location:'Phoenix, Arizona',payment_plan:'50% deposit',payment_reference:'',zone:'Arizona',host_id:'michael'},revision:0,hosts:[{id:'michael',name:'Michael'}],messages:[],documents:[],meeting:null};let sent=0,paid=0,booked=0,requestCount=0;
const context={Option,Intl,Date,FormData:class{},document:{querySelector:$,createElement:()=>new Element(),addEventListener:(name,f)=>handlers[name]=f},window:{addEventListener(){}},localStorage:{getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},api:async(path,opts)=>{
 requestCount++;
 const p=opts?JSON.parse(opts.body):null;
 if(path.endsWith('/sales-close')&&p){assert.equal(p.revision,server.revision);server.data={...server.data,...p.data};server.revision++;}
 if(path.endsWith('/email/payment')){
  if(!p)return{to:server.data.email,sender:'michael@blackmountaintechnologies.ca',subject:'Payment link',body:'Pay $1,500 USD',digest:'preview-hash',attachments:[]};
  assert.equal(p.digest,'preview-hash');sent++;server.messages=[{kind:'payment',state:'sent'}];
 }
 if(path.endsWith('/payment')&&!path.includes('/email/')){paid++;assert(p.payment_received);server.customer=true;server.data.payment_confirmed='now';server.documents=[{kind:'Receipt',filename:'BMT_Receipt_1500_USD.pdf'}];server.revision++;}
 if(path.endsWith('/book')){booked++;server.meeting={state:'complete',start:'2030-01-02T17:00:00+00:00',timezone:'America/Phoenix',zone:'Arizona'};}
 if(path.endsWith('/abandon-booking')){assert.equal(p.revision,server.revision);assert.equal(p.job_id,'unused');server.meeting={...server.meeting,state:'abandoned',can_abandon:false};}
 return structuredClone(server);
 }};
vm.runInNewContext(fs.readFileSync('crm_static/lead_time.js','utf8'),context);
vm.runInNewContext(fs.readFileSync('crm_static/sales_time.js','utf8'),context);
vm.runInNewContext(fs.readFileSync('crm_static/sales_close.js','utf8'),context);
(async()=>{
 $('#sales-payment-checked').checked=true;await handlers['crm-sales-prospect-selected']({detail:{id:1}});assert.equal($('#sales-payment-checked').checked,false);assert.equal(inputs.email.value,'pat@example.com');assert.equal(inputs.receipt_client_name.value,'Pat Example');assert.equal(inputs.receipt_client_location.value,'Phoenix, Arizona');assert.equal(inputs.receipt_client_name.readOnly,false);assert.match($('#sales-company-zone').textContent,/Arizona/);$('#sales-onboarding-time').value='615';$('#sales-onboarding-time').oninput();assert.equal(inputs.time.value,'10:15');assert.match($('#sales-onboarding-time-preview').textContent,/Your time:/);assert.equal($('#sales-close-workspace').hidden,false);
 let blockedMeetingSaves=0;context.window.BMTSalesCall={isTestRun:()=>true,saveMeeting:async()=>{blockedMeetingSaves++;return true;}};
 await handlers['crm-sales-run-mode-changed']({detail:{mode:'test'}});const beforeTest=requestCount,beforeTestStorage=[...storage];
 inputs.email.value='practice@example.test';$('#sales-close-details').oninput();assert.deepEqual([...storage],beforeTestStorage,'Test close details must not write browser drafts');
 for(const id of ['sales-preview-payment','sales-preview-package','sales-close-send','sales-confirm-payment','sales-book-onboarding'])await $('#'+id).onclick();
 $('#sales-close-details').onsubmit({preventDefault(){}});$('#sales-onboarding-details').onsubmit({preventDefault(){}});$('#sales-receipt-upload').onsubmit({preventDefault(){}});
 assert.equal(requestCount,beforeTest,'Test mode cannot call save, preview, payment, booking or email APIs');assert.equal(blockedMeetingSaves,0);assert.equal(sent,0);assert.equal(paid,0);assert.equal(booked,0);assert.match($('#sales-close-error').textContent,/Test run/);assert.equal($('#sales-close-send').disabled,true);
 delete context.window.BMTSalesCall;await handlers['crm-sales-run-mode-changed']({detail:{mode:'real'}});assert.equal($('#sales-preview-payment').disabled,false);inputs.email.value='pat@example.com';$('#sales-payment-checked').checked=false;
 console.log('PASS: Test run blocks every close action, leaves inputs local and restores real controls only when selected');
 let meetingSaves=0,releaseSave;const saveGate=new Promise(resolve=>releaseSave=resolve);
 context.window.BMTSalesCall={saveMeeting:async id=>{assert.equal(id,1);meetingSaves++;await saveGate;return true;}};
 await $('#sales-preview-payment').onclick();assert.equal(meetingSaves,0,'Preview must not finalize a meeting');assert.equal(sent,0);assert.equal($('#sales-close-preview').hidden,false);assert.match($('#sales-close-recipient').textContent,/pat@example.com/);
 const sendAfterSave=$('#sales-close-send').onclick();assert.equal(meetingSaves,1);assert.equal(sent,0,'Email must wait for the meeting save');releaseSave();await sendAfterSave;assert.equal(sent,1);
 let testMode=false,releaseModeSave;context.window.BMTSalesCall={isTestRun:()=>testMode,saveMeeting:()=>new Promise(resolve=>releaseModeSave=resolve)};
 await $('#sales-preview-payment').onclick();const modeRaceSend=$('#sales-close-send').onclick();testMode=true;await handlers['crm-sales-run-mode-changed']({detail:{mode:'test'}});releaseModeSave(true);await modeRaceSend;assert.equal(sent,1,'Switching to Test during the save must block the eventual email');assert.match($('#sales-close-error').textContent,/Test run/);
 testMode=false;await handlers['crm-sales-run-mode-changed']({detail:{mode:'real'}});
 context.window.BMTSalesCall={saveMeeting:async()=>false};await $('#sales-preview-payment').onclick();await $('#sales-close-send').onclick();assert.equal(sent,1);assert.match($('#sales-close-error').textContent,/Save the meeting before sending/);
 context.window.BMTSalesCall={saveMeeting:async()=>{throw Error('Meeting save failed');}};await $('#sales-close-send').onclick();assert.equal(sent,1);assert.match($('#sales-close-error').textContent,/Meeting save failed/);
 delete context.window.BMTSalesCall;await $('#sales-close-send').onclick();assert.equal(sent,2,'Legacy close flow must work when no meeting-save API is present');
 let releaseChangedSave;context.window.BMTSalesCall={saveMeeting:()=>new Promise(resolve=>releaseChangedSave=resolve)};
 await $('#sales-preview-payment').onclick();const changedSelectionSend=$('#sales-close-send').onclick();
 server.lead_id=2;await handlers['crm-sales-prospect-selected']({detail:{id:2}});releaseChangedSave(true);await changedSelectionSend;
 assert.equal(sent,2,'A selection change during the meeting save must block sending');assert.match($('#sales-close-error').textContent,/selected prospect changed/);
 server.lead_id=1;await handlers['crm-sales-prospect-selected']({detail:{id:1}});delete context.window.BMTSalesCall;
 console.log('PASS: actual send waits for meeting save, failed saves block email, preview does not finalize, optional API remains compatible');
 await $('#sales-confirm-payment').onclick();assert.equal(paid,0);assert.match($('#sales-close-error').textContent,/Check Stripe/);
 inputs.payment_reference.value='pi_test';$('#sales-payment-checked').checked=true;await $('#sales-confirm-payment').onclick();assert.equal(paid,1);assert.equal($('#sales-confirm-payment').disabled,true);assert.equal(inputs.receipt_client_name.readOnly,true);assert.equal(inputs.receipt_client_location.readOnly,true);assert.match($('#sales-payment-status').textContent,/Receipt attached/);assert.match($('#sales-close-documents').children[0].children[0].textContent,/BMT_Receipt_1500_USD/);
 inputs.date.value='2030-01-02';inputs.time.value='10:00';await $('#sales-book-onboarding').onclick();assert.equal(booked,1);assert.match($('#sales-onboarding-status').textContent,/20 minutes/);
 server.contract_status='Signed';server.documents=[{kind:'Contract',filename:'signed.pdf',signed:true}];await handlers['crm-sales-prospect-selected']({detail:{id:1}});assert.match($('#sales-payment-status').textContent,/Contract signed/);assert.match($('#sales-close-documents').children[0].children[0].textContent,/Signed contract/);
 server.meeting={id:'unused',state:'failed',can_abandon:true,error:'Host busy'};await handlers['crm-sales-prospect-selected']({detail:{id:1}});const release=$('#sales-onboarding-details').children.find(e=>e.id==='sales-abandon-onboarding');assert.equal(release.hidden,false);inputs.date.value='2031-01-03';await release.onclick();assert.equal(server.meeting.state,'abandoned');assert.equal(release.hidden,true);assert.equal(inputs.date.value,'2031-01-03');assert(server.data.payment_confirmed);
 console.log('PASS: selected customer, preview-before-send, explicit Stripe check, payment confirmation and onboarding handoff');
})().catch(e=>{console.error(e);process.exitCode=1;});
