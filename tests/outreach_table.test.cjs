const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
function setup(){
 class Node{constructor(){this.children=[];this.value='';this.checked=false;this.hidden=false;}append(...x){this.children.push(...x);}replaceChildren(...x){this.children=x;}setAttribute(k,v){this[k]=v;}showModal(){this.open=true;}close(){this.open=false;}}
 const ids={},$=s=>ids[s]??=new Node(),requests=[];
 const ctx={BMTLeadTime:{labels:{Central:'America/Chicago'},zoneFor:()=> 'America/Chicago'},BMTBusinessHours:{intervals:()=> '7 AM–10 PM'},window:{},document:{querySelector:$,createElement:()=>new Node()},activityLabel:x=>x||'Unknown',OutreachList:require('../crm_static/outreach_list.js'),api:async(url,opts)=>{const payload=JSON.parse(opts.body);requests.push([url,payload]);return {ok:true,list_id:payload.list_id};}};
 vm.runInNewContext(fs.readFileSync('crm_static/outreach_table.js','utf8'),ctx);
 const root=$('#lead-list');return {$,requests,render:ctx.window.OutreachInboxTable.render,root,body:()=>root.children[1].children[0].children[1]};
}
test('compact table paginates and agreed DM handoff carries chosen lead details',async()=>{
 const {$,requests,render,root,body}=setup();let pushed=0,destination='';
 const rows=Array.from({length:120},(_,i)=>({id:i+1,revision:2,company:'Company '+(i+1),phone:'555-555-0100',contact_method:'Facebook DM',conversation_state:'Waiting on them',last_message:{text:'Call me Friday',direction:'inbound'},last_activity_at:'2026-11-28'}));
 render(rows,{key:'all',open(){},pushed:listId=>{pushed++;destination=listId;}});
 root.querySelector=()=>root.children.find(n=>n.className==='outreach-table-wrap');
 root.querySelector().scrollTop=350;root.querySelector().scrollLeft=80;
 render(rows,{key:'all',open(){},pushed:listId=>{pushed++;destination=listId;}});
 assert.equal(root.querySelector().scrollTop,350);assert.equal(root.querySelector().scrollLeft,80);
 assert.equal(body().children.length,50);
 root.children[2].children[2].onclick();assert.equal(body().children[0].children[0].children[0].textContent,'Company 51');
 body().children[0].children[5].children[1].onclick();assert.equal($('#dm-handoff-company').textContent,'Company 51');assert.equal($('#dm-handoff-phone').value,'555-555-0100');assert.equal($('#dm-handoff-agreed').checked,false);
 assert.equal($('#dm-handoff-agreement').hidden,false);assert.equal($('#dm-handoff-agreed').required,true);
 await $('#dm-handoff-form').onsubmit({preventDefault(){}});assert.equal(requests.length,0);assert.match($('#dm-handoff-error').textContent,/agreed/);
 $('#dm-handoff-agreed').checked=true;$('#dm-handoff-summary').value='Friday call agreed';await $('#dm-handoff-form').onsubmit({preventDefault(){}});
 assert.equal(requests[0][0],'/api/outreach-inbox/51/call-list');assert.equal(requests[0][1].agreed,true);assert.equal(requests[0][1].zone,'America/Chicago');assert.equal(requests[0][1].summary,'Friday call agreed');assert.equal(pushed,1);assert.equal($('#dm-handoff').open,false);
 assert.equal(requests[0][1].list_id,'dm-leads');assert.equal(requests[0][1].manually_selected,false);assert.equal(destination,'dm-leads');
 render(rows,{key:'replies',open(){},pushed(){}});assert.equal(body().children[0].children[0].children[0].textContent,'Company 1');
 rows[0].last_message={direction:'outbound',text:'A very long sales pitch'};
 render(rows,{key:'replies',open(){},pushed(){}});body().children[0].children[5].children[1].onclick();assert.equal($('#dm-handoff-summary').value,'');
});

