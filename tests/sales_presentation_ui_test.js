'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('crm_static/sales_presentation.js', 'utf8');
function harness({opener = true, fullscreen = true} = {}) {
 const windowEvents = {}, documentEvents = {}, ready = [];
 class Element {
  constructor(text = '') { this.textContent = text; this.listeners = {}; this.dataset = {}; }
  addEventListener(name, handler) { this.listeners[name] = handler; }
  set innerHTML(_) { throw Error('Presentation content must never use innerHTML'); }
 }
 const dialog = new Element(), full = new Element(), caption = new Element(), close = new Element(), toggle = new Element('Full screen');
 dialog.opens = 0; dialog.closes = 0;
 dialog.showModal = () => dialog.opens++;
 dialog.close = () => dialog.closes++;
 dialog.getBoundingClientRect = () => ({left:100,right:500,top:100,bottom:500});
 const photo = new Element();photo.dataset = {photo:'/sales-presentation/assets/project.jpg',caption:'Courtenay backyard · AFTER'};
 const services = [new Element('Driveway grading'),new Element('Driveway grading')], areas = [new Element('Raleigh'),new Element('Raleigh')];
 const nodes = {'#photo-dialog':dialog,'#photo-full':full,'#photo-caption':caption,'#photo-close':close,'#present-toggle':toggle};
 const groups = {'[data-photo]':[photo],'[data-prospect-service]':services,'[data-prospect-area]':areas};
 const parent = {postMessage:(data,origin)=>ready.push({data:JSON.parse(JSON.stringify(data)),origin})};
 const document = {
  body:{dataset:{leadId:'1931'}},documentElement:{},fullscreenElement:null,
  querySelector:selector=>nodes[selector],querySelectorAll:selector=>groups[selector]||[],
  addEventListener:(name,handler)=>documentEvents[name]=handler,
  exitFullscreen:async()=>{document.fullscreenElement=null;documentEvents.fullscreenchange();}
 };
 if(fullscreen)document.documentElement.requestFullscreen=async()=>{document.fullscreenElement=document.documentElement;documentEvents.fullscreenchange();};
 const window = {opener:opener?parent:null,addEventListener:(name,handler)=>windowEvents[name]=handler};
 vm.runInNewContext(source,{document,window,location:{origin:'https://crm.example'}});
 return {windowEvents,documentEvents,ready,parent,document,services,areas,dialog,photo,full,caption,close,toggle};
}
(async()=>{
 const h=harness();
 assert.deepEqual(h.ready,[{data:{type:'bmt-presentation-ready'},origin:'https://crm.example'}]);
 const allowed={origin:'https://crm.example',source:h.parent,data:{type:'bmt-presentation-context',leadId:1931,service:'Site preparation',area:'Wendell'}};
 for(const rejected of [
  {...allowed,origin:'https://untrusted.example'},
  {...allowed,source:{}},
  {...allowed,data:{...allowed.data,leadId:1932}},
  {...allowed,data:{...allowed.data,type:'some-other-message'}}
 ]) h.windowEvents.message(rejected);
 assert(h.services.every(node=>node.textContent==='Driveway grading'));
 assert(h.areas.every(node=>node.textContent==='Raleigh'));
 h.windowEvents.message(allowed);
 assert(h.services.every(node=>node.textContent==='Site preparation'));
 assert(h.areas.every(node=>node.textContent==='Wendell'));
 console.log('PASS: presentation context requires its same-origin opener and rendered prospect');
 h.windowEvents.message({...allowed,data:{...allowed.data,service:'  <img src=x onerror=alert(1)> \n grading  ',area:'A'.repeat(300)}});
 assert(h.services.every(node=>node.textContent==='<img src=x onerror=alert(1)> grading'));
 assert(h.areas.every(node=>node.textContent==='A'.repeat(200)));
 h.windowEvents.message({...allowed,data:{...allowed.data,service:{unsafe:'value'},area:'   '}});
 assert(h.services.every(node=>node.textContent==='<img src=x onerror=alert(1)> grading'));
 assert(h.areas.every(node=>node.textContent==='A'.repeat(200)));
 console.log('PASS: supplied text is normalized, bounded and rendered as literal text');
 h.photo.listeners.click();assert.equal(h.full.src,h.photo.dataset.photo);assert.equal(h.full.alt,h.photo.dataset.caption);assert.equal(h.caption.textContent,h.photo.dataset.caption);assert.equal(h.dialog.opens,1);
 h.dialog.listeners.click({target:h.dialog,clientX:200,clientY:200});assert.equal(h.dialog.closes,0);
 h.dialog.listeners.click({target:h.full,clientX:10,clientY:10});assert.equal(h.dialog.closes,0);
 h.dialog.listeners.click({target:h.dialog,clientX:10,clientY:10});assert.equal(h.dialog.closes,1);
 h.close.listeners.click();assert.equal(h.dialog.closes,2);
 console.log('PASS: project photos enlarge with captions and close only through intended controls');
 await h.toggle.listeners.click();assert.equal(h.document.fullscreenElement,h.document.documentElement);assert.equal(h.toggle.textContent,'Exit full screen');
 await h.toggle.listeners.click();assert.equal(h.document.fullscreenElement,null);assert.equal(h.toggle.textContent,'Full screen');
 h.document.documentElement.requestFullscreen=async()=>{throw Error('Browser denied full screen');};await h.toggle.listeners.click();assert.equal(h.toggle.textContent,'Full screen unavailable');
 const unsupported=harness({opener:false,fullscreen:false});assert.equal(unsupported.toggle.hidden,true);assert.equal(unsupported.ready.length,0);
 console.log('PASS: full screen toggles, handles refusal, and hides when unsupported');
 console.log('PASS: 4 presentation UI checks');
})().catch(error=>{console.error(error);process.exitCode=1;});
