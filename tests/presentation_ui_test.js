'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const clone=value=>JSON.parse(JSON.stringify(value));
const flush=()=>new Promise(resolve=>setImmediate(resolve));
class Element{
 constructor(tag='div'){this.tagName=tag;this.children=[];this.value='';this.hidden=false;this.isConnected=true;this.files=[];}
 append(...children){this.children.push(...children);}replaceChildren(...children){this.children=children;}
}
const all=node=>[node,...(node.children||[]).flatMap(all)];
function harness(){
 const root=new Element(),handlers={},events=[],calls=[],held=new Map();
 const settings={opportunities_low:6,opportunities_high:6,close_percent:100/3,job_low:5000,job_high:10000,basis:'confirmed'};
 const photo=(id,caption)=>({id,caption,creative_ready:true,url:`/${id}.jpg`,source_url:'https://example.test/projects',width:1200,height:1600});
 const saved={1:{revision:4,photos:[photo('one','First driveway'),photo('two','Second patio')],settings:{...settings}},2:{revision:8,photos:[photo('other','Other prospect project')],settings:{...settings,job_low:12000,job_high:24000}}};
 const context={
  Option:class{constructor(text,value){this.text=text;this.value=value;}},
  CustomEvent:class{constructor(type,{detail}){this.type=type;this.detail=detail;}},
  FileReader:class{readAsDataURL(){this.result='data:image/jpeg;base64,YWJj';this.onload();}},
  document:{createElement:tag=>new Element(tag),querySelector:()=>root,addEventListener:(name,fn)=>handlers[name]=fn,dispatchEvent:event=>events.push(event)},window:{},
  api:async(path,options)=>{
   calls.push({path,options});const id=Number(path.split('/')[3]);
   if(!options&&held.has(id))return new Promise(resolve=>held.set(id,()=>resolve(clone(saved[id]))));
   if(options){
    assert.equal(options.method,'POST');assert.match(path,/\/presentation-photos$/,'Sales-call photos must never save legacy numerical settings');
    const body=JSON.parse(options.body);
    if(body.op==='select')saved[id].photos.sort((a,b)=>a.id===body.id?-1:b.id===body.id?1:0);
    else if(body.op==='remove')saved[id].photos=saved[id].photos.filter(p=>p.id!==body.id);
    else saved[id].photos.push({...photo('uploaded',body.caption),source_url:body.source_url,service:body.service});
   }
   return clone(saved[id]);
  },
 };
 vm.runInNewContext(fs.readFileSync('crm_static/presentation.js','utf8'),context);
 return {root,events,calls,saved,held,ui:context.window.BMTPresentation,select:id=>handlers['crm-sales-prospect-selected']({detail:{id}}),buttons:(text,target=root)=>all(target).filter(n=>n.tagName==='button'&&n.textContent===text)};
}
(async()=>{
 {
  const h=harness();assert.equal(h.ui.example(),null);h.select(1);await flush();
  assert.equal(all(h.root).some(n=>n.type==='number'||n.tagName==='select'||n.tagName==='form'),false,'Sales-call editor must only render project-photo controls');
  assert.equal(all(h.root).some(n=>/Job-value example|Job value,|Save example/.test(n.textContent||'')),false);
  const original=clone(h.saved[1].settings),snapshot=h.ui.example();snapshot.settings.job_low=1;
  assert.equal(h.ui.example().settings.job_low,5000,'Legacy example API is a detached read-only snapshot');
  assert.equal(await h.ui.save(),true);assert.equal(h.calls.filter(c=>c.options).length,0,'Saving the sales call must not POST a job-value example');
  assert.deepEqual(h.saved[1].settings,original);
  assert.equal(h.buttons('Save photo').length,1);assert.equal(h.buttons('Remove photo').length,2);assert.equal(h.buttons('Use in preview').length,1);
  await h.buttons('Use in preview')[0].onclick();assert.equal(h.saved[1].photos[0].id,'two');
  await h.buttons('Remove photo')[0].onclick();assert.equal(h.saved[1].photos.some(p=>p.id==='two'),false);
  const nodes=all(h.root);nodes.find(n=>n.type==='file').files=[{size:1024}];nodes.find(n=>n.type==='url').value='https://example.test/new-project';nodes.find(n=>n.placeholder==='Completed driveway, patio, excavation…').value='New completed patio';
  await h.buttons('Save photo')[0].onclick();assert.equal(h.saved[1].photos.at(-1).caption,'New completed patio');
  assert.deepEqual(h.saved[1].settings,original,'Photo selection/removal/upload must preserve saved legacy values and revision');assert.equal(h.saved[1].revision,4);
  assert.equal(h.calls.filter(c=>c.options).length,3);assert(h.calls.filter(c=>c.options).every(c=>c.path==='/api/leads/1/presentation-photos'));
  console.log('PASS: Sales call has photo controls without job-value inputs or numerical POSTs; photo mutations preserve legacy settings');
 }
 {
  const h=harness();h.select(1);await flush();const staleRemove=h.buttons('Remove photo')[0];
  h.select(2);await flush();await staleRemove.onclick();assert.equal(h.calls.filter(c=>c.options).length,0,'Detached previous-prospect handlers cannot mutate');
  assert.equal(h.ui.example().id,2);assert.equal(all(h.root).find(n=>n.tagName==='img').alt,'Other prospect project');
  const outsideRoot=new Element(),outside=h.ui.attach(outsideRoot,1);await flush();assert.equal(outside.example().id,1);assert.equal(h.ui.example().id,2,'Generic photo editor must not replace selected sales prospect');
  await h.buttons('Remove photo',outsideRoot)[0].onclick();assert.equal(h.calls.at(-1).path,'/api/leads/1/presentation-photos');assert.equal(h.saved[2].photos.length,1);
  console.log('PASS: Selected prospect and generic photo research remain isolated');
 }
 {
  const h=harness();h.held.set(1,null);h.select(1);h.select(2);await flush();h.held.get(1)();await flush();
  assert.equal(h.ui.example().id,2);assert.equal(all(h.root).find(n=>n.tagName==='img').alt,'Other prospect project');assert(h.events.every(e=>e.detail.id===2),'Late photo reads cannot publish an obsolete prospect');
  h.held.set(1,null);h.select(1);h.select(null);h.held.get(1)();await flush();assert.equal(h.root.hidden,true);assert.equal(h.root.children.length,0);assert.equal(h.ui.example(),null);
  console.log('PASS: Late reads cannot overwrite a different or cleared prospect');
 }
})().catch(error=>{console.error(error);process.exitCode=1;});