test('manual Warm Leads selection requires no agreement and preserves an honest pending state',async()=>{
 const {$,requests,render,body}=setup();let destination='';
 const lead={id:1861,revision:7,company:'Selected company',phone:'931-623-1434',conversation_state:'Waiting on them',has_human_reply:false,last_message:{direction:'outbound',text:'May I call you?'},business_hours:{source:'No published staffed hours found',source_url:'https://example.com/contact',weekly:{}}};
 render([lead],{key:'all',open(){},pushed:listId=>destination=listId});
 const actions=()=>body().children[0].children[5].children;
 assert.equal(actions()[2].textContent,'Add to Warm Leads');actions()[2].onclick();
 assert.equal($('#dm-handoff-title').textContent,'Add to Warm Leads');assert.equal($('#dm-handoff-submit').textContent,'Add to Warm Leads');
 assert.equal($('#dm-handoff-agreement').hidden,true);assert.equal($('#dm-handoff-agreed').required,false);assert.equal($('#dm-handoff-agreed').checked,false);
 assert.match($('#dm-handoff-purpose').textContent,/No human reply is recorded/);assert.equal($('#dm-handoff-summary').value,'');
 $('#dm-handoff-summary').value='Selected manually; email reply still pending.';await $('#dm-handoff-form').onsubmit({preventDefault(){}});
 assert.equal(requests.length,1);assert.equal(requests[0][0],'/api/outreach-inbox/1861/call-list');
 assert.equal(requests[0][1].list_id,'warm-leads');assert.equal(requests[0][1].manually_selected,true);assert.equal(requests[0][1].agreed,false);assert.equal(destination,'warm-leads');
 lead.dm_call_handoff={list_id:'warm-leads',summary:'Selected manually; email reply still pending.'};
 render([lead],{key:'all',open(){},pushed(){}});
 assert.equal(body().children[0].children[2].children[0].textContent,'Warm Leads · Pending · No human reply yet');
 assert.equal(actions()[2].textContent,'In Warm Leads');assert.equal(actions()[2].disabled,true);
 assert.equal(actions()[1].textContent,'Move to DM leads');assert.equal(actions()[1].disabled,false);actions()[1].onclick();
 assert.equal($('#dm-handoff-agreement').hidden,false);assert.equal($('#dm-handoff-agreed').required,true);assert.equal($('#dm-handoff-agreed').checked,false);
 assert.equal($('#dm-handoff-summary').value,'');
 await $('#dm-handoff-form').onsubmit({preventDefault(){}});assert.equal(requests.length,1);
 $('#dm-handoff-agreed').checked=true;$('#dm-handoff-summary').value='They agreed to a Monday call after replying today.';await $('#dm-handoff-form').onsubmit({preventDefault(){}});
 assert.equal(requests.length,2);assert.equal(requests[1][1].list_id,'dm-leads');assert.equal(requests[1][1].agreed,true);assert.equal(requests[1][0],requests[0][0]);
 assert.equal(requests[1][1].summary,'They agreed to a Monday call after replying today.');
 lead.has_human_reply=true;lead.conversation_state='Needs reply';render([lead],{key:'all',open(){},pushed(){}});
 assert.equal(body().children[0].children[2].children[0].textContent,'Warm Leads · Needs reply');
 lead.has_human_reply=false;
 for(const state of ['Needs review','Closed','Meeting booked']){
  lead.conversation_state=state;render([lead],{key:'all',open(){},pushed(){}});
  assert.equal(body().children[0].children[2].children[0].textContent,'Warm Leads · '+state);
 }
});

test('existing DM and closed leads cannot be selected for another calling list',()=>{
 const {render,body}=setup();
 const lead={id:1,company:'Already selected',conversation_state:'Waiting on them',dm_call_handoff:{}};
 render([lead],{key:'all',open(){},pushed(){}});
 let actions=body().children[0].children[5].children;
 assert.equal(actions.length,2);assert.equal(actions[1].textContent,'In DM leads');assert.equal(actions[1].disabled,true);
 assert.equal(body().children[0].children[2].children[0].textContent,'DM leads · Waiting on them');
 lead.dm_call_handoff=null;lead.conversation_state='Meeting booked';render([lead],{key:'all',open(){},pushed(){}});
 actions=body().children[0].children[5].children;assert.equal(actions[1].disabled,true);assert.equal(actions[2].disabled,true);
});
