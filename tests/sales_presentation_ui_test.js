'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('crm_static/sales_presentation.js', 'utf8');
const campaignSource = fs.readFileSync('crm_static/campaign_plan.js', 'utf8');
function harness({opener = true, fullscreen = true, initialContext, initialText, fetcher} = {}) {
 const windowEvents = {}, documentEvents = {}, ready = [];
 class Element {
  constructor(text = '') { this.textContent = text; this.listeners = {}; this.dataset = {}; }
  addEventListener(name, handler) { this.listeners[name] = handler; }
  removeAttribute(name) { delete this[name]; }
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
 const inquiries = [new Element('Project, location, budget and contact details.')], jobValues = [new Element('$15,000 USD')], twoJobRevenue = [new Element('$30,000 USD')], threeJobRevenue = [new Element('$45,000 USD')], explanations = [new Element('Potential gross revenue before costs.')], capacityNotes = [new Element('')];
 const multiples = {twoLow:[new Element('7.7×')],twoHigh:[new Element('6.7×')],threeLow:[new Element('11.5×')],threeHigh:[new Element('10×')]};
 const hero = new Element(), placeholder = new Element();hero.src='/api/leads/1931/presentation-photos/'+'a'.repeat(32);hero.hidden=false;placeholder.hidden=true;
 const nodes = {'[data-prospect-photo]':hero,'[data-prospect-photo-placeholder]':placeholder,'#photo-dialog':dialog,'#photo-full':full,'#photo-caption':caption,'#photo-close':close,'#present-toggle':toggle,
  '#campaign-context':new Element(initialText === undefined ? JSON.stringify(initial) : initialText)};
 const groups = {'[data-photo]':[photo],'[data-prospect-service]':services,'[data-prospect-area]':areas,
  '[data-campaign-headline]':headlines,'[data-campaign-services]':adServices,'[data-campaign-ad-body]':adBodies,'[data-prospect-inquiry]':inquiries,
  '[data-job-value]':jobValues,'[data-two-job-revenue]':twoJobRevenue,'[data-three-job-revenue]':threeJobRevenue,
  '[data-two-spend-low-multiple]':multiples.twoLow,'[data-two-spend-high-multiple]':multiples.twoHigh,
  '[data-three-spend-low-multiple]':multiples.threeLow,'[data-three-spend-high-multiple]':multiples.threeHigh,
  '[data-revenue-explanation]':explanations,'[data-capacity-note]':capacityNotes};
 const parent = {postMessage:(data,origin)=>ready.push({data:JSON.parse(JSON.stringify(data)),origin})};
 const document = {
  body:{dataset:{leadId:'1931'}},documentElement:{},fullscreenElement:null,
  querySelector:selector=>nodes[selector] || null,querySelectorAll:selector=>groups[selector]||[],getElementById:id=>nodes['#'+id]||null,
  addEventListener:(name,handler)=>documentEvents[name]=handler,
  exitFullscreen:async()=>{document.fullscreenElement=null;documentEvents.fullscreenchange();}
 };
 if(fullscreen)document.documentElement.requestFullscreen=async()=>{document.fullscreenElement=document.documentElement;documentEvents.fullscreenchange();};
 const window = {fetch:fetcher,opener:opener?parent:null,addEventListener:(name,handler)=>windowEvents[name]=handler};
 const sandbox={document,window,location:{origin:'https://crm.example'}};
 vm.createContext(sandbox);vm.runInContext(campaignSource,sandbox);sandbox.BMTCampaign=window.BMTCampaign;vm.runInContext(source,sandbox);
 const message=data=>windowEvents.message({origin:'https://crm.example',source:parent,data:{type:'bmt-presentation-context',leadId:1931,...data}});
 return {windowEvents,documentEvents,ready,parent,document,hero,placeholder,services,areas,headlines,adServices,adBodies,inquiries,jobValues,twoJobRevenue,threeJobRevenue,multiples,explanations,capacityNotes,dialog,photo,full,caption,close,toggle,message};
}
(async()=>{
 let checks=0;
 const pass=label=>{checks++;console.log('PASS: '+label);};
 const requests=[];
 const photoHarness=harness({fetcher:(path,options)=>new Promise(resolve=>requests.push({path,options,resolve}))});
 photoHarness.windowEvents.message({origin:'https://untrusted.example',source:photoHarness.parent,data:{type:'bmt-presentation-context',leadId:1931}});
 assert.equal(requests.length,0);
 photoHarness.message({});photoHarness.message({});
 assert.equal(requests.length,2);assert(requests.every(r=>r.path==='/api/leads/1931/presentation-data'&&r.options.cache==='no-store'&&!r.options.method));
 const savedPhoto={creative_ready:true,url:'/api/leads/1931/presentation-photos/'+'b'.repeat(32),caption:'Their graded driveway'};
 const settle=()=>new Promise(resolve=>setImmediate(resolve));
 requests[1].resolve({ok:true,json:async()=>({photos:[savedPhoto]})});await settle();
 assert.equal(photoHarness.hero.src,savedPhoto.url);assert.equal(photoHarness.hero.alt,savedPhoto.caption);assert.equal(photoHarness.hero.hidden,false);assert.equal(photoHarness.placeholder.hidden,true);
 requests[0].resolve({ok:true,json:async()=>({photos:[]})});await settle();
 assert.equal(photoHarness.hero.src,savedPhoto.url,'An older photo response cannot replace a newer saved selection');
 photoHarness.message({photo:'/sales-presentation/assets/bmdw-messenger-creative.png'});
 requests[2].resolve({ok:true,json:async()=>({photos:[{creative_ready:true,url:'/sales-presentation/assets/bmdw-messenger-creative.png'},{creative_ready:true,url:'/api/leads/1932/presentation-photos/'+'a'.repeat(32)}]})});await settle();
 assert.equal(photoHarness.hero.hidden,true);assert.equal(photoHarness.hero.src,undefined);assert.equal(photoHarness.placeholder.hidden,false);
 photoHarness.message({});requests[3].resolve({ok:false});await settle();assert.equal(photoHarness.placeholder.hidden,false);
 pass('Refresh reads this prospect’s current saved photo, rejects BMDW and other-prospect images, and ignores stale reads');
 const h=harness();
 assert.deepEqual(h.ready,[{data:{type:'bmt-presentation-ready'},origin:'https://crm.example'}]);
 const allowed={origin:'https://crm.example',source:h.parent,data:{type:'bmt-presentation-context',leadId:1931,service:'Site preparation',area:'Wendell',job_value:'15000',inquiry:'Project details and quote request.'}};
 const initialHeadline=h.headlines[0].textContent;
 const outcome=()=>[...h.jobValues,...h.twoJobRevenue,...h.threeJobRevenue,...Object.values(h.multiples).flat()].map(node=>node.textContent);
 const initialOutcome=outcome();
 for(const rejected of [
  {...allowed,origin:'https://untrusted.example'},
  {...allowed,source:{}},
  {...allowed,data:{...allowed.data,leadId:1932}},
  {...allowed,data:{...allowed.data,type:'some-other-message'}}
 ]) h.windowEvents.message(rejected);
 assert(h.services.every(node=>node.textContent==='Driveway grading'));
 assert(h.areas.every(node=>node.textContent==='Raleigh'));
 assert.equal(h.headlines[0].textContent,initialHeadline);
 assert.deepEqual(outcome(),initialOutcome,'Rejected origins, senders, prospect IDs and message types cannot change either close scenario');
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
 assert(h.threeJobRevenue.every(node=>node.textContent==='$45,000 USD'));
 assert.deepEqual(Object.fromEntries(Object.entries(h.multiples).map(([key,nodes])=>[key,nodes[0].textContent])),{twoLow:'7.7×',twoHigh:'6.7×',threeLow:'11.5×',threeHigh:'10×'});
 assert(h.explanations.every(node=>/two/i.test(node.textContent)&&/three/i.test(node.textContent)&&/six/i.test(node.textContent)&&/before costs/i.test(node.textContent)&&/\$3,000 USD management fee/.test(node.textContent)&&/not a prediction/.test(node.textContent)));
 pass('two and three closes divide gross revenue by $3,900/$4,500 total marketing cost including the full management fee');
 h.message({service:'Stamped patios',area:'cary',job_value:'12-25k\n3k'});
 assert(h.headlines.every(node=>node.textContent==='Have a project in mind?'));
 assert(h.adServices.every(node=>node.textContent==='Stamped patios'));
 assert(h.adBodies.every(node=>/Stamped patios/.test(node.textContent)&&/Cary/.test(node.textContent)));
 assert(h.jobValues.every(node=>/\$12,000/.test(node.textContent)&&/\$25,000/.test(node.textContent)));
 assert(h.twoJobRevenue.every(node=>/\$24,000/.test(node.textContent)&&/\$50,000/.test(node.textContent)));
 assert(h.threeJobRevenue.every(node=>node.textContent==='$36,000–$75,000 USD'));
 assert.deepEqual(Object.fromEntries(Object.entries(h.multiples).map(([key,nodes])=>[key,nodes[0].textContent])),{twoLow:'6.2×–12.8×',twoHigh:'5.3×–11.1×',threeLow:'9.2×–19.2×',threeHigh:'8×–16.7×'});
 assert(h.twoJobRevenue.every(node=>!(/\$6,000|\$30,000|\$3,000/.test(node.textContent))));
 pass('typical job ranges update both close scenarios and every spend multiple without averaging a separate minimum');
 h.message({job_value:'8-20k\n3k'});
 assert.equal(h.twoJobRevenue[0].textContent,'$16,000–$40,000 USD');
 assert.equal(h.threeJobRevenue[0].textContent,'$24,000–$60,000 USD');
 assert.deepEqual(Object.fromEntries(Object.entries(h.multiples).map(([key,nodes])=>[key,nodes[0].textContent])),{twoLow:'4.1×–10.3×',twoHigh:'3.6×–8.9×',threeLow:'6.2×–15.4×',threeHigh:'5.3×–13.3×'});
 pass('an $8,000–$20,000 range uses total marketing costs for both closing scenarios');

 const beforeBlank={service:h.services[0].textContent,area:h.areas[0].textContent,headline:h.headlines[0].textContent,outcome:outcome()};
 h.message({service:{unsafe:'value'},area:{unsafe:'value'},job_value:null,capacity:[],inquiry:37});
 assert.equal(h.services[0].textContent,beforeBlank.service);
 assert.equal(h.areas[0].textContent,beforeBlank.area);
 assert.equal(h.headlines[0].textContent,beforeBlank.headline);
 assert.deepEqual(outcome(),beforeBlank.outcome);
 pass('malformed typed fields preserve the last prepared campaign');

 for(const value of ['', '8k / 10k / 12k', 'minimum 3k', 'CAD 15000']){
  h.message({job_value:'15000'});h.message({job_value:value});
  assert(outcome().every(text=>/confirm/i.test(text)),`Invalid value ${JSON.stringify(value)} must clear all revenue and multiple outputs`);
  assert(outcome().every(text=>!/[\d$×]/.test(text)),'No stale amount or multiple can remain in either card');
 }
 pass('cleared, ambiguous, minimum-only and non-USD values clear both revenue cards and all multiples');

 h.message({service:'larger grading projects',area:'wendel',job_value:'15000',capacity:'3'});
 assert(h.services.every(node=>node.textContent==='Grading'));assert(h.adServices.every(node=>node.textContent==='Grading'));
 assert(h.adBodies.every(node=>node.textContent==='Grading in Wendell. Tell us about your project and request a quote.'));
 assert(h.capacityNotes.every(node=>node.hidden&&node.textContent===''));
 h.message({service:'',area:'',job_value:''});
 assert(h.services.every(node=>node.textContent==='Excavation projects'));
 assert(h.areas.every(node=>node.textContent==='Service area to confirm'));
 assert(h.adBodies.every(node=>!(/Wendell|Raleigh|larger/i.test(node.textContent))));
 assert(outcome().every(text=>/confirm/i.test(text)));
 pass('owner growth phrasing becomes natural service copy and cleared worksheet fields remove stale copy');

 h.message({service:'  <img src=x onerror=alert(1)> \n grading  ',area:'A'.repeat(300),inquiry:'<b>Actual project scope</b>'});
 assert(h.services.every(node=>node.textContent==='Grading'));
 assert(h.areas.every(node=>node.textContent==='A'.repeat(200)));
 assert(h.inquiries.every(node=>node.textContent==='Actual project scope'));
 pass('supplied markup is stripped, bounded and rendered only through safe text properties');

 const cold=harness({initialText:'{ malformed JSON',opener:false});
 assert.equal(cold.services[0].textContent,'Driveway grading');
 assert.equal(cold.jobValues[0].textContent,'$15,000 USD');
 assert.equal(cold.twoJobRevenue[0].textContent,'$30,000 USD');
 assert.equal(cold.threeJobRevenue[0].textContent,'$45,000 USD');
 assert.equal(cold.multiples.threeHigh[0].textContent,'10×');
 const foreign=harness({initialContext:{leadId:1932,service:'Other company work',job_value:'99999'},opener:false});
 assert.equal(foreign.services[0].textContent,'Driveway grading');
 assert.equal(foreign.twoJobRevenue[0].textContent,'$30,000 USD');
 assert.equal(foreign.threeJobRevenue[0].textContent,'$45,000 USD');
 assert.equal(foreign.multiples.twoLow[0].textContent,'7.7×');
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
