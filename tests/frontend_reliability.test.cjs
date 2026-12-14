const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};
function dom(){
 const all=new Set(),ids=new Map(),documentHandlers={};
 class Element{
  constructor(tag='div'){this.tag=tag;this.children=[];this.dataset={};this.style={};this.hidden=false;this.disabled=false;this.inert=false;this.open=false;this.isConnected=true;this.scrollTop=0;this.scrollLeft=0;this.classList={toggle(){},remove(){}};all.add(this);}
  get value(){if(this.tag==='select'){const option=this.options.find(o=>o.value===this._value);return option?.value??(this._value===undefined?this.options[0]?.value||'':'');}return this._value||'';}
  set value(v){this._value=String(v??'');}
  get options(){return walk(this).filter(n=>n.tag==='option');}
  get selectedIndex(){return this._value===undefined?(this.options.length?0:-1):this.options.findIndex(o=>o.value===this._value);}
  append(...nodes){for(const node of nodes){node.parentElement=this;this.children.push(node);}}
  prepend(...nodes){for(const node of nodes)node.parentElement=this;this.children.unshift(...nodes);}
  replaceChildren(...nodes){this.children=[];if(this.tag==='select')this._value=undefined;this.append(...nodes);}
  after(...nodes){if(this.parentElement){const i=this.parentElement.children.indexOf(this);for(const n of nodes)n.parentElement=this.parentElement;this.parentElement.children.splice(i+1,0,...nodes);}}
  add(node){this.append(node);}
  setAttribute(k,v){this[k]=v;}
  getAttribute(k){return this[k]??null;}
  removeAttribute(k){delete this[k];}
  addEventListener(){}
  focus(){document.activeElement=this;}
  setSelectionRange(a,b){this.selectionStart=a;this.selectionEnd=b;}
  showModal(){this.open=true;}
  close(){this.open=false;}
  reset(){for(const node of walk(this)){if(node.tag==='input'||node.tag==='textarea'||node.tag==='select')node._value=undefined;}}
  querySelectorAll(selector){return walk(this).slice(1).filter(node=>matches(node,selector));}
  querySelector(selector){return this.querySelectorAll(selector)[0]||null;}
  closest(selector){let n=this.parentElement;while(n){if(matches(n,selector))return n;n=n.parentElement;}return null;}
  scrollIntoView(){}
  reportValidity(){return true;}
 }
 const walk=node=>[node,...(node.children||[]).flatMap(walk)];
 const matches=(n,selector)=>selector.split(',').some(raw=>{const s=raw.trim();if(s.startsWith('.'))return (n.className||'').split(' ').includes(s.slice(1));if(s.startsWith('#'))return n.id===s.slice(1);const data=s.match(/^\[data-(\w+)\]$/);if(data)return n.dataset[data[1]]!==undefined;const m=s.match(/^(\w+)(?:\[(\w+(?:-\w+)*)(?:=['"]?([^'"\]]+)['"]?)?\])?$/);if(!m||n.tag!==m[1])return false;if(!m[2])return true;const value=m[2]==='data-draft-key'?n.dataset.draftKey:n[m[2]];return m[3]===undefined?value!==undefined:String(value)===m[3];});
 const get=selector=>{if(selector.startsWith('#')){const id=selector.slice(1);for(const e of all)if(e.id===id)return e;if(!ids.has(id)){const e=new Element();e.id=id;ids.set(id,e);}return ids.get(id);}if(!ids.has(selector))ids.set(selector,new Element());return ids.get(selector);};
 const document={activeElement:null,hidden:false,querySelector:get,querySelectorAll:selector=>[...all].filter(n=>matches(n,selector)),getElementById:id=>get('#'+id),createElement:tag=>new Element(tag),createTextNode:text=>({textContent:text}),addEventListener:(name,fn)=>(documentHandlers[name]??=[]).push(fn),dispatchEvent(){}};
 class Option extends Element{constructor(text,value){super('option');this.textContent=text;this.value=value;}}
 // Model successful controls: an unmatched select has no selected option and is omitted.
 // Inert controls remain successful controls, unlike disabled controls.
 class FormData{
  constructor(form){this.items=walk(form).filter(n=>n.name&&!n.disabled&&['input','select','textarea'].includes(n.tag)&&!(n.type==='checkbox'&&!n.checked)&&!(n.tag==='select'&&n.selectedIndex<0)).map(n=>[n.name,n.value]);}
  *[Symbol.iterator](){yield* this.items;}
 }
 function makeForm(selector,definitions){const form=get(selector);form.tag='form';const fields={};for(const [name,options]of Object.entries(definitions)){const e=new Element(options?'select':'input');e.name=name;if(options)for(const value of options)e.append(new Option(value,value));fields[name]=e;form.append(e);}form.elements=new Proxy({namedItem:name=>fields[name]||walk(form).find(n=>n.name===name)||null},{get:(o,k)=>k in o?o[k]:fields[k]||walk(form).find(n=>n.name===k)});return {form,fields};}
 return {Element,Option,FormData,document,get,walk,makeForm,documentHandlers};
}
function crmHarness({hash='#prospects',leads=[]}={}){
 const d=dom(),events=[],handlers={},definitions={};for(const k of ['company','contact','phone','email','need','call_date','call_time','booking_phone','zoom_url','instagram','location','contact_account','last_contacted_date','note'])definitions[k]=null;
 Object.assign(definitions,{status:['New','Contacted','Call booked','Follow-up','Won','Lost'],stage:['Cold','Outreach','Prospect'],prospect_tier:['1','2'],call_zone:null,contact_method:['','Instagram DM','Facebook DM','Email','Website form']});
 const {form,fields}=d.makeForm('#lead-form',definitions),viewButtons=['open','new','due','closed'].map(view=>{const button=new d.Element('button');button.dataset.view=view;return button;});let currentHash=hash;const location={get hash(){return currentHash;},set hash(v){currentHash=v.startsWith('#')?v:'#'+v;}};
 const response=(data,ok=true)=>({ok,status:ok?200:400,text:async()=>JSON.stringify(data),json:async()=>data});
 const state={leads:structuredClone(leads),conversations:[],fetch:null,requests:[],confirmations:[],intervals:[]};
 const ctx={console,Intl,Date,URLSearchParams,Event:class{constructor(type){this.type=type;}},Option:d.Option,FormData:d.FormData,document:d.document,location,localStorage:{getItem:()=>null,setItem(){},removeItem(){}},setInterval:fn=>state.intervals.push(fn),setTimeout:()=>1,clearTimeout(){},confirm:text=>{state.confirmations.push(text);return true;},addEventListener:(name,fn)=>(handlers[name]??=[]).push(fn),OutreachList:require('../crm_static/outreach_list.js'),fetch:async(path,options={})=>{
 state.requests.push([path,options]);if(state.fetch){const handled=state.fetch(path,options);if(handled!==undefined)return await handled;}
 if(path==='/api/leads'||path.startsWith('/api/leads?view='))return response({leads:structuredClone(state.leads)});
 if(path==='/api/sales-close/appointments')return response({appointments:[]});
 if(path==='/api/outreach-inbox?compact=1')return response({conversations:structuredClone(state.conversations)});
 if(/^\/api\/leads\/\d+$/.test(path)&&!options.method)return response({lead:structuredClone(state.leads.find(l=>l.id===Number(path.split('/').pop())))});
 if(path.endsWith('/notes'))return response({notes:[]});
 throw Error('Unexpected request '+path);
 }};ctx.window=ctx;d.document.dispatchEvent=event=>events.push(event.type);vm.createContext(ctx);for(const file of ['lead_time.js','outreach_table.js','crm.js'])vm.runInContext(fs.readFileSync('crm_static/'+file,'utf8'),ctx);return {...d,ctx,fields,form,state,events,handlers,response,viewButtons};
}
const lead={id:1,revision:1,company:'California fixture',location:'Sacramento, CA',phone:'916-555-0100',email:'owner@example.test',status:'New',stage:'Prospect',need:'Initial notes',company_timezone:'America/Los_Angeles',lead_timezone:'',call_zone:null};
test('API errors handle HTML 502, invalid JSON and lost write responses without retrying',async()=>{
 const h=crmHarness();await tick();
 const cases=[{response:{ok:false,status:502,text:async()=>'<!doctype html>upstream failed'},method:'GET',pattern:/temporarily unavailable.*502.*refresh/i,uncertain:false},{response:{ok:false,status:502,text:async()=>'<!doctype html>upstream failed'},method:'POST',pattern:/may already be saved.*Refresh to check/,uncertain:true},{response:{ok:true,status:200,text:async()=>'{broken'},method:'POST',pattern:/unreadable response.*may already be saved/,uncertain:true},{error:Error('fetch failed'),method:'POST',pattern:/Could not reach.*may already be saved/,uncertain:true}];
 for(const c of cases){let attempts=0;h.state.fetch=()=>{attempts++;if(c.error)throw c.error;return c.response;};await assert.rejects(h.ctx.api('/fixture',{method:c.method}),e=>{assert.match(e.message,c.pattern);assert.equal(e.uncertain,c.uncertain);assert(!e.message.includes('<!doctype'));return true;});assert.equal(attempts,1);}
 h.state.fetch=()=>h.response({error:'These call notes changed in another session.'},false);await assert.rejects(h.ctx.api('/fixture',{method:'POST'}),e=>e.message==='These call notes changed in another session.'&&e.uncertain===false);
});
async function callingHarness(){
 const h=crmHarness({hash:'#calling',leads:[lead]});await tick();const storage=new Map(),timers=new Map();let timerId=0;
 h.ctx.localStorage={getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,String(v)),removeItem:k=>storage.delete(k)};
 h.ctx.setTimeout=fn=>{timers.set(++timerId,fn);return timerId;};h.ctx.clearTimeout=id=>timers.delete(id);
 h.ctx.BMTBusinessHours={describe:()=>({text:'Hours fixture',week:[],sourceUrl:''})};
 h.makeForm('#booking-form',{...Object.fromEntries(['date','time','zone','contact','email','phone','booking_project','booking_area','note','meeting_notes'].map(k=>[k,null])),host_id:[],booking_mode:['phone','zoom']});
 new h.Element('details').append(h.get('#booking-exact-date'));
 const outcomes=['Called','No answer','Not interested','Follow up'].map(outcome=>{const b=new h.Element('button');b.dataset.outcome=outcome;return b;});
 h.state.callLeads=[{...lead,call_notes:'',note_version:0,website:'https://example.test/'}];
 h.state.fetch=(p,o)=>{
  if(h.state.callFetch){const result=h.state.callFetch(p,o);if(result!==undefined)return result;}
  if(p.startsWith('/api/calling/cursor')){
   h.state.cursor??={revision:0,list_id:'',lead_id:null};
   if(o.method==='POST'){
    const next=JSON.parse(o.body);h.state.cursor={revision:h.state.cursor.revision+1,list_id:next.list_id,lead_id:next.lead_id};
   }else if(p.includes('?after=')&&Number(p.split('=').pop())===h.state.cursor.revision)return h.response({revision:h.state.cursor.revision,unchanged:true});
   return h.response({...h.state.cursor,completed_lead_ids:[],lead:structuredClone(h.state.callLeads.find(l=>l.id===h.state.cursor.lead_id)||null)});
  }
  if(p.includes('/booking-research?'))return h.response({job:null,report:null,material:{service:'',area:'',photo:null}});
  if(p==='/api/calling/counts')return h.response({today:1,total:10,booked:0,closes:0});
  if(p==='/api/calling/lists?summary=1')return h.response({lists:[{id:'fixture',name:'Fixture',scheduled:true,total:h.state.callLeads.length}]});
  if(p.startsWith('/api/booking/jobs'))return h.response({jobs:[]});
  if(p==='/api/calling/lists/fixture?booking=1')return h.response({leads:structuredClone(h.state.callLeads)});
  if(p==='/api/calling/leads/1/notes')return h.response({version:1});
 };
 for(const file of ['booking_research.js','calling.js'])vm.runInContext(fs.readFileSync('crm_static/'+file,'utf8'),h.ctx);await tick();await tick();
 return {...h,storage,timers,outcomes,notInterested:outcomes.find(b=>b.dataset.outcome==='Not interested')};
}
test('imported lists without scheduled flag remain selectable in the calling picker',async()=>{
 const h=await callingHarness();
 h.state.callFetch=(p,o)=>{
  if(p==='/api/calling/lists?summary=1')return h.response({lists:[{id:'fixture',name:'Fixture',scheduled:true},{id:'dec14',name:'December 14th leads'}]});
  if(p==='/api/calling/lists/dec14?booking=1')return h.response({leads:[{...lead,id:14,company:'December list company'}]});
 };
 await h.get('#refresh-calls').onclick();
 assert(h.get('#call-list').options.some(o=>o.value==='dec14'&&o.textContent==='December 14th leads'));
 h.get('#call-list').value='dec14';await h.get('#call-list').onchange();
 assert.equal(h.get('#call-company').textContent,'December list company');
});
test('calling card hides import research and retains it in the full profile',async()=>{
 const h=await callingHarness();const need='BATCH: Existing batch\nPHONE: Carrier lookup\nSOURCE TRADE: Fencing';
 h.state.callLeads[0].need=need;await h.get('#refresh-calls').onclick();
 assert.equal(h.get('#call-research').hidden,true);assert.equal(h.get('#call-research').textContent,'');
 const opened=[];h.ctx.openLead=row=>opened.push(row);await h.get('#call-details').onclick();
 assert.equal(opened[0].need,need);
});
test('failed note save keeps the draft and prevents the disposition and Next, without render retries',async()=>{
 const h=await callingHarness();let notes=0,outcomes=0;
 h.state.callFetch=(p,o)=>{if(p.endsWith('/notes')){notes++;return {ok:false,status:502,text:async()=>'<html>restarting</html>'};}if(p.endsWith('/outcome')){outcomes++;return h.response({ok:true});}};
 h.get('#call-note').value='cant understand';h.get('#call-note').oninput();await h.notInterested.onclick();
 assert.equal(outcomes,0);assert.equal(notes,1);assert.equal(h.get('#call-note').value,'cant understand');assert.equal(JSON.parse(h.storage.get('bmt-call-notes:1')).text,'cant understand');assert.match(h.get('#call-note-state').textContent,/draft kept/);assert.equal(h.timers.size,0,'render must not silently reschedule a failed note save');
 await h.get('#call-next').onclick();assert.equal(outcomes,0);assert.equal(h.get('#call-company').textContent,lead.company);assert.equal(h.get('#call-note').value,'cant understand');
});
test('confirmed disposition removes the previous card even if the next list request fails',async()=>{
 const h=await callingHarness();let outcomes=0,failRefresh=false;
 h.state.callFetch=(p,o)=>{if(p.endsWith('/outcome')){outcomes++;failRefresh=true;h.state.callLeads=[];return h.response({ok:true});}if(p==='/api/calling/lists/fixture?booking=1'&&failRefresh)return {ok:false,status:502,text:async()=>'<html>restarting</html>'};};
 h.get('#call-note').value='cant understand';h.get('#call-note').oninput();const start=h.state.requests.length;await h.notInterested.onclick();
 assert.equal(outcomes,1);assert.match(h.get('#call-error').textContent,/Call outcome saved.*Click Refresh/);assert.equal(h.get('#call-card').hidden,true);assert.equal(h.storage.get('bmt-last-call-outcome'),lead.id+':'+lead.revision);await h.notInterested.onclick();assert.equal(outcomes,1);
 assert(!h.state.requests.slice(start).some(([p])=>['/api/leads','/api/sales-close/appointments','/api/outreach-inbox?compact=1'].includes(p)),'finishing a call must not download the entire CRM');
 failRefresh=false;await h.get('#refresh-calls').onclick();assert.equal(h.get('#call-card').hidden,true);assert.equal(outcomes,1);
 h.ctx.location.hash='#prospects';h.ctx.showPage('prospects');await tick();assert(h.state.requests.slice(start).some(([p])=>(p==='/api/leads'||p.startsWith('/api/leads?view='))),'the next main CRM navigation refreshes the stale cache');
});
test('switching lists hides the old card until the new list is available',async()=>{
 const h=await callingHarness(),nextList=deferred();
 h.state.callFetch=p=>{
  if(p==='/api/calling/lists?summary=1')return h.response({lists:['fixture','other'].map(id=>({id,name:id,scheduled:true,total:1}))});
  if(p==='/api/calling/lists/other?booking=1')return nextList.promise;
 };
 h.get('#call-list').value='other';const switching=h.get('#call-list').onchange();await tick();
 assert.equal(h.get('#call-card').hidden,true);
 nextList.resolve(h.response({leads:[{...lead,id:2,company:'Second list contractor'}]}));await switching;
 assert.equal(h.get('#call-card').hidden,false);assert.equal(h.get('#call-company').textContent,'Second list contractor');
});
test('other CRM tabs follow a confirmed shared outcome without clearing the card while checking',async()=>{
 assert.doesNotMatch(fs.readFileSync('crm_templates/crm.html','utf8'),/<button data-outcome="Called">Mark as called<\/button>/);
 const h=await callingHarness();
 const response=deferred();h.state.callFetch=p=>p.startsWith('/api/calling/cursor')?response.promise:undefined;
 const start=h.state.requests.length,checking=h.handlers.storage[0]({key:'bmt-last-call-outcome',newValue:'1'});await tick();
 assert.equal(h.get('#call-card').hidden,false);
 response.resolve(h.response({revision:2,list_id:'fixture',lead_id:null,lead:null,completed_lead_ids:[1]}));await checking;
 assert.equal(h.get('#call-card').hidden,true);assert.equal(h.get('#call-empty').hidden,false);
 assert(!h.state.requests.slice(start).some(([p])=>p.includes('/lists')));
});
test('uncertain disposition response never reposts automatically or on a stale-card click',async()=>{
 const h=await callingHarness();let outcomes=0;
 h.state.callFetch=(p,o)=>{if(p.endsWith('/outcome')){outcomes++;return {ok:false,status:502,text:async()=>'<html>lost response</html>'};}};
 h.get('#call-note').value='Keep this note';h.get('#call-note').oninput();await h.notInterested.onclick();assert.equal(outcomes,1);assert.equal(h.notInterested.disabled,true);assert.match(h.get('#call-error').textContent,/may already be saved.*Click Refresh/);assert.equal(h.get('#call-note').value,'Keep this note');await h.notInterested.onclick();assert.equal(outcomes,1);
 await h.get('#refresh-calls').onclick();assert.equal(h.notInterested.disabled,false);assert.equal(outcomes,1,'reviewing server state is read-only');
});
test('Calling details and Called history open fresh records instead of the older main CRM cache',async()=>{
 const h=await callingHarness(),opened=[];h.ctx.openLead=row=>opened.push(structuredClone(row));
 h.state.callLeads=[{...h.state.callLeads[0],status:'Contacted',revision:2,call_notes:'Saved fresh notes'}];await h.get('#refresh-calls').onclick();h.get('#call-details').onclick();assert.equal(opened[0].status,'Contacted');assert.equal(opened[0].revision,2);assert.equal(opened[0].call_notes,'Saved fresh notes');
 const called={...h.state.callLeads[0],status:'Lost',revision:3,last_call_outcome:'Not interested',last_called_at:'2026-11-30T13:34:57Z'};
 h.state.callFetch=p=>{if(p.endsWith('/outcome')){h.state.callLeads=[];return h.response({ok:true});}if(p==='/api/calling/called')return h.response({leads:[called]});};await h.notInterested.onclick();assert.equal(h.state.leads[0].status,'New','the regression needs a genuinely older global cache');
 h.ctx.location.hash='#called';for(const handler of h.handlers.hashchange)await handler();const details=h.walk(h.get('#called-list')).find(n=>n.textContent==='View lead & history');assert(details);details.onclick();assert.equal(opened[1].status,'Lost');assert.equal(opened[1].revision,3);assert.equal(opened[1].call_notes,'Saved fresh notes');
});
test('Outreach polling and an older response do not render the hidden workspace during Calling',async()=>{
 const h=crmHarness({hash:'#outreach'});await tick();const old=h.get('#lead-list').querySelector('.outreach-table-wrap'),pending=deferred();h.state.fetch=p=>p==='/api/outreach-inbox?compact=1'?pending.promise:undefined;
 const refresh=h.ctx.refreshInbox();h.ctx.location.hash='#calling';h.ctx.showPage('prospects');const start=h.state.requests.length;for(const interval of h.state.intervals)interval();assert.equal(h.state.requests.length,start,'the old outreach pipeline value must not keep polling while Calling is visible');pending.resolve(h.response({conversations:[]}));await refresh;assert.equal(h.get('#lead-list').querySelector('.outreach-table-wrap'),old,'a late response must not redraw the hidden table');
});
test('Booked provides a direct Edit meeting action for the current appointment',async()=>{
 const h=await callingHarness(),opened=[];const booked={...lead,revision:4,status:'Call booked',call_date:'2026-12-05',call_time:'11:00',call_zone:'Eastern',call_start_utc:'2026-12-05T16:00:00Z',zoom_url:'https://zoom.us/j/123'};
 h.state.leads=[booked];h.ctx.openLead=row=>opened.push(structuredClone(row));await h.get('#refresh-booked').onclick();const edit=h.walk(h.get('#booked-list')).find(n=>n.textContent==='Edit meeting');assert(edit);edit.onclick();assert.equal(opened[0].id,booked.id);assert.equal(opened[0].revision,4);assert.equal(opened[0].call_time,'11:00');
});
test('new Active Prospect bookings use the connected phone form',async()=>{
 const h=crmHarness({leads:[lead]});await tick();let booking=null;
 h.ctx.BMTBooking={open:async(row,note,from)=>{booking={id:row.id,from};}};
 await h.ctx.openLead(lead);
 assert.equal(h.fields.status.options.find(option=>option.value==='Call booked').disabled,true);
 await h.get('#book-appointment').onclick();
 assert.deepEqual(booking,{id:lead.id,from:'prospects'});assert.equal(h.get('#editor').open,false);
 assert(!h.state.requests.some(([,o])=>o.method==='PATCH'));
});
test('meeting format controls availability, callback validation, posted mode and the result action',async()=>{
 const h=await callingHarness(),form=h.get('#booking-form'),field=n=>form.elements.namedItem(n);
 let connectivity={ready:true,zoom_ready:false,hosts:[{id:'michael',name:'Michael',email:'host@example.test'}],sender:'host@example.test'},posted;
 h.state.callFetch=(p,o)=>{
  if(p==='/api/booking/connections')return h.response(connectivity);
  if(p==='/api/leads/1/book'){posted=JSON.parse(o.body);return h.response({id:'new',lead_id:1,booking_mode:posted.booking_mode,state:'complete',host:'Michael',start:'2026-12-09T17:00:00Z',zone:'Central',zoom_url:'https://zoom.us/j/123',event_url:'https://calendar.google.com/event'});}
 };
 await h.ctx.BMTBooking.open(lead,'','prospects');
 assert.equal(field('booking_mode').value,'phone');assert.equal(field('phone').required,true);assert.equal(h.get('#create-booking').disabled,false);
 field('booking_mode').value='zoom';h.get('#booking-format').onchange();
 assert.equal(field('phone').disabled,true);assert.equal(h.get('#create-booking').disabled,true);
 await form.onsubmit({preventDefault(){}});assert.equal(posted,undefined);
 connectivity.zoom_ready=true;await h.ctx.BMTBooking.open(lead,'','prospects');assert.equal(field('booking_mode').value,'phone');
 field('booking_project').value='Patio covers';field('booking_mode').value='zoom';h.get('#booking-format').onchange();
 assert.equal(h.get('#create-booking').disabled,false);assert.equal(field('phone').required,false);
 await form.onsubmit({preventDefault(){}});
 assert.equal(posted.booking_mode,'zoom');assert.equal(posted.booking_project,'Patio covers');assert.equal(posted.phone,undefined);
 assert.equal(h.get('#booking-call').hidden,true);assert.equal(h.get('#booking-zoom').href,'https://zoom.us/j/123');assert.equal(h.get('#booking-result-title').textContent,'Zoom call booked');
});
test('booking research preserves the form and sends the displayed company photo as soon as it loads',async()=>{
 const h=await callingHarness(),form=h.get('#booking-form'),field=n=>form.elements.namedItem(n);
 const pending=deferred(),photo={id:'walkway',caption:'A finished concrete walkway',url:'/api/fixture/walkway.jpg'};
 const running={job:{state:'running',phase:'Checking company sources'},worker_online:true};
 let queried=false,posted;
 h.state.callFetch=(path,options)=>{
  if(path==='/api/booking/connections')return h.response({ready:true,hosts:[],sender:'host@example.test'});
  if(path.includes('/booking-research?')){
   if(options.method==='POST'){queried=true;return pending.promise;}
   if(queried)return h.response({...running,material:{service:'Walkways',area:'Miami',photo}});
  }
  if(path==='/api/leads/1/book'){posted=JSON.parse(options.body);return h.response({state:'complete',booking_mode:'phone'});}
 };
 await h.ctx.BMTBooking.open(lead,'initial notes','prospects');await tick();
 assert.equal(queried,false);
 const gathering=h.get('#gather-booking-information').onclick();
 field('contact').value='Beth';field('meeting_notes').value='Discuss driveway capacity';field('note').value='Ask for Beth';
 assert.equal(h.get('#create-booking').disabled,true);
 await form.onsubmit({preventDefault(){}});assert.equal(posted,undefined);
 pending.resolve(h.response({...running,material:{service:'',area:'',photo:null}}));await gathering;
 assert.equal(h.get('#gather-booking-information').disabled,true);
 await [...h.timers.values()].at(-1)();await tick();
 const img=h.get('#booking-photo-image').children[0];assert.equal(img.src,photo.url);
 assert.equal(h.get('#booking-photo-ready').hidden,true);assert.equal(h.get('#create-booking').disabled,true);
 img.onload();assert.equal(h.get('#booking-photo-ready').hidden,false);
 assert.equal(h.get('#create-booking').disabled,false);assert.equal(h.get('#booking-ad-details').textContent,'Walkways · Miami');
 await form.onsubmit({preventDefault(){}});
 assert.equal(posted.booking_photo_id,'walkway');assert.equal(posted.contact,'Beth');
 assert.equal(posted.meeting_notes,'Discuss driveway capacity');assert.equal(posted.note,'Ask for Beth');
});
test('unverified company zone waits for research and preserves the entered appointment when the zone resolves',async()=>{
 const h=await callingHarness(),form=h.get('#booking-form'),field=name=>form.elements.namedItem(name);
 let companyZone='';
 h.state.callFetch=path=>{
  if(path==='/api/booking/connections')return h.response({ready:true,hosts:[],sender:'host@example.test'});
  if(path.includes('/booking-research?'))return h.response({company_timezone:companyZone,material:{},report:null,job:null});
 };
 await h.ctx.BMTBooking.open({...lead,company_timezone:'',call_zone:'Eastern'},'','prospects');await tick();
 assert.equal(field('zone').value,'');assert.equal(h.get('#booking-sliders').hidden,true);
 assert.equal(h.get('#create-booking').disabled,true);assert.match(h.get('#booking-zone-summary').textContent,/unverified/i);
 companyZone='America/Chicago';await h.get('#gather-booking-information').onclick();
 assert.equal(field('zone').value,'Central');assert.equal(h.get('#booking-sliders').hidden,false);
 h.get('#booking-day-slider').value='2';h.get('#booking-day-slider').oninput();h.get('#booking-time-slider').value='780';h.get('#booking-time-slider').oninput();
 const intendedDate=field('date').value;
 companyZone='America/New_York';await h.get('#gather-booking-information').onclick();
 assert.equal(field('zone').value,'Eastern');assert.equal(field('time').value,'13:00');assert.equal(field('date').value,intendedDate);
 assert.equal(h.get('#create-booking').disabled,false);
});
test('changed project discards the old photo and a completed search without a match allows a text-only booking',async()=>{
 const h=await callingHarness(),form=h.get('#booking-form'),project=form.elements.namedItem('booking_project');
 const oldPhoto={id:'floor',caption:'Warehouse floor',url:'/api/fixture/floor.jpg'};
 const saved={job:{state:'complete'},report:{},worker_online:true};
 h.state.callFetch=(path)=>{
  if(path==='/api/booking/connections')return h.response({ready:true,hosts:[],sender:'host@example.test'});
  if(path.includes('/booking-research?'))return h.response({...saved,material:{service:project.value,area:'Miami',photo:project.value?null:oldPhoto}});
 };
 await h.ctx.BMTBooking.open(lead,'','prospects');await tick();
 const oldImg=h.get('#booking-photo-image').children[0];oldImg.onload();assert.equal(h.get('#booking-photo-ready').hidden,false);
 project.value='Patio';form.oninput({target:project});oldImg.onload();assert.equal(h.get('#booking-photo-ready').hidden,true);
 assert.equal(h.get('#create-booking').disabled,true);await [...h.timers.values()].at(-1)();await tick();
 assert.equal(h.get('#create-booking').disabled,false);assert.match(h.get('#create-booking').textContent,/without a project photo/);
 assert.equal(h.get('#booking-ad-photo').hidden,true);assert.match(h.get('#booking-photo-status').textContent,/No matching project photo/);
});
test('Booked dials the scheduled callback with its extension while legacy meetings retain Zoom',async()=>{
 const h=await callingHarness();
 const common={...lead,status:'Call booked',call_date:'2026-12-15',call_time:'10:00',call_zone:'Central',call_start_utc:'2026-12-15T16:00:00Z'};
 const phone={...common,booking_mode:'phone',booking_phone:'+1 (512) 555-0102 ext. 91'};
 h.state.leads=[phone,{...common,id:2,zoom_url:'https://zoom.us/j/123'}];await h.get('#refresh-booked').onclick();
 const links=h.walk(h.get('#booked-list')).filter(n=>n.tag==='a').map(n=>n.href);
 assert(links.includes('tel:+15125550102;ext=91'));assert(links.includes('https://zoom.us/j/123'));
 await h.ctx.openLead(phone);assert.equal(h.fields.booking_phone.value,phone.booking_phone);assert.equal(h.fields.booking_phone.disabled,false);assert.equal(h.fields.zoom_url.disabled,true);
});
test('Active prospects keep both tiers, filter independently, and leave scheduled meetings in Booked',async()=>{
 const h=crmHarness({leads:[{...lead,id:1,company:'Nurture company',prospect_tier:2},{...lead,id:2,company:'Ready company',prospect_tier:1,meeting_followup_reason:'reschedule_pending'},{...lead,id:3,company:'Scheduled company',status:'Call booked'},{...lead,id:4,company:'Won company',status:'Won'}]});await tick();
 const text=n=>(n.textContent||'')+(n.children||[]).map(text).join(' '),root=h.get('#lead-list');
 assert.match(text(root),/Ready company/);assert.match(text(root),/Nurture company/);assert(!text(root).includes('Scheduled company'));assert(!text(root).includes('Won company'));assert.match(text(root),/Awaiting a new meeting time/);assert.equal(h.get('#prospect-tier-1').textContent,'Tier 1 · Ready to book (1)');assert.equal(h.get('#prospect-tier-2').textContent,'Tier 2 · Nurture (1)');
 h.get('#prospect-tier-1').onclick();assert.match(text(root),/Ready company/);assert(!text(root).includes('Nurture company'));h.get('#prospect-tier-2').onclick();assert.match(text(root),/Nurture company/);assert(!text(root).includes('Ready company'));
 h.viewButtons.find(b=>b.dataset.view==='closed').onclick();assert.match(text(root),/Won company/);assert.equal(h.get('#prospect-tiers').hidden,true);
});
test('prospect cards show a compact brief, open the full note and complete only the reminder',async()=>{
 const latest={id:10,text:'call back in a few weeks to book a meeting - big storm coming in and he needs to prepare',author:'Michael',created_at:'2026-12-03T17:13:17Z'},original={...lead,status:'Follow-up',follow_up:'2000-01-01',prospect_tier:1,latest_note:latest};
 const h=crmHarness({leads:[original]});await tick();const root=h.get('#lead-list'),text=n=>(n.textContent||'')+(n.children||[]).map(text).join(' ');
 assert.equal(root.querySelector('.prospect-note-preview').textContent,'Callback in a few weeks to book a meeting.');assert(!text(root).includes('big storm'));assert.equal(root.querySelector('.prospect-note-meta'),null);assert(!text(root).includes('Latest saved note'));
 h.state.fetch=path=>path==='/api/leads/1/notes'?h.response({notes:[latest]}):undefined;await root.querySelector('.prospect-open').onclick();assert.match(text(h.get('#history')),/big storm coming in/);h.ctx.closeEditor();
 const saved={...original,status:'Contacted',follow_up:null,revision:2,follow_up_completed_at:'2026-12-03T17:20:00Z'},pending=deferred();let writes=0;
 h.state.fetch=(path,options)=>{if(path.endsWith('/followup-complete')){writes++;assert.deepEqual(JSON.parse(options.body),{revision:1});return pending.promise;}};
 const button=root.querySelector('.prospect-followup-done'),request=button.onclick();assert.equal(root.querySelector('.prospect-followup-done').disabled,true);await button.onclick();assert.equal(writes,1);
 pending.resolve(h.response({ok:true,lead:saved}));await request;
 assert.equal(root.querySelector('.prospect-note-preview').textContent,'Callback in a few weeks to book a meeting.');assert(!text(root).includes('Follow up today'));assert.equal(root.querySelector('.prospect-followup-done'),null);assert.match(text(root),/Tier 1/);
});
test('a saved note appears immediately even if a secondary refresh is unavailable',async()=>{
 const h=crmHarness({leads:[{...lead,latest_note:{id:1,text:'Old update',author:'Michael',created_at:'2026-12-01T12:00:00Z'}}]});await tick();await h.ctx.openLead(h.state.leads[0]);h.fields.note.value='Most recent call: reschedule in a few weeks.';
 h.state.fetch=(path,options)=>{if(path==='/api/leads/1'&&options.method==='PATCH'){const updated={...h.state.leads[0],revision:2,latest_note:{id:2,text:JSON.parse(options.body).note,author:'Michael',created_at:'2026-12-03T17:13:17Z'}};h.state.leads=[updated];return h.response({ok:true,rescheduled:false,lead:updated});}if(path==='/api/leads?view=prospects')return {ok:false,status:503,text:async()=>'<html>unavailable</html>'};};
 await h.form.onsubmit({preventDefault(){}});assert.equal(h.get('#editor').open,false);assert.equal(h.get('#lead-list').querySelector('.prospect-note-preview').textContent,'Most recent call: reschedule in a few weeks.');assert.equal(h.get('#error').hidden,false);
});
test('uncertain follow-up completion requires a read before another write',async()=>{
 const note={id:3,text:'Actual latest note',author:'Michael',created_at:'2026-12-03T17:13:17Z'},original={...lead,status:'Follow-up',follow_up:'2000-01-01',latest_note:note},h=crmHarness({leads:[original]});await tick();let writes=0;
 h.state.fetch=(path,options)=>{if(path.endsWith('/followup-complete')){writes++;h.state.leads=[{...original,status:'Contacted',follow_up:null,revision:2,follow_up_completed_at:'2026-12-03T17:20:00Z'}];return {ok:false,status:502,text:async()=>'<html>response lost</html>'};}};
 const root=h.get('#lead-list'),old=root.querySelector('.prospect-followup-done');await old.onclick();assert.equal(root.querySelector('.prospect-followup-done').disabled,true);await old.onclick();assert.equal(writes,1);
 const refresh=h.walk(root).find(n=>n.textContent==='Refresh prospect');assert(refresh);await refresh.onclick();assert.equal(writes,1);assert.equal(root.querySelector('.prospect-followup-done'),null);assert.equal(root.querySelector('.prospect-note-preview').textContent,'Actual latest note.');
});
test('changing a prospect tier saves an integer and retains the lead',async()=>{
 const h=crmHarness({leads:[{...lead,prospect_tier:2}]});await tick();await h.ctx.openLead(h.state.leads[0]);h.fields.prospect_tier.value='1';let posted;
 h.state.fetch=(p,o)=>{if(o.method==='PATCH'){posted=JSON.parse(o.body);h.state.leads[0]={...h.state.leads[0],...posted,revision:2};return h.response({ok:true});}};
 await h.form.onsubmit({preventDefault(){}});assert.equal(posted.prospect_tier,1);assert.equal(h.state.leads.length,1);await h.ctx.openLead(h.state.leads[0]);assert.equal(h.fields.prospect_tier.value,'1');
});
test('Booked meeting return actions preserve the other booking and send no customer email',async()=>{
 for(const [label,reason,tier]of[['Needs reschedule','reschedule_pending',1],['No-show','no_show',2]]){
  const h=await callingHarness();const booked={...lead,company:'Returned excavation',status:'Call booked',call_start_utc:'2026-12-03T15:00:00Z',zoom_url:'https://zoom.us/j/123'};const fernando={...booked,id:2,company:'Fernando Saturday',call_start_utc:'2026-12-05T16:00:00Z'};h.state.leads=[booked,fernando];await h.get('#refresh-booked').onclick();let posted;
  h.state.callFetch=(p,o)=>{if(p==='/api/leads/1/meeting-followup'){posted=JSON.parse(o.body);h.state.leads[0]={...booked,status:'Follow-up',prospect_tier:tier,meeting_followup_reason:reason,follow_up:posted.follow_up,revision:2};return h.response({ok:true,lead:h.state.leads[0]});}};
  const action=h.walk(h.get('#booked-list')).find(n=>n.textContent===label);assert(action);await action.onclick();assert.equal(posted.reason,reason);assert.equal(posted.prospect_tier,tier);assert.equal(posted.follow_up,undefined);assert.equal(h.state.leads[0].zoom_url,booked.zoom_url);assert.equal(h.state.leads[1].status,'Call booked');assert.equal(h.ctx.location.hash,'#prospects');assert(!h.state.requests.some(([p,o])=>p.includes('appointment-email')&&o.method==='POST'));
  h.state.leads[0]={...booked,revision:3};await h.get('#refresh-booked').onclick();await h.walk(h.get('#booked-list')).find(n=>n.textContent===label).onclick();assert.equal(posted.revision,3,'a rebooked meeting can return to follow-up again in the same session');
 }
});
test('ordinary lead save preserves absent zone, omits unmatched legacy select, and locks inputs while pending',async()=>{
 const h=crmHarness({leads:[lead]});await tick();await h.ctx.openLead({...lead,contact_method:'Website contact form'});assert.equal(h.fields.call_zone.value,'');assert.equal(h.fields.contact_method.value,'');h.fields.need.value='New research';const pending=deferred();let posted;
 h.state.fetch=(p,o)=>{if(o.method==='PATCH'){posted=JSON.parse(o.body);return pending.promise;}};
 const save=h.form.onsubmit({preventDefault(){}});await tick();assert.equal(h.form.inert,true);assert(!('call_zone'in posted));assert(!('contact_method'in posted));assert.equal(h.ctx.BMTLeadTime.zoneFor(lead),'America/Los_Angeles');
 pending.resolve(h.response({ok:true}));await save;assert.equal(h.form.inert,false);assert.equal(h.get('#editor').open,false);
});
test('rescheduling waits for the saved meeting before opening its fresh email preview',async()=>{
 const booked={...lead,status:'Call booked',call_date:'2026-12-03',call_time:'09:00',call_zone:'Eastern',call_start_utc:'2026-12-03T14:00:00Z',zoom_url:'https://zoom.us/j/123'};
 const h=crmHarness({leads:[booked]});await tick();await h.ctx.openLead(booked);h.fields.call_date.value='2026-12-05';h.fields.call_time.value='11:00';const pending=deferred();let previews=0,emailsSent=0;
 h.state.fetch=(p,o)=>{if(o.method==='PATCH')return pending.promise;if(o.method==='POST')emailsSent++;if(p.endsWith('/appointment-email')){previews++;return h.response({to:booked.email,subject:'Dec 5 at 11:00 AM Eastern',body:'Saturday, December 5, 2026 at 11:00 AM',version:2,send_states:{}});}};
 const save=h.form.onsubmit({preventDefault(){}});await tick();assert.equal(h.get('#save').textContent,'Saving appointment…');assert.equal(h.form.inert,true);assert.equal(previews,0);assert.equal(h.get('#editor').open,true);
 h.state.leads=[{...booked,call_date:'2026-12-05',call_time:'11:00',call_start_utc:'2026-12-05T16:00:00Z',revision:2}];pending.resolve(h.response({ok:true,rescheduled:true}));await save;
 assert.equal(h.get('#editor').open,false);assert.equal(h.get('#email-dialog').open,true);assert.match(h.get('#email-body').textContent,/December 5.*11:00 AM/);assert.equal(previews,1);assert.equal(emailsSent,0,'saving must leave BMT confirmation sending to the reviewed email action');
});
test('failed reschedule preserves its appointment fields and save action without opening email',async()=>{
 const booked={...lead,status:'Call booked',call_date:'2026-12-03',call_time:'09:00',call_zone:'Eastern',call_start_utc:'2026-12-03T14:00:00Z',zoom_url:'https://zoom.us/j/123'};
 const h=crmHarness({leads:[booked]});await tick();await h.ctx.openLead(booked);h.fields.call_date.value='2026-12-05';h.fields.call_time.value='11:00';h.state.fetch=(p,o)=>o.method==='PATCH'?h.response({error:'Appointment could not be saved. Please try again.'},false):undefined;
 await h.form.onsubmit({preventDefault(){}});assert.equal(h.get('#editor').open,true);assert.equal(h.fields.call_date.value,'2026-12-05');assert.equal(h.fields.call_time.value,'11:00');assert.equal(h.get('#save').textContent,'Save appointment');assert.equal(h.get('#save').disabled,false);assert.equal(h.form.inert,false);assert.equal(h.get('#email-dialog').open,false);assert.match(h.get('#form-error').textContent,/Appointment could not be saved/);
});
test('outreach parent render preserves the helper scroll wrapper state',async()=>{
 const h=crmHarness();await tick();h.state.conversations=[{...lead,stage:'Outreach',new_reply:true,has_human_reply:true,conversation_state:'Needs reply'}];h.ctx.location.hash='#outreach';h.ctx.showPage('outreach');await tick();const root=h.get('#lead-list'),old=root.querySelector('.outreach-table-wrap');assert(old);old.scrollTop=220;old.scrollLeft=180;h.ctx.render();const next=root.querySelector('.outreach-table-wrap');assert.equal(next.scrollTop,220);assert.equal(next.scrollLeft,180);
});
test('main refresh discards an older response and normal nav emits one open event',async()=>{
 const h=crmHarness({leads:[lead]});await tick();const pending=[];h.state.fetch=p=>(p==='/api/leads'||p.startsWith('/api/leads?view='))?new Promise(resolve=>pending.push(resolve)):undefined;
 const a=h.ctx.load(),b=h.ctx.load();pending[1](h.response({leads:[{...lead,company:'Newest company',revision:2}]}));await b;pending[0](h.response({leads:[lead]}));await a;const text=n=>(n.textContent||'')+(n.children||[]).map(text).join('');assert.match(text(h.get('#lead-list')),/Newest company/);
 h.events.length=0;h.get('#nav-stats').onclick();assert.equal(h.events.length,0);for(const fn of h.handlers.hashchange)await fn();assert.equal(h.events.filter(x=>x==='crm-stats-open').length,1);
});
test('reading a compact conversation updates its cached unread badge immediately',async()=>{
 const h=crmHarness();await tick();const row={...lead,stage:'Outreach',new_reply:true,has_human_reply:true,conversation_state:'Needs reply',inbound_sequence:3};h.state.conversations=[row];h.ctx.location.hash='#outreach';h.ctx.showPage('outreach');await tick();h.state.fetch=(p,o)=>p==='/api/outreach-inbox/1'?h.response({conversation:{...row,conversation:[]}}):p.endsWith('/read')?h.response({ok:true}):undefined;await h.ctx.openLead(row);assert.equal(h.get('#summary').textContent.startsWith('0 new replies'),true);
});
test('Active prospect follow-ups stay in their own pipeline and retain the selected tier',async()=>{
 const h=crmHarness({leads:[{...lead,company:'Undated interested',status:'Follow-up',prospect_tier:1},{...lead,id:2,company:'Overdue interested',follow_up:'2000-01-01',prospect_tier:1},{...lead,id:3,company:'Future interested',follow_up:'2099-01-01',prospect_tier:1},{...lead,id:4,company:'Cold callback',stage:'Cold',status:'Follow-up'},{...lead,id:5,company:'Test callback',is_test:1,status:'Follow-up',prospect_tier:1},{...lead,id:6,company:'Booked callback',status:'Call booked',follow_up:'2000-01-01',prospect_tier:1},{...lead,id:7,company:'Nurture interested',status:'Follow-up',prospect_tier:2}]});await tick();
 const text=n=>(n.textContent||'')+(n.children||[]).map(text).join(' '),root=h.get('#lead-list');
 assert.match(h.get('#summary').textContent,/4 to follow up/);h.get('#prospect-tier-1').onclick();h.viewButtons.find(b=>b.dataset.view==='due').onclick();
 assert.equal(h.ctx.location.hash,'#prospects');assert.match(text(root),/Undated interested/);assert.match(text(root),/Overdue interested/);
 assert.match(text(root),/Future interested/);assert(!text(root).includes('2099-01-01'));assert(!text(root).includes('overdue'));
 for(const excluded of ['Cold callback','Test callback','Booked callback','Nurture interested'])assert(!text(root).includes(excluded),excluded+' must not appear');
 assert.equal(h.get('#prospect-tiers').hidden,false);h.get('#prospect-tier-2').onclick();assert.match(text(root),/Nurture interested/);assert(!text(root).includes('Undated interested'));assert(!text(root).includes('Overdue interested'));
 assert(!h.state.requests.some(([path])=>path==='/api/followups'),'the active filter must not load the callback queue');
});
test('Follow up records the call directly without a date prompt',async()=>{
 const h=await callingHarness();let posted;h.state.callFetch=(path,options)=>{if(path.endsWith('/outcome')){posted=JSON.parse(options.body);h.state.callLeads=[];return h.response({ok:true});}};
 h.get('#call-note').value='Owner asked for another call';h.get('#call-note').oninput();await h.get('#call-followup-button').onclick();assert.equal(posted.outcome,'Follow up');assert.equal(posted.note,'Owner asked for another call');assert.equal(posted.follow_up,undefined);assert.equal(h.get('#call-card').hidden,true);
});
test('saving a legacy dated callback preserves its pending status without submitting a date',async()=>{
 const original={...lead,status:'Contacted',follow_up:'2099-01-01'},h=crmHarness({leads:[original]});await tick();await h.ctx.openLead(original);assert.equal(h.fields.status.value,'Follow-up');let posted;
 h.state.fetch=(path,options)=>{if(path==='/api/leads/1'&&options.method==='PATCH'){posted=JSON.parse(options.body);h.state.leads=[{...original,status:posted.status,follow_up:null,revision:2}];return h.response({ok:true,lead:h.state.leads[0]});}};
 await h.form.onsubmit({preventDefault(){}});assert.equal(posted.status,'Follow-up');assert.equal(posted.follow_up,undefined);assert(h.get('#lead-list').querySelector('.prospect-followup-done'));
});
test('adding a callback defaults to Calling while editing an active prospect preserves its stage',async()=>{
 const h=crmHarness({hash:'#followups',leads:[lead]});await tick();await h.ctx.openLead();assert.equal(h.fields.stage.value,'Cold');await h.ctx.openLead(lead);assert.equal(h.fields.stage.value,'Prospect');
});
test('a newly saved email prospect is revealed in All with incompatible filters cleared',async()=>{
 const h=crmHarness();await tick();h.ctx.location.hash='#outreach';h.ctx.showPage('outreach');await tick();h.get('#search').value='Old search';h.get('#outreach-platform').value='Facebook DM';h.get('#outreach-status').value='Contacted';
 h.state.fetch=(p,o)=>{if((p==='/api/leads'||p.startsWith('/api/leads?view='))&&o.method==='POST'){const data=JSON.parse(o.body),created={...lead,...data,id:2,stage:'Outreach'};h.state.leads.push(created);h.state.conversations.push({...created,conversation_state:'Date not recorded',new_reply:false});return h.response({id:2});}};
 await h.ctx.openLead();h.fields.company.value='New email prospect';h.fields.phone.value='916-555-0101';h.fields.email.value='new@example.test';await h.form.onsubmit({preventDefault(){}});assert.equal(h.get('#search').value,'');assert.equal(h.get('#outreach-platform').value,'');assert.equal(h.get('#outreach-status').value,'');const text=n=>(n.textContent||'')+(n.children||[]).map(text).join('');assert.match(text(h.get('#lead-list')),/New email prospect/);assert.equal(h.get('#outreach-freshness').textContent,'Added New email prospect to Outreach.');
});
test('saving during an older inbox request awaits a queued fresh read before completing',async()=>{
 const h=crmHarness();await tick();h.ctx.location.hash='#outreach';h.ctx.showPage('outreach');await tick();const reads=[];let created;
 h.state.fetch=(p,o)=>{if(p==='/api/outreach-inbox?compact=1'){const next=deferred();reads.push(next);return next.promise;}if((p==='/api/leads'||p.startsWith('/api/leads?view='))&&o.method==='POST'){created={...lead,...JSON.parse(o.body),id:2,stage:'Outreach',conversation_state:'Date not recorded',new_reply:false};h.state.leads.push(created);return h.response({id:2});}};
 const old=h.ctx.refreshInbox();await h.ctx.openLead();h.fields.company.value='Saved after old request';h.fields.phone.value='916-555-0101';h.fields.email.value='new@example.test';let finished=false;const save=h.form.onsubmit({preventDefault(){}}).then(()=>{finished=true;});await tick();assert.equal(reads.length,1);assert.equal(finished,false);reads[0].resolve(h.response({conversations:[]}));await tick();assert.equal(reads.length,2);assert.equal(finished,false);assert.equal(h.form.inert,true);h.ctx.refreshInbox();await tick();assert.equal(reads.length,2,'ordinary polling shares the in-flight read without queuing more work');reads[1].resolve(h.response({conversations:[created]}));await save;await old;assert.equal(finished,true);assert.equal(h.form.inert,false);const text=n=>(n.textContent||'')+(n.children||[]).map(text).join('');assert.match(text(h.get('#lead-list')),/Saved after old request/);
});
test('email retry sends review evidence only after the operator confirms Sent mail',async()=>{
 const h=crmHarness({leads:[lead]});await tick();let posted=null;h.state.fetch=(p,o)=>{if(p.endsWith('/appointment-email')){if(o.method==='POST'){posted=JSON.parse(o.body);return h.response({ok:true});}return h.response({to:lead.email,subject:'Fixture',body:'Fixture',version:1,send_states:{confirmation:'failed'}});}};await h.ctx.openEmail(lead);h.ctx.confirm=()=>false;await h.get('#send-email').onclick();assert.equal(posted,null);h.ctx.confirm=()=>true;await h.get('#send-email').onclick();assert.equal(posted.reviewed_sent_mail,true);assert.equal(posted.retry,true);
});
test('sending email attempts cannot be retried or corrected from the dialog',async()=>{
 const h=crmHarness({leads:[lead]});await tick();let mutations=0;h.state.fetch=(p,o)=>{if(o.method==='POST'){mutations++;return h.response({ok:true});}if(p.endsWith('/appointment-email'))return h.response({to:lead.email,subject:'Fixture',body:'Fixture',version:1,send_states:{confirmation:'sending'}});};await h.ctx.openEmail(lead);assert.equal(h.get('#send-email').disabled,true);assert.equal(h.get('#correct-booking-email').disabled,true);await h.get('#send-email').onclick();await h.get('#correct-booking-email').onclick();assert.equal(mutations,0);
});
test('delivery review requires explicit proof and sends the selected version, kind and result',async()=>{
 const h=crmHarness({leads:[lead]});await tick();let reviewed=null;h.ctx.prompt=()=>null;h.state.fetch=(p,o)=>{if(p.endsWith('/appointment-email/review')){reviewed=JSON.parse(o.body);return h.response({ok:true});}if(p.endsWith('/appointment-email'))return h.response({to:lead.email,subject:'Fixture',body:'Fixture',version:7,send_states:{reminder:'failed'},can_review_delivery:{reminder:true}});};await h.ctx.openEmail(lead);assert.equal(h.get('#email-delivery-review').hidden,false);await h.get('#review-email-sent').onclick();assert.equal(reviewed,null);h.ctx.prompt=()=> 'Checked recipient, matching subject and sent date';await h.get('#review-email-sent').onclick();assert.equal(reviewed.version,7);assert.equal(reviewed.kind,'reminder');assert.equal(reviewed.delivered,true);assert.match(reviewed.proof,/matching subject/);await h.get('#review-email-missing').onclick();assert.equal(reviewed.delivered,false);
});
test('a failed recipient correction reloads its version and requires explicit review before retry',async()=>{
 const h=crmHarness({leads:[lead]});await tick();let version=1,failed=false;const posts=[];h.state.fetch=(p,o)=>{if(p.endsWith('/appointment-email')&&o.method!=='POST')return h.response({to:h.state.leads[0].email,subject:'Fixture',body:'Fixture',version,send_states:failed?{confirmation:'failed'}:{}});if(p.endsWith('/booking-email')){const payload=JSON.parse(o.body);posts.push(payload);if(!failed){h.state.leads[0].email=payload.email;version=2;failed=true;throw Error('Delivery failed');}return h.response({ok:true});}};await h.ctx.openEmail(lead);h.get('#booking-correct-email').value='corrected@example.test';await h.get('#correct-booking-email').onclick();assert.equal(posts[0].reviewed_sent_mail,false);h.ctx.confirm=()=>false;await h.get('#correct-booking-email').onclick();assert.equal(posts.length,1);h.ctx.confirm=()=>true;await h.get('#correct-booking-email').onclick();assert.equal(posts[1].reviewed_sent_mail,true);assert.equal(posts[1].version,2);
});
test('unfinished bookings have an explicit review action in the lead editor',async()=>{
 const h=crmHarness({leads:[lead]});await tick();let reviewed;h.ctx.BMTBooking={pending:async()=>({id:'job',state:'failed'}),review:async(...args)=>{reviewed=args;}};await h.ctx.openLead(lead);await tick();assert.equal(h.get('#review-lead-booking').hidden,false);await h.get('#review-lead-booking').onclick();assert.equal(reviewed[0].id,lead.id);assert.equal(reviewed[1],'prospects');assert.equal(h.get('#editor').open,false);
});
test('presentation save retains later changes and saves them on a second request',async()=>{
 const d=dom(),root=new d.Element(),posts=[],pending=[];const initial={revision:0,photos:[],settings:{job_low:1000,job_high:2000,basis:'illustrative'}};
 const ctx={document:d.document,window:{},CustomEvent:class{constructor(type,options){this.type=type;this.detail=options.detail;}},Option:d.Option,api:async(p,o)=>{if(!o)return structuredClone(initial);posts.push(JSON.parse(o.body));const next=deferred();pending.push(next);return next.promise;}};vm.runInNewContext(fs.readFileSync('crm_static/presentation.js','utf8'),ctx);const editor=ctx.window.BMTPresentation.attach(root,1,{examples:true});await tick();const inputs=d.walk(root).filter(n=>n.type==='number'),form=d.walk(root).find(n=>n.tag==='form');inputs[0].value='3000';inputs[0].oninput();const first=editor.save();await tick();assert.equal(form.inert,true);inputs[0].value='9000';inputs[0].oninput();pending[0].resolve({...initial,revision:1});assert.equal(await first,false);assert.equal(form.inert,false);const second=editor.save();await tick();assert.equal(posts[1].settings.job_low,9000);pending[1].resolve({...initial,revision:2});assert.equal(await second,true);
});
function customerHarness(){
 const d=dom(),fieldNames=['contract_url','invoice_url','payment_url','payment_reference','payment_plan','paid_at','notes','results_from','results_to','ad_spend','qualified_leads','quotes_sent','jobs_won','job_revenue'];const defs=Object.fromEntries(fieldNames.map(k=>[k,null])),profile=d.makeForm('#customer-profile-form',defs),upload=d.makeForm('#customer-document-form',{kind:['Contract','Invoice','Other'],file:null});const actions=d.get('#customer-actions');actions.append(d.get('#customer-open-onboarding'));const fixtures={1:{lead:{id:1,company:'Company A'},revision:0,data:{notes:'A notes'},contract_status:'Awaiting signature',results_history:[{id:1,data:{results_from:'2030-01-01',results_to:'2030-01-31',qualified_leads:'0'},profile_revision:1,created_at:'2030-02-01T12:00:00Z'}],documents:[],calls:0},2:{lead:{id:2,company:'Company B'},revision:0,data:{notes:'B notes'},documents:[],calls:0}};const state={api:null,continued:null,fetch:null},ctx={document:d.document,window:{addEventListener(){},BMTSalesCall:{open:async id=>{state.continued=id;return true;}}},$:d.get,el:(tag,cls,text)=>{const e=new d.Element(tag);e.className=cls;e.textContent=text;return e;},confirm:()=>true,FormData:d.FormData,fetch:async(...args)=>state.fetch(...args),api:async(p,o)=>{if(state.api){const r=state.api(p,o);if(r!==undefined)return await r;}if(p==='/api/sales-call/questions')return {common:[],specific:{},follow_up:[]};if(p==='/api/onboarding/fields')return {fields:[]};return structuredClone(fixtures[Number(p.split('/').pop())]);}};vm.runInNewContext(fs.readFileSync('crm_static/customers.js','utf8'),ctx);return {...d,...profile,upload,ctx,state,fixtures};
}
test('customer write prevents close/reselection, then Continue close opens its customer',async()=>{
 const h=customerHarness();await h.ctx.window.BMTCustomerProfile.open(1);const pending=deferred();h.state.api=(p,o)=>o?pending.promise:undefined;h.fields.notes.value='A edited';h.form.oninput();const save=h.form.onsubmit({preventDefault(){}});await tick();assert.equal(h.get('#customer-profile-close').disabled,true);h.get('#customer-profile-close').onclick();assert.equal(h.get('#customer-profile').open,true);assert.equal(await h.ctx.window.BMTCustomerProfile.open(2),false);pending.resolve({...h.fixtures[1],revision:1,data:{notes:'A edited'}});await save;h.get('#customer-profile-close').onclick();await h.ctx.window.BMTCustomerProfile.open(2);assert.equal(h.get('#customer-profile-title').textContent,'Company B');await h.get('#customer-continue-close').onclick();assert.equal(h.state.continued,2);assert.equal(h.get('#customer-profile').open,false);
});
test('signed document upload retains dirty profile fields and revision for reconciliation',async()=>{
 const h=customerHarness();await h.ctx.window.BMTCustomerProfile.open(1);assert.match(h.get('#customer-results-history').children[0].children[0].textContent,/1/);assert(h.upload.fields.kind.options.some(o=>o.value==='Signed contract'));h.fields.notes.value='Unsaved A details';h.form.oninput();h.upload.fields.kind.value='Signed contract';h.state.fetch=async()=>({ok:true,json:async()=>({...h.fixtures[1],revision:1,contract_status:'Signed',documents:[{id:8,kind:'Signed contract',filename:'signed.pdf'}]})});await h.upload.form.onsubmit({preventDefault(){},currentTarget:h.upload.form});assert.equal(h.fields.notes.value,'Unsaved A details');assert.equal(h.form.elements.contract_status.value,'Signed');let posted;h.state.api=(p,o)=>{if(o){posted=JSON.parse(o.body);throw Error('Profile changed elsewhere.');}};await h.form.onsubmit({preventDefault(){}});assert.equal(posted.revision,0);assert.equal(posted.data.notes,'Unsaved A details');assert.equal(h.fields.notes.value,'Unsaved A details');
});
test('ordinary document upload preserves an unsaved contract-status choice',async()=>{
 const h=customerHarness();await h.ctx.window.BMTCustomerProfile.open(1);h.form.elements.contract_status.value='Signed';h.fields.notes.value='Pending profile notes';h.form.oninput();h.upload.fields.kind.value='Invoice';h.state.fetch=async()=>({ok:true,json:async()=>({...h.fixtures[1],documents:[{id:9,kind:'Invoice',filename:'invoice.pdf'}]})});await h.upload.form.onsubmit({preventDefault(){},currentTarget:h.upload.form});assert.equal(h.form.elements.contract_status.value,'Signed');assert.equal(h.fields.notes.value,'Pending profile notes');let posted;h.state.api=(p,o)=>{if(o){posted=JSON.parse(o.body);return {...h.fixtures[1],revision:1,data:posted.data,contract_status:'Signed'};}};await h.form.onsubmit({preventDefault(){}});assert.equal(posted.data.contract_status,'Signed');assert.equal(posted.revision,0);
});
test('System refresh keeps newer draft text and maintains pending-form locks',()=>{
 let forms=[];const document={activeElement:null,querySelectorAll:()=>forms,addEventListener(){}},ctx={document,location:{hash:'#calling'},$:()=>({querySelectorAll:()=>[]}),api:()=>new Promise(()=>{}),setInterval(){}};const source=fs.readFileSync('crm_static/outreach_system.js','utf8').replace(/\}\)\(\);\s*$/,'globalThis.audit={captureDrafts,restoreDrafts,clearedDrafts,submittedDrafts,pendingDrafts};})();');vm.runInNewContext(source,ctx);
 const make=values=>({dataset:{draftKey:'outcome:1'},fields:values.map(value=>({value})),querySelectorAll(){return this.fields;},closest:()=>({open:true})});const old=make(['Held','now','Submitted evidence']);forms=[old];ctx.audit.captureDrafts();ctx.audit.submittedDrafts.set('outcome:1',JSON.stringify(old.fields.map(f=>f.value)));ctx.audit.pendingDrafts.add('outcome:1');ctx.audit.clearedDrafts.add('outcome:1');old.fields[2].value='Later evidence';ctx.audit.captureDrafts();const next=make(['Held','now','']);forms=[next];ctx.audit.restoreDrafts();assert.equal(next.fields[2].value,'Later evidence');assert.equal(next.inert,true);ctx.audit.pendingDrafts.delete('outcome:1');ctx.audit.restoreDrafts();assert.equal(next.inert,false);
});
test('System preserves later typing when a successful write cannot refresh its result',async()=>{
 let forms=[];const element={querySelectorAll:()=>[]},document={activeElement:null,querySelectorAll:()=>forms,addEventListener(){}},ctx={document,location:{hash:'#calling'},$:()=>element,api:async(p,o)=>{if(o)return {};throw Error('Offline refresh');},setInterval(){}};const source=fs.readFileSync('crm_static/outreach_system.js','utf8').replace(/\}\)\(\);\s*$/,'globalThis.audit={write,captureDrafts,restoreDrafts};})();');vm.runInNewContext(source,ctx);
 const make=values=>({dataset:{draftKey:'outcome:1'},fields:values.map(value=>({value})),querySelectorAll(selector){return selector==='button[type=submit]'?[]:this.fields;},closest:()=>({open:true})});const old=make(['Held','now','Submitted evidence']);forms=[old];await ctx.audit.write({op:'outcome',id:1},old);assert.equal(old.inert,false);old.fields[2].value='Typed after failed refresh';ctx.audit.captureDrafts();const next=make(['Held','now','']);forms=[next];ctx.audit.restoreDrafts();assert.equal(next.fields[2].value,'Typed after failed refresh');
});

