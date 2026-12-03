const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
let focused=null;const scrolls=[];
class Element{
 constructor(tag='div'){this.tag=tag;this.children=[];this.value='';this.hidden=false;this.attrs={};this.dataset={};}
 append(...nodes){this.children.push(...nodes);}replaceChildren(...nodes){this.children=nodes;}setAttribute(k,v){this.attrs[k]=v;}add(o){this.children.push(o);}
 focus(options){focused=this;this.focusOptions=options;}
 scrollIntoView(){}
}
const root=new Element(),search=new Element(),summary=new Element(),storage=new Map();
storage.set('bmt-followup-draft:1',JSON.stringify({notes:'Legacy saved callback notes',date:'2030-01-02'}));
const walk=n=>[n,...n.children.flatMap(walk)],text=n=>(n.textContent||'')+n.children.map(text).join(' ');
const get=id=>({search,summary}[id]||walk(root).find(n=>n.id===id));
const openCompany=id=>{const button=get('fu-company-'+id);assert(button,'Company '+id+' is in the list');return button.onclick();};
const listNames=()=>walk(root).filter(n=>n.className?.includes('fu-list-item')).map(n=>n.children[0].textContent);
const click=t=>{const e=walk(root).find(n=>n.tag==='button'&&text(n)===t);assert(e,'Button '+t);return e.onclick();};
const row=(id,name,day)=>({id,company:name,phone:'916-555-0100',email:'owner@example.com',location:'Sacramento, CA',contact:'Ryan',need:'Patio ads',revision:1,note_version:0,follow_up:day,call_count:2,call_notes:'Call back',call_history:[],status:'Follow-up',stage:'Cold'});
let rows=[row(1,'A Concrete','2000-01-01'),row(2,'B Excavation',null)],removed,booked,opened,nurtured,rebookFieldsShown=false,payloads=[],markedStale=0,promoted;
const editorFields={status:new Element(),call_date:new Element()};
const context={console,markCRMStale:()=>markedStale++,Option:class extends Element{constructor(t,v){super('option');this.textContent=t;this.value=v;}},Intl,Date,confirm:()=>true,location:{hash:'#followups'},localStorage:{getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},document:{getElementById:get,createElement:t=>new Element(t),dispatchEvent(){}},Event:class{},openLead:async l=>opened=structuredClone(l),field:name=>editorFields[name],callFields:()=>rebookFieldsShown=true,window:{scrollY:0,scrollTo(options){this.scrollY=options.top;scrolls.push(options.top);},BMTBooking:{open:async(...args)=>booked=args}},api:async(path,opts)=>{
 if(!opts)return {leads:structuredClone(rows)};const p=JSON.parse(opts.body),id=Number(path.split('/').at(-1));payloads.push(p);
 if(p.action==='restore'){rows.push(removed);return {ok:true};}
 const l=rows.find(x=>x.id===id);if(p.action==='remove'){removed=l;rows=rows.filter(x=>x.id!==id);return {revision:2};}
 if(p.action==='promote'){promoted={...l,stage:'Prospect',prospect_tier:p.prospect_tier,call_notes:p.notes,reason:p.reason};rows=rows.map(x=>x.id===id?promoted:x);return {revision:l.revision+1};}
 if(p.action==='nurture'){nurtured={...l,call_notes:p.notes,status:'Contacted',prospect_tier:2,follow_up:null};rows=rows.filter(x=>x.id!==id);return {ok:true};}
 l.call_notes=p.notes;l.follow_up=null;l.status=p.action==='Not interested'?'Lost':'Follow-up';l.revision++;l.note_version++;if(p.action!=='save')l.call_count++;return {ok:true};
}};
vm.createContext(context);vm.runInContext(fs.readFileSync('crm_static/followups.js','utf8'),context);
const tick=()=>new Promise(r=>setImmediate(r));
(async()=>{
 context.window.BMTFollowups.open(root);await tick();assert.deepEqual(listNames(),['A Concrete','B Excavation']);assert.equal(get('fu-notes'),undefined,'initial view must leave the whole list available');assert.equal(payloads.length,0);
 context.window.scrollY=420;openCompany(1);assert.equal(listNames().length,0,'detail opens separately from the list');assert(text(root).includes('916-555-0100'));assert(text(root).includes('owner@example.com'));
 assert.equal(get('fu-notes').value,'Legacy saved callback notes');assert.equal(get('fu-date'),undefined);assert(!walk(root).some(n=>n.type==='date'));
 for(const removedLabel of ['Due / overdue','Upcoming','No date','Next follow-up first','Follow-up date','Save notes / date'])assert(!text(root).includes(removedLabel),removedLabel+' must be removed');
 assert.equal(summary.textContent,'2 follow-ups');
 const card=walk(root).find(n=>n.className==='fu-card');assert(card.children.some(n=>n.className==='fu-priority-notes'));
 get('fu-notes').value='Keep these notes';get('fu-notes').oninput();assert.deepEqual(JSON.parse(storage.get('bmt-followup-draft:1')),{notes:'Keep these notes'});
 await click('Back to all follow-ups');assert.deepEqual(listNames(),['A Concrete','B Excavation']);assert.equal(get('fu-notes'),undefined);assert.equal(payloads.length,0,'back is navigation only');assert.equal(context.window.scrollY,420,'back restores list position');assert.equal(focused?.id,'fu-company-1','back restores the selected company focus');assert(walk(root).some(n=>n.className==='fu-note-preview'&&n.textContent==='Keep these notes'));openCompany(1);assert.equal(get('fu-notes').value,'Keep these notes','opening again restores the unsaved draft');
 await click('Save notes');assert.equal(rows[0].call_count,2,'saving notes must not log a call');assert.equal(get('fu-notes').value,'Keep these notes');
 await click('No answer · next');assert.equal(payloads.at(-1).notes,'Keep these notes');assert.equal(get('fu-notes').value,'Call back');assert(text(root).includes('B Excavation'));assert.equal(rows[0].call_count,3);assert.equal(rows[0].status,'Follow-up');
 await click('Remove from Follow-ups');assert.equal(rows.length,1);assert(text(root).includes('Undo'));await click('Undo');assert.equal(rows.length,2);
 await click('Book sales call');assert.equal(booked[2],'followups');assert.equal(booked[0].company,'B Excavation');
 rows.find(r=>r.id===2).call_count=5;await click('Back to all follow-ups');context.window.BMTFollowups.open(root);await tick();
 assert.deepEqual(listNames(),['A Concrete','B Excavation']);
 const sorter=walk(root).find(n=>n.tag==='select'&&n.attrs['aria-label']==='Sort follow-ups');assert.deepEqual(sorter.children.map(n=>n.value),['company','attempts']);sorter.value='attempts';sorter.onchange();assert.deepEqual(listNames(),['B Excavation','A Concrete']);
 search.value='A Concrete';context.window.BMTFollowups.open(root);await tick();assert.deepEqual(listNames(),['A Concrete']);search.value='';context.window.BMTFollowups.open(root);await tick();
 rows=[row(4,'Callback only',null),{...row(3,'Returned prospect',null),stage:'Prospect',prospect_tier:1,meeting_followup_reason:'reschedule_pending',booking_job:{state:'complete'},zoom_url:'https://zoom.us/j/existing'}];context.window.BMTFollowups.open(root);await tick();
 assert(text(root).includes('Callback only'));assert(!text(root).includes('Returned prospect'),'interested prospects must be filtered even from an older server response');assert(!text(root).includes('Move to Tier 2'));assert.match(summary.textContent,/1 follow-ups/);
 assert.equal(rows[1].stage,'Prospect');assert.equal(rows[1].zoom_url,'https://zoom.us/j/existing','filtering does not change the prospect');
 openCompany(4);get('fu-notes').value='Owner callback context';get('fu-notes').oninput();
 await click('Move to Active Prospects');assert.equal(get('fu-promotion-tier').value,'2');
 const before=payloads.length;await click('Move prospect');assert.equal(payloads.length,before,'blank rationale must not send');assert.match(text(root),/Add why you are choosing/);
 get('fu-promotion-reason').value='No interest yet; their project quality and poor advertising make them a strong fit.';get('fu-promotion-reason').oninput();
 await click('Back to all follow-ups');assert.equal(payloads.length,before,'leaving promotion must not send it');openCompany(4);if(!get('fu-promotion-reason'))await click('Move to Active Prospects');assert.match(get('fu-promotion-reason').value,/No interest yet/,'back retains an unfinished promotion reason');
 await click('Cancel move');assert.equal(payloads.length,before);await click('Move to Active Prospects');assert.match(get('fu-promotion-reason').value,/No interest yet/);
 await click('Move prospect');assert.equal(payloads.at(-1).action,'promote');assert.equal(promoted.prospect_tier,2);assert.equal(promoted.call_notes,'Owner callback context');assert.equal(promoted.call_count,2,'moving a prospect must not log a call');assert.equal(markedStale,1);assert.match(text(root),/moved to Active prospects/);assert(!text(root).includes('Why are you choosing them?'));assert.equal(storage.has('bmt-prospect-promotion:4'),false);
 assert(payloads.every(p=>!Object.hasOwn(p,'follow_up')),'callback and promotion requests must omit follow-up dates, including legacy drafts');
 rows=Array.from({length:26},(_,i)=>row(100+i,'Company '+String(i+1).padStart(2,'0'),null));context.window.BMTFollowups.open(root);await tick();assert.equal(listNames().length,26);const writes=payloads.length;context.window.scrollY=2600;openCompany(125);assert(text(root).includes('Company 26'));await click('Back to all follow-ups');assert.equal(listNames().length,26,'all contacts remain reachable after closing details');assert.equal(focused?.id,'fu-company-125');assert.equal(context.window.scrollY,2600);assert.equal(payloads.length,writes);
 console.log('Follow-up UI: notes-only drafts, callbacks, company/call sorting, exclusive queue and deliberate promotion passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
