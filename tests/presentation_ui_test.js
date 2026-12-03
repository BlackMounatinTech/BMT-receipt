const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class Element{
 constructor(tag='div'){this.tagName=tag;this.children=[];this.value='';this.hidden=false;this.isConnected=true;this.files=[];}
 append(...children){this.children.push(...children);}
 replaceChildren(...children){this.children=children;}
}
const root=new Element(),handlers={},events=[],calls=[];
const settings={opportunities_low:6,opportunities_high:6,close_percent:100/3,job_low:5000,job_high:10000,basis:'illustrative'};
const saved={1:{revision:0,photos:[],settings:{...settings}},2:{revision:0,photos:[],settings:{...settings,job_low:12000,job_high:24000}}};
let failSave=false;
const context={
 Option:class{constructor(text,value){this.text=text;this.value=value;}},
 CustomEvent:class{constructor(type,{detail}){this.type=type;this.detail=detail;}},
 document:{createElement:tag=>new Element(tag),querySelector:()=>root,addEventListener:(name,fn)=>handlers[name]=fn,dispatchEvent:event=>events.push(event)},window:{},
 api:async(path,options)=>{
  calls.push({path,options});const id=Number(path.split('/')[3]);
  if(options){if(failSave)throw Error('Save failed');const body=JSON.parse(options.body);assert.equal(body.revision,saved[id].revision);saved[id]={...saved[id],revision:saved[id].revision+1,settings:body.settings};}
  return JSON.parse(JSON.stringify(saved[id]));
 },
};
vm.runInNewContext(fs.readFileSync('crm_static/presentation.js','utf8'),context);
const flush=()=>new Promise(resolve=>setImmediate(resolve));
function descendants(node){return[node,...(node.children||[]).flatMap(descendants)];}
(async()=>{
 const ui=context.window.BMTPresentation;
 assert.equal(ui.example(),null);
 handlers['crm-sales-prospect-selected']({detail:{id:1}});
 assert.equal(ui.example(),null);await flush();
 assert.equal(ui.example().id,1);assert.equal(ui.example().settings.job_low,5000);
 assert.equal(events.length,1);assert.equal(events[0].type,'crm-presentation-example-changed');assert.equal(events[0].detail.id,1);
 // Reading the shared example cannot change the saved settings or cause another fetch.
 const snapshot=ui.example();snapshot.settings.job_low=1;assert.equal(ui.example().settings.job_low,5000);assert.equal(calls.length,1);
 const low=descendants(root).find(node=>node.type==='number');low.value='8000';low.oninput();
 assert.equal(ui.example().settings.job_low,5000);assert.equal(events.length,1);
 assert.equal(await ui.save(),true);assert.equal(ui.example().settings.job_low,8000);
 assert.equal(events.length,2);assert.equal(events[1].detail.settings.job_low,8000);
 low.value='9500';low.oninput();failSave=true;
 assert.equal(await ui.save(),false);assert.equal(ui.example().settings.job_low,8000);assert.equal(events.length,2);
 // Photo-only editors expose their own lead's saved settings without replacing the selected sales-call example.
 const photoOnly=ui.attach(new Element(),2);await flush();
 assert.equal(photoOnly.example().id,2);assert.equal(photoOnly.example().settings.job_low,12000);
 assert.equal(ui.example().id,1);assert.equal(events.at(-1).detail.id,2);
 assert.equal(calls.filter(call=>!call.options).length,2);
 handlers['crm-sales-prospect-selected']({detail:{id:null}});assert.equal(ui.example(),null);
 console.log('PASS: saved presentation example, lead isolation, load/save events, failed-save recovery and no extra reads');
})().catch(error=>{console.error(error);process.exitCode=1;});