test('star saves the same company once without switching leads or sending a call outcome',async()=>{
 const h=await callingHarness();h.state.callLeads[0].stage='Cold';await h.get('#refresh-calls').onclick();let writes=0;
 const pending=deferred();h.state.callFetch=(p,o)=>{if(p.endsWith('/favorite')){writes++;return pending.promise;}};
 h.get('#call-note').value='Interested; send details later';h.get('#call-note').oninput();
 const save=h.get('#call-favorite').onclick();await tick();
 await h.get('#call-favorite').onclick();await h.get('#call-next').onclick();
 assert.equal(writes,1);assert.equal(h.get('#call-favorite').disabled,true);
 pending.resolve(h.response({stage:'Prospect',status:'Contacted',revision:1,prospect_tier:2}));await save;
 assert.equal(h.get('#call-company').textContent,lead.company);
 assert.equal(h.get('#call-note').value,'Interested; send details later');
 assert.equal(h.get('#call-favorite').textContent,'★ Saved to Active prospects');
 assert.equal(h.get('#call-favorite').disabled,true);
 await h.get('#call-favorite').onclick();assert.equal(writes,1);
 assert(!h.state.intervals.some(fn=>fn.name==='pollSelection'));
 assert.doesNotMatch(fs.readFileSync('crm_static/calling.js','utf8'),/calling\/session|shareSelection|syncEnabled/);
});
test('failed star preserves the current company and notes and shows the error',async()=>{
 const h=await callingHarness();h.state.callLeads[0].stage='Cold';await h.get('#refresh-calls').onclick();h.state.callFetch=(p,o)=>{if(p.endsWith('/favorite'))return h.response({error:'Refresh before starring'},false);};
 await h.get('#call-favorite').onclick();
 assert.equal(h.get('#call-company').textContent,lead.company);
 assert.match(h.get('#call-error').textContent,/Refresh/);
 assert.equal(h.get('#call-favorite').disabled,false);
});

