const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
test('compact table paginates and manual handoff carries chosen lead details',async()=>{
 class Node{constructor(){this.children=[];this.value='';this.checked=false;this.hidden=false;}append(...x){this.children.push(...x);}replaceChildren(...x){this.children=x;}setAttribute(k,v){this[k]=v;}showModal(){this.open=true;}close(){this.open=false;}}
 const ids={},$=s=>ids[s]??=new Node(),requests=[];let pushed=0;
 const ctx={BMTLeadTime:{labels:{Central:'America/Chicago'},zoneFor:()=> 'America/Chicago'},BMTBusinessHours:{intervals:()=> '7 AM–10 PM'},window:{},document:{querySelector:$,createElement:()=>new Node()},activityLabel:x=>x||'Unknown',OutreachList:{label:x=>x||'Unknown'},api:async(url,opts)=>{requests.push([url,JSON.parse(opts.body)]);return {ok:true};}};
 vm.runInNewContext(fs.readFileSync('crm_static/outreach_table.js','utf8'),ctx);
 const rows=Array.from({length:120},(_,i)=>({id:i+1,revision:2,company:'Company '+(i+1),phone:'555-555-0100',contact_method:'Facebook DM',conversation_state:'Waiting on them',last_message:{text:'Call me Friday',direction:'inbound'},last_activity_at:'2026-11-28'}));
 const render=ctx.window.OutreachInboxTable.render,root=$('#lead-list');render(rows,{key:'all',open(){},pushed:()=>pushed++});
 root.querySelector=()=>root.children.find(n=>n.className==='outreach-table-wrap');
 root.querySelector().scrollTop=350;root.querySelector().scrollLeft=80;
 render(rows,{key:'all',open(){},pushed:()=>pushed++});
 assert.equal(root.querySelector().scrollTop,350);assert.equal(root.querySelector().scrollLeft,80);
 const body=()=>root.children[1].children[0].children[1];assert.equal(body().children.length,50);
 root.children[2].children[2].onclick();assert.equal(body().children[0].children[0].children[0].textContent,'Company 51');
 body().children[0].children[5].children[1].onclick();assert.equal($('#dm-handoff-company').textContent,'Company 51');assert.equal($('#dm-handoff-phone').value,'555-555-0100');assert.equal($('#dm-handoff-agreed').checked,false);
 $('#dm-handoff-agreed').checked=true;$('#dm-handoff-summary').value='Friday call agreed';await $('#dm-handoff-form').onsubmit({preventDefault(){}});
 assert.equal(requests[0][0],'/api/outreach-inbox/51/call-list');assert.equal(requests[0][1].agreed,true);assert.equal(requests[0][1].zone,'America/Chicago');assert.equal(requests[0][1].summary,'Friday call agreed');assert.equal(pushed,1);assert.equal($('#dm-handoff').open,false);
 render(rows,{key:'replies',open(){},pushed(){}});assert.equal(body().children[0].children[0].children[0].textContent,'Company 1');
 rows[0].last_message={direction:'outbound',text:'A very long sales pitch'};
 render(rows,{key:'replies',open(){},pushed(){}});body().children[0].children[5].children[1].onclick();assert.equal($('#dm-handoff-summary').value,'');
});
