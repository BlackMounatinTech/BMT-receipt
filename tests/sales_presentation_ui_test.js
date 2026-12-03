'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('crm_static/sales_presentation.js', 'utf8');
const campaignSource = fs.readFileSync('crm_static/campaign_plan.js', 'utf8');
function harness({opener = true, fullscreen = true, initialContext, initialText} = {}) {
 const windowEvents = {}, documentEvents = {}, ready = [];
 class Element {
  constructor(text = '') { this.textContent = text; this.listeners = {}; this.dataset = {}; }
  addEventListener(name, handler) { this.listeners[name] = handler; }
  set innerHTML(_) { throw Error('Presentation content must never use innerHTML'); }
 }
 const initial = initialContext || {leadId:1931,company:'Grading Co',trade:'Excavation',service:'Driveway grading',area:'Raleigh',knownAreas:['Raleigh','Wendell','Cary'],job_value:'15000',capacity:'2',inquiry:'Project, location, budget and contact details.'};
 const dialog = new Element(), full = new Element(), caption = new Element(), close = new Element(), toggle = new Element('Full screen');
 dialog.opens = 0; dialog.closes = 0;
 dialog.showModal = () => dialog.opens++;
 dialog.close = () => dialog.closes++;
 dialog.getBoundingClientRect = () => ({left:100,right:500,top:100,bottom:500});
 const photo = new Element();photo.dataset = {photo:'/sales-presentation/assets/project.jpg',caption:'Courtenay backyard · AFTER'};
 const services = [new Element('Driveway grading')], areas = [new Element('Raleigh'),new Element('Raleigh')];
 const adServices = [new Element('Driveway grading')];
 const headlines = [new Element('Have a project in mind?')], adBodies = [new Element('Driveway grading in Raleigh. Tell us about your project and request a quote.')];
 const inquiries = [new Element('Project, location, budget and contact details.')], jobValues = [new Element('$15,000 USD')], twoJobRevenue = [new Element('$30,000 USD')], explanations = [new Element('Potential gross revenue before costs.')], capacityNotes = [new Element('')];
 const nodes = {'#photo-dialog':dialog,'#photo-full':full,'#photo-caption':caption,'#photo-close':close,'#present-toggle':toggle,
  '#campaign-context':new Element(initialText === undefined ? JSON.stringify(initial) : initialText)};
 const groups = {'[data-photo]':[photo],'[data-prospect-service]':services,'[data-prospect-area]':areas,
  '[data-campaign-headline]':headlines,'[data-campaign-services]':adServices,'[data-campaign-ad-body]':adBodies,'[data-prospect-inquiry]':inquiries,
  '[data-job-value]':jobValues,'[data-two-job-revenue]':twoJobRevenue,'[data-revenue-explanation]':explanations,'[data-capacity-note]':capacityNotes};
 const parent = {postMessage:(data,origin)=>ready.push({data:JSON.parse(JSON.stringify(data)),origin})};
 const document = {
  body:{dataset:{leadId:'1931'}},documentElement:{},fullscreenElement:null,
  querySelector:selector=>nodes[selector] || null,querySelectorAll:selector=>groups[selector]||[],getElementById:id=>nodes['#'+id]||null,
  addEventListener:(name,handler)=>documentEvents[name]=handler,
  exitFullscreen:async()=>{document.fullscreenElement=null;documentEvents.fullscreenchange();}
 };
 if(fullscreen)document.documentElement.requestFullscreen=async()=>{document.fullscreenElement=document.documentElement;documentEvents.fullscreenchange();};
 const window = {opener:opener?parent:null,addEventListener:(name,handler)=>windowEvents[name]=handler};
 const sandbox={document,window,location:{origin:'https://crm.example'}};
 vm.createContext(sandbox);vm.runInContext(campaignSource,sandbox);sandbox.BMTCampaign=window.BMTCampaign;vm.runInContext(source,sandbox);
 const message=data=>windowEvents.message({origin:'https://crm.example',source:parent,data:{type:'bmt-presentation-context',leadId:1931,...data}});
 return {windowEvents,documentEvents,ready,parent,document,services,areas,headlines,adServices,adBodies,inquiries,jobValues,twoJobRevenue,explanations,capacityNotes,dialog,photo,full,caption,close,toggle,message};
}
(async()=>{
 let checks=0;
 const pass=label=>{checks++;console.log('PASS: '+label);};
 const h=harness();
 assert.deepEqual(h.ready,[{data:{type:'bmt-presentation-ready'},origin:'https://crm.example'}]);
 const allowed={origin:'https://crm.example',source:h.parent,data:{type:'bmt-presentation-context',leadId:1931,service:'Site preparation',area:'Wendell',job_value:'15000',inquiry:'Project details and quote request.'}};
 const initialHeadline=h.headlines[0].textContent;
 for(const rejected of [
  {...allowed,origin:'https://untrusted.example'},
  {...allowed,source:{}},
  {...allowed,data:{...allowed.data,leadId:1932}},
  {...allowed,data:{...allowed.data,type:'some-other-message'}}
 ]) h.windowEvents.message(rejected);
 assert(h.services.every(node=>node.textContent==='Driveway grading'));
 assert(h.areas.every(node=>node.textContent==='Raleigh'));
 assert.equal(h.headlines[0].textContent,initialHeadline);
 h.windowEvents.message(allowed);
 assert(h.services.every(node=>node.textContent==='Site preparation'));
 assert(h.areas.every(node=>node.textContent==='Wendell'));
 assert(h.headlines.every(node=>node.textContent==='Have a project in mind?'));
 assert(h.adServices.every(node=>node.textContent==='Site preparation'));
 assert(h.adBodies.every(node=>/site preparation/i.test(node.textContent)&&/Wendell/.test(node.textContent)));
 assert(h.inquiries.every(node=>node.textContent==='Project details and quote request.'));
 pass('presentation context requires its same-origin opener and rendered prospect');

 assert(h.jobValues.every(node=>/\$15,000/.test(node.textContent)));
 assert(h.twoJobRevenue.every(node=>/\$30,000/.test(node.textContent)));
 assert(h.explanations.every(node=>/two/i.test(node.textContent)&&/six/i.test(node.textContent)&&/before costs/i.test(node.textContent)));
 h.message({service:'Stamped patios',area:'cary',job_value:'12-25k\n3k'});
 assert(h.headlines.every(node=>node.textContent==='Have a project in mind?'));
 assert(h.adServices.every(node=>node.textContent==='Stamped patios'));
 assert(h.adBodies.every(node=>/Stamped patios/.test(node.textContent)&&/Cary/.test(node.textContent)));
 assert(h.jobValues.every(node=>/\$12,000/.test(node.textContent)&&/\$25,000/.test(node.textContent)));
 assert(h.twoJobRevenue.every(node=>/\$24,000/.test(node.textContent)&&/\$50,000/.test(node.textContent)));
 assert(h.twoJobRevenue.every(node=>!(/\$6,000|\$30,000|\$3,000/.test(node.textContent))));
 pass('preferred projects and typical job range update the ad and exact two-job example');

 const beforeBlank={service:h.services[0].textContent,area:h.areas[0].textContent,headline:h.headlines[0].textContent,job:h.jobValues[0].textContent,revenue:h.twoJobRevenue[0].textContent};
 h.message({service:{unsafe:'value'},area:{unsafe:'value'},job_value:null,capacity:[],inquiry:37});
 assert.equal(h.services[0].textContent,beforeBlank.service);
 assert.equal(h.areas[0].textContent,beforeBlank.area);
 assert.equal(h.headlines[0].textContent,beforeBlank.headline);
 assert.equal(h.jobValues[0].textContent,beforeBlank.job);
 assert.equal(h.twoJobRevenue[0].textContent,beforeBlank.revenue);
 pass('malformed typed fields preserve the last prepared campaign');

 h.message({job_value:''});
 assert(h.jobValues.every(node=>/confirm/i.test(node.textContent)));
 assert(h.twoJobRevenue.every(node=>/confirm/i.test(node.textContent)));
 assert(h.twoJobRevenue.every(node=>!(/\$24,000|\$30,000|\$50,000/.test(node.textContent))));
 h.message({job_value:'8k / 10k / 12k'});
 assert(h.jobValues.every(node=>/confirm/i.test(node.textContent)));
 assert(h.twoJobRevenue.every(node=>/confirm/i.test(node.textContent)));
 pass('cleared or ambiguous job values remove stale revenue figures');

 h.message({service:'  <img src=x onerror=alert(1)> \n grading  ',area:'A'.repeat(300),inquiry:'<b>Actual project scope</b>'});
 assert(h.services.every(node=>node.textContent==='<img src=x onerror=alert(1)> grading'));
 assert(h.areas.every(node=>node.textContent==='A'.repeat(200)));
 assert(h.inquiries.every(node=>node.textContent==='<b>Actual project scope</b>'));
 pass('supplied text is normalized, bounded and rendered as literal text');

 const cold=harness({initialText:'{ malformed JSON',opener:false});
 assert.equal(cold.services[0].textContent,'Driveway grading');
 assert.equal(cold.jobValues[0].textContent,'$15,000 USD');
 assert.equal(cold.twoJobRevenue[0].textContent,'$30,000 USD');
 const foreign=harness({initialContext:{leadId:1932,service:'Other company work',job_value:'99999'},opener:false});
 assert.equal(foreign.services[0].textContent,'Driveway grading');
 assert.equal(foreign.twoJobRevenue[0].textContent,'$30,000 USD');
 const known=harness({initialContext:{leadId:1931,trade:'Concrete',service:'Concrete patios',area:'cary, wendel',knownAreas:['Cary','Wendell'],job_value:'15000',capacity:'one'}});
 assert(known.areas.every(node=>node.textContent==='Cary, Wendell'));
 assert(known.headlines.every(node=>node.textContent==='Have a project in mind?'));
 assert(known.adServices.every(node=>node.textContent==='Concrete patios'));
 assert(known.capacityNotes.every(node=>/capacity/i.test(node.textContent)));
 pass('initial context builds the plan while invalid or wrong-prospect JSON leaves server content intact');

 h.photo.listeners.click();assert.equal(h.full.src,h.photo.dataset.photo);assert.equal(h.full.alt,h.photo.dataset.caption);assert.equal(h.caption.textContent,h.photo.dataset.caption);assert.equal(h.dialog.opens,1);
 h.dialog.listeners.click({target:h.dialog,clientX:200,clientY:200});assert.equal(h.dialog.closes,0);
 h.dialog.listeners.click({target:h.full,clientX:10,clientY:10});assert.equal(h.dialog.closes,0);
 h.dialog.listeners.click({target:h.dialog,clientX:10,clientY:10});assert.equal(h.dialog.closes,1);
 h.close.listeners.click();assert.equal(h.dialog.closes,2);
 pass('project photos enlarge with captions and close only through intended controls');

 await h.toggle.listeners.click();assert.equal(h.document.fullscreenElement,h.document.documentElement);assert.equal(h.toggle.textContent,'Exit full screen');
 await h.toggle.listeners.click();assert.equal(h.document.fullscreenElement,null);assert.equal(h.toggle.textContent,'Full screen');
 h.document.documentElement.requestFullscreen=async()=>{throw Error('Browser denied full screen');};await h.toggle.listeners.click();assert.equal(h.toggle.textContent,'Full screen unavailable');
 const unsupported=harness({opener:false,fullscreen:false});assert.equal(unsupported.toggle.hidden,true);assert.equal(unsupported.ready.length,0);
 pass('full screen toggles, handles refusal, and hides when unsupported');
 console.log(`PASS: ${checks} presentation UI checks`);
})().catch(error=>{console.error(error);process.exitCode=1;});