test('Calling boot and twenty returns from the dialer keep the company and avoid unrelated downloads',async()=>{
 const h=await callingHarness();
 assert(!h.state.requests.some(([p])=>p==='/api/leads'||p.startsWith('/api/leads?')||p==='/api/sales-close/appointments'||p.startsWith('/api/outreach-inbox')||p==='/api/booking/jobs'));
 assert(h.state.requests.some(([p])=>p==='/api/calling/lists?summary=1'));
 assert(h.state.requests.some(([p])=>p==='/api/calling/lists/fixture?booking=1'));
 h.state.callLeads.push({...h.state.callLeads[0],id:2,company:'Next contractor'});
 await h.get('#refresh-calls').onclick();
 h.get('#call-note').value='Keep this voice-dictated draft';h.get('#call-note').oninput();
 const start=h.state.requests.length;
 h.state.callFetch=()=>({ok:false,status:503,text:async()=>'<html>busy</html>'});
 for(let n=0;n<20;n++){
  h.document.hidden=true;for(const fn of h.documentHandlers.visibilitychange||[])await fn();
  h.document.hidden=false;for(const fn of h.documentHandlers.visibilitychange||[])await fn();
 }
 assert.equal(h.get('#call-card').hidden,false);
 assert.equal(h.get('#call-company').textContent,lead.company);
 assert.equal(h.get('#call-note').value,'Keep this voice-dictated draft');
 assert(!h.state.requests.slice(start).some(([p])=>p.includes('/lists')||p.includes('/booking/jobs')||p.startsWith('/api/leads')||p.includes('/outreach-inbox')));
 h.state.callFetch=null;
 await h.get('#call-next').onclick();assert.equal(h.get('#call-company').textContent,'Next contractor');
});
test('Prospects, Customers, Calendar and Outreach fetch their own data only',async()=>{
 const h=crmHarness({leads:[lead]});await tick();
 assert.deepEqual(h.state.requests.map(([p])=>p),['/api/leads?view=prospects']);
 let start=h.state.requests.length;h.ctx.location.hash='#customers';h.ctx.showPage('customers');await tick();
 assert.deepEqual(h.state.requests.slice(start).map(([p])=>p),['/api/leads?view=customers']);
 start=h.state.requests.length;h.ctx.location.hash='#calendar';h.ctx.showPage('calendar');await tick();
 assert.deepEqual(h.state.requests.slice(start).map(([p])=>p).sort(),['/api/leads?view=calendar','/api/sales-close/appointments'].sort());
 start=h.state.requests.length;h.ctx.location.hash='#outreach';h.ctx.showPage('outreach');await tick();
 assert.deepEqual(h.state.requests.slice(start).map(([p])=>p),['/api/outreach-inbox?compact=1']);
});

