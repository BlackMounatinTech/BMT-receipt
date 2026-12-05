'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const sourceCode=fs.readFileSync('crm_static/presentation.js','utf8');
const clone=value=>JSON.parse(JSON.stringify(value));
const flush=()=>new Promise(resolve=>setImmediate(resolve));
class Element{
 constructor(tag='div'){this.tagName=tag;this.children=[];this.value='';this.hidden=false;this.isConnected=true;this.files=[];this.disabled=false;this.inert=false;}
 append(...nodes){this.children.push(...nodes);}replaceChildren(...nodes){this.children=nodes;}
}
const all=node=>[node,...(node.children||[]).flatMap(all)];
function harness(initialTest=true){
 const root=new Element(),handlers={},calls=[],readers=[];let test=initialTest;
 let stored={revision:0,settings:{opportunities_low:6,opportunities_high:6,close_percent:100/3,job_low:5000,job_high:10000,basis:'illustrative'},photos:[
  {id:'one',creative_ready:true,url:'/one.jpg',caption:'First photo',source_url:'https://example.test/one',width:1200,height:1600},
  {id:'two',creative_ready:true,url:'/two.jpg',caption:'Second photo',source_url:'https://example.test/two',width:1200,height:1600},
  {id:'small',creative_ready:false,url:'/small.jpg',caption:'Small photo',source_url:'https://example.test/small',width:300,height:200}]};
 const state={gate:null};
 const context={Option:class{constructor(text,value){this.text=text;this.value=value;}},CustomEvent:class{constructor(type,{detail}){this.type=type;this.detail=detail;}},FileReader:class{readAsDataURL(){readers.push(this);}},
  document:{createElement:tag=>new Element(tag),querySelector:()=>root,addEventListener:(event,fn)=>handlers[event]=fn,dispatchEvent(){}},window:{BMTSalesCall:{isTestRun:()=>test}},
  api:async(path,options)=>{calls.push({path,options});if(options){const body=JSON.parse(options.body);if(state.gate)await state.gate;
   if(body.settings)stored={...stored,revision:stored.revision+1,settings:body.settings};
   if(body.op==='select')stored.photos.sort((a,b)=>(a.id===body.id?-1:b.id===body.id?1:0));
   if(body.op==='remove')stored.photos=stored.photos.filter(p=>p.id!==body.id);
  }return clone(stored);}};
 vm.runInNewContext(sourceCode,context);
 return {root,handlers,calls,readers,state,ui:context.window.BMTPresentation,
  select(){handlers['crm-sales-prospect-selected']({detail:{id:1}});},
  mode(value){test=value;handlers['crm-sales-run-mode-changed']({detail:{mode:value?'test':'real'}});},
  buttons(text,target=root){return all(target).filter(n=>n.tagName==='button'&&n.textContent===text);},
  numbers(){return all(root).filter(n=>n.type==='number');},
  writeCalls(){return calls.filter(c=>c.options);},
  uploadFields(){return {file:all(root).find(n=>n.type==='file'),source:all(root).find(n=>n.type==='url'),caption:all(root).find(n=>n.placeholder==='Completed driveway, patio, excavation…')};},
 };
}
(async()=>{
 {
  const h=harness();h.select();await flush();const upload=all(h.root).find(n=>n.tagName==='details');
  assert.equal(h.numbers().length,0);assert.equal(h.buttons('Save example').length,0);assert.equal(upload.inert,true);assert(h.buttons('Remove photo').every(b=>b.disabled));assert(h.buttons('Use in preview')[0].disabled);assert(h.buttons('Save photo')[0].disabled);
  assert(all(h.root).filter(n=>n.tagName==='input').every(n=>n.disabled));assert.equal(await h.ui.save(),false);
  await h.buttons('Remove photo')[0].onclick();await h.buttons('Use in preview')[0].onclick();await h.buttons('Save photo')[0].onclick();
  assert.equal(h.writeCalls().length,0,'Test mode must gate handlers as well as disabled controls');
  console.log('PASS: Test run presentation controls and direct handlers cannot write');
 }
 {
  const h=harness();h.select();await flush();const fields=h.uploadFields();fields.source.value='https://example.test/draft';fields.caption.value='Draft patio';const reads=h.calls.length;h.mode(false);
  assert.equal(h.calls.length,reads,'Changing mode must not save or reload');assert.equal(fields.source.value,'https://example.test/draft');assert.equal(h.buttons('Save photo')[0].disabled,false);
  assert(h.buttons('Used in preview')[0].disabled);assert(h.buttons('Higher resolution needed')[0].disabled);assert.equal(h.buttons('Use in preview')[0].disabled,false);
  assert.equal(await h.ui.save(),true);assert.equal(h.writeCalls().length,0,'Saving a photo-only sales editor cannot write legacy job-value settings');assert.equal(h.ui.example().settings.job_low,5000);
  await h.buttons('Use in preview')[0].onclick();assert.equal(JSON.parse(h.writeCalls().at(-1).options.body).op,'select');
  await h.buttons('Remove photo')[0].onclick();assert.equal(JSON.parse(h.writeCalls().at(-1).options.body).op,'remove');
  h.mode(true);assert(h.buttons('Remove photo').every(b=>b.disabled));assert.equal(fields.source.value,'https://example.test/draft');assert.equal(fields.caption.value,'Draft patio');
  console.log('PASS: Real meeting enables only valid photo writes while mode changes preserve draft metadata');
 }
 {
  const h=harness();const outsideRoot=new Element();const photoOnly=h.ui.attach(outsideRoot,1,{examples:false});await flush();
  assert.equal(h.buttons('Remove photo',outsideRoot)[0].disabled,false);await h.buttons('Remove photo',outsideRoot)[0].onclick();assert.equal(h.writeCalls().length,1);assert.equal(photoOnly.example().id,1);
  console.log('PASS: Photo research outside the sales-call test editor remains editable');
 }
 {
  const h=harness(false);h.select();await flush();const fields=h.uploadFields();fields.file.files=[{size:1000}];fields.source.value='https://example.test/project';fields.caption.value='Completed driveway';
  const upload=h.buttons('Save photo')[0].onclick();assert.equal(h.readers.length,1);h.mode(true);h.readers[0].result='data:image/jpeg;base64,abc';h.readers[0].onload();await upload;
  assert.equal(h.writeCalls().length,0,'Mode must be checked again after asynchronous file encoding');assert.equal(fields.source.value,'https://example.test/project');assert(h.buttons('Save photo')[0].disabled);
  console.log('PASS: Switching to Test during file encoding cancels the upload without clearing inputs');
 }
 {
  const h=harness(false);h.select();await flush();let release;h.state.gate=new Promise(resolve=>release=resolve);const removing=h.buttons('Remove photo')[0].onclick();h.mode(true);release();await removing;
  assert.equal(all(h.root).find(n=>n.tagName==='details').inert,true);assert(h.buttons('Save photo')[0].disabled);assert(h.buttons('Remove photo').every(b=>b.disabled));const count=h.writeCalls().length;assert.equal(count,1,'Only the already-started Real meeting photo request is allowed');assert.equal(await h.ui.save(),false);await h.buttons('Remove photo')[0].onclick();assert.equal(h.writeCalls().length,count);
  console.log('PASS: An already-started real photo save cannot reopen controls after switching to Test');
 }
})().catch(error=>{console.error(error);process.exitCode=1;});