async function linkedCallingPair(){
 const screens=[await callingHarness(),await callingHarness()];
 const companies=new Map([[1,{...lead,stage:'Cold',call_notes:'',note_version:0}],[2,{...lead,id:2,company:'Second contractor',stage:'Cold',call_notes:'',note_version:0}],[3,{...lead,id:3,company:'Third contractor',stage:'Cold',call_notes:'',note_version:0}],[4,{...lead,id:4,company:'Other list contractor',stage:'Cold',call_notes:'',note_version:0}]]);
 let cursor={revision:2,list_id:'fixture',lead_id:1},events=[],calls=0;
 const snapshot=after=>({...cursor,completed_lead_ids:events.filter(e=>e.revision>(after??0)).map(e=>e.id),lead:structuredClone(companies.get(cursor.lead_id)||null)});
 for(const h of screens){
  h.state.callLeads=[...companies.values()].slice(0,3);
  const serve=(p,o={})=>{
   const conflict=()=>({...h.response({error:'Other screen already moved'},false),status:409});
   if(p==='/api/calling/lists?summary=1')return h.response({lists:['fixture','other'].map(id=>({id,name:id,scheduled:true,total:3}))});
   if(p==='/api/calling/lists/other?booking=1')return h.response({leads:[structuredClone(companies.get(4))]});
   if(p.startsWith('/api/calling/cursor')){
    if(o.method==='POST'){
     const next=JSON.parse(o.body);
     if(next.list_id!==cursor.list_id||next.lead_id!==cursor.lead_id){
      if(next.revision!==cursor.revision)return conflict();cursor={revision:cursor.revision+1,list_id:next.list_id,lead_id:next.lead_id};
     }
     return h.response(snapshot());
    }
    const after=p.includes('?after=')?Number(p.split('=').pop()):undefined;
    return h.response(after===cursor.revision?{revision:cursor.revision,unchanged:true}:snapshot(after));
   }
   if(p.endsWith('/outcome')){
    const data=JSON.parse(o.body),id=Number(p.split('/').at(-2));
    if(data.cursor_revision!==cursor.revision||cursor.lead_id!==id)return conflict();
    calls++;const done=companies.get(id);done.revision++;done.status='Contacted';
    cursor={...cursor,revision:cursor.revision+1,lead_id:data.next_ids[0]||null};events.push({revision:cursor.revision,id});
    return h.response({ok:true,cursor:snapshot(cursor.revision-1)});
   }
   if(p.endsWith('/notes')&&o.method==='POST'){
    const id=Number(p.split('/').at(-2)),data=JSON.parse(o.body),l=companies.get(id);l.call_notes=data.text;l.note_version++;return h.response({version:l.note_version,text:l.call_notes});
   }
  };
  h.state.callFetch=serve;h.serve=serve;await h.get('#refresh-calls').onclick();
 }
 return {screens,companies,count:()=>calls,cursor:()=>cursor,snapshot};
}
test('either device records one outcome and both advance using only the shared position',async()=>{
 const h=await linkedCallingPair(),[phone,laptop]=h.screens;
 const starts=h.screens.map(s=>s.state.requests.length);
 await phone.notInterested.onclick();
 assert.equal(phone.get('#call-company').textContent,'Second contractor');
 await laptop.state.intervals.find(fn=>fn.name==='pollCallCursor')();
 assert.equal(laptop.get('#call-company').textContent,'Second contractor');assert.equal(h.count(),1);
 for(const [n,s]of h.screens.entries())assert(!s.state.requests.slice(starts[n]).some(([p])=>p.includes('/lists')&&!p.endsWith('/outcome')||p.startsWith('/api/leads')||p.includes('/booking/jobs')));
});
test('simultaneous outcome taps follow the winning screen without a duplicate call',async()=>{
 const h=await linkedCallingPair(),[a,b]=h.screens;
 await Promise.all([a.notInterested.onclick(),b.notInterested.onclick()]);
 assert.equal(h.count(),1);
 assert.equal(a.get('#call-company').textContent,'Second contractor');assert.equal(b.get('#call-company').textContent,'Second contractor');
});
test('the other screen holds dictated notes then follows the pending company without another outcome',async()=>{
 const h=await linkedCallingPair(),[phone,laptop]=h.screens;
 laptop.get('#call-note').value='Interested in a patio campaign';laptop.get('#call-note').oninput();laptop.document.activeElement=laptop.get('#call-note');
 await phone.notInterested.onclick();await laptop.state.intervals.find(fn=>fn.name==='pollCallCursor')();
 assert.equal(laptop.get('#call-company').textContent,lead.company);
 assert.equal(laptop.get('#call-note').value,'Interested in a patio campaign');assert.match(laptop.get('#call-link-status').textContent,/finish your notes/);
 await laptop.notInterested.onclick();
 assert.equal(h.count(),1);assert.equal(h.companies.get(1).call_notes,'Interested in a patio campaign');
 assert.equal(laptop.get('#call-company').textContent,'Second contractor');
});
test('a delayed old cursor read cannot undo Next, and cached lists follow without repeated downloads',async()=>{
 const h=await linkedCallingPair(),[a,b]=h.screens;
 const old=h.snapshot(),pending=deferred();let held=false;
 a.state.callFetch=(p,o)=>{if(p.startsWith('/api/calling/cursor')&&!o.method&&!held){held=true;return pending.promise;}return a.serve(p,o);};
 const check=a.state.intervals.find(fn=>fn.name==='pollCallCursor')();await tick();
 await a.get('#call-next').onclick();assert.equal(a.get('#call-company').textContent,'Second contractor');
 pending.resolve(a.response(old));await check;assert.equal(a.get('#call-company').textContent,'Second contractor');
 a.get('#call-list').value='other';await a.get('#call-list').onchange();
 await b.state.intervals.find(fn=>fn.name==='pollCallCursor')();assert.equal(b.get('#call-company').textContent,'Other list contractor');
 const start=b.state.requests.length;
 a.get('#call-list').value='fixture';await a.get('#call-list').onchange();await b.state.intervals.find(fn=>fn.name==='pollCallCursor')();
 assert.equal(b.get('#call-company').textContent,'Second contractor');
 assert(!b.state.requests.slice(start).some(([p])=>p.includes('/lists')));
});
test('a failed peer list load retries that list without mixing in the previous queue',async()=>{
 const h=await linkedCallingPair(),[a,b]=h.screens;let attempts=0;
 b.state.callFetch=(p,o)=>{if(p==='/api/calling/lists/other?booking=1'&&++attempts===1)return {ok:false,status:503,text:async()=>'<html>busy</html>'};return b.serve(p,o);};
 a.get('#call-list').value='other';await a.get('#call-list').onchange();
 const poll=b.state.intervals.find(fn=>fn.name==='pollCallCursor');await poll();
 assert.equal(b.get('#call-company').textContent,lead.company);
 await poll();assert.equal(b.get('#call-company').textContent,'Other list contractor');
 assert.equal(b.get('#call-next').disabled,true);assert.equal(attempts,2);
});
test('a failed selection write keeps the visible company and reconnects to the saved shared position',async()=>{
 const h=await linkedCallingPair(),[a]=h.screens;let failed=false;
 a.state.callFetch=(p,o)=>{if(p==='/api/calling/cursor'&&o.method==='POST'&&!failed){failed=true;return {ok:false,status:503,text:async()=>'<html>busy</html>'};}return a.serve(p,o);};
 await a.get('#call-next').onclick();assert.equal(a.get('#call-company').textContent,'Second contractor');
 await a.state.intervals.find(fn=>fn.name==='pollCallCursor')();
 assert.equal(a.get('#call-company').textContent,lead.company);assert.equal(h.count(),0);
});
