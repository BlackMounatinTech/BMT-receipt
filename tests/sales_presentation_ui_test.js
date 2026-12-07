'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = name => fs.readFileSync('crm_static/' + name + '.js', 'utf8');

class Node {
  constructor() {
    this.textContent = '';
    this.handlers = {};
    this.hidden = false;
  }
  addEventListener(name, fn) { this.handlers[name] = fn; }
  getAttribute(name) { return this[name]; }
  hasAttribute(name) { return this[name] !== undefined; }
  removeAttribute(name) { delete this[name]; }
  set innerHTML(value) { throw Error('Presentation must use text-only rendering'); }
}

function harness({opener = true, initial = {}, fetcher} = {}) {
  const nodes = {};
  const el = id => nodes[id] ||= new Node();
  const leadId = '1931';
  el('campaign-context').textContent = JSON.stringify({leadId:1931,company:'Grading Co',
    service:'Driveway grading',area:'Wendell',trade:'Excavation',knownAreas:['Cary','Wendell'], ...initial});
  el('advertiser').textContent = 'Grading Co';
  const imageLink = new Node(), thumbnail = new Node();
  imageLink.href = '/sales-presentation/assets/photo.jpg';
  thumbnail.alt = 'Completed wall';
  imageLink.querySelector = () => thumbnail;
  el('photo-viewer').showModal = () => { el('photo-viewer').open = true; };
  el('photo-viewer').close = () => { el('photo-viewer').open = false; };
  const document = new Node(), window = new Node(), ready = [];
  document.body = {dataset:{leadId}};
  document.documentElement = {requestFullscreen:async () => { document.fullscreenElement = true; document.handlers.fullscreenchange(); }};
  document.exitFullscreen = async () => { document.fullscreenElement = false; document.handlers.fullscreenchange(); };
  document.getElementById = el;
  document.querySelectorAll = () => [imageLink];
  const origin = 'https://crm.example';
  const parent = {postMessage:(msg,to) => ready.push([msg.type,to])};
  window.opener = opener ? parent : null;
  const sandbox = {document,window,location:{origin},fetch:fetcher || (async () => ({ok:false}))};
  vm.createContext(sandbox);
  vm.runInContext(source('campaign_plan'),sandbox);
  vm.runInContext(source('sales_presentation'),sandbox);
  function message(data, envelope={}) {
    window.handlers.message({source:parent,origin,data:{type:'bmt-presentation-context',leadId,...data},...envelope});
  }
  return {el,document,window,imageLink,message,ready};
}

async function run() {
  const h = harness({initial:{low:'999',high:'2999'}});
  assert.deepEqual(h.ready,[['bmt-presentation-ready','https://crm.example']]);
  assert(h.el('numbers-detail').hidden, 'An open call must never show prices from a prior meeting at startup');
  for (const [data, envelope] of [
    [{leadId:999},{}], [{type:'untrusted'},{}], [{},{origin:'https://other.example'}], [{},{source:{}}]
  ]) {
    h.message({job_value:'15000',...data},envelope);
    assert(h.el('numbers-detail').hidden);
  }
  h.message({service:'larger grading projects',area:'wendel',job_value:'8-20k\n3k'});
  assert.equal(h.el('ad-copy').textContent, 'Grading in Wendell. Tell us about your project and request a quote.');
  const val = id => h.el(id).textContent;
  assert.equal(val('gross-range'),'$16,000–$40,000');
  assert.equal(val('launch-all'),'3.6×–8.9×');
  assert.equal(val('later-ad'),'17.8×–44.4×');
  assert.equal(val('later-all'),'4.1×–10.3×');
  assert.equal(val('later-cost'),'$3,900');
  h.el('wins').value='3'; h.el('wins').handlers.change();
  assert.equal(val('gross-range'),'$24,000–$60,000');
  h.el('wins').value='0'; h.el('wins').handlers.change();
  assert.equal(val('gross-range'),'$0');
  assert.equal(val('launch-all'),'0×');
  h.message({low:8000,high:20000,count:1,adSpend:1200,contribution:3000});
  assert.equal(val('gross-range'),'$8,000–$20,000');
  assert.equal(val('later-cost'),'$4,200');
  assert.equal(val('later-all'),'1.9×–4.8×');
  assert.match(val('contribution'),/falls short.*\$1,500/);
  h.message({low:20000,high:8000,job_value:'42k'});
  assert(h.el('numbers-detail').hidden);
  for (const value of ['', 'minimum 3k', 'CAD 15000', '8k / 9k / 10k']) {
    h.message({job_value:'15000'}); h.message({job_value:value});
    assert(h.el('numbers-detail').hidden);
    assert(!h.el('numbers-blank').hidden);
  }
  const direct = harness({opener:false,initial:{low:'8000',high:'20000',adSpend:'1500',count:'1'}});
  assert.equal(direct.el('gross-range').textContent,'$8,000–$20,000');
  assert.equal(direct.el('later-cost').textContent,'$4,500');
  assert.deepEqual(direct.ready,[]);
  h.imageLink.handlers.click({preventDefault(){}});
  assert(h.el('photo-viewer').open);
  assert.equal(h.el('full-photo').alt,'Completed wall');
  h.el('close-photo').handlers.click();
  assert(!h.el('photo-viewer').open);
  await h.el('present-toggle').handlers.click();
  assert.equal(val('present-toggle'),'Exit full screen');
  await h.el('present-toggle').handlers.click();
  assert.equal(val('present-toggle'),'Full screen');

  const requests=[];
  const p=harness({fetcher:(url,options)=>new Promise(resolve=>requests.push({url,options,resolve}))});
  p.message({});p.message({});
  assert(requests.every(r=>r.url==='/api/leads/1931/presentation-data' && r.options.cache==='no-store' && !r.options.method));
  const own='/api/leads/1931/presentation-photos/'+'b'.repeat(32);
  const settle=()=>new Promise(resolve=>setImmediate(resolve));
  requests[1].resolve({ok:true,json:async()=>({photos:[{creative_ready:true,url:own,caption:'Job photo'}]})});
  await settle();
  assert.equal(p.el('project-photo').src,own);
  requests[0].resolve({ok:true,json:async()=>({photos:[]})});
  await settle();
  assert.equal(p.el('project-photo').src,own);
  p.message({photo:'/sales-presentation/assets/fake.jpg'});
  requests[2].resolve({ok:true,json:async()=>({photos:[{creative_ready:true,url:own.replace('1931','123')},{creative_ready:true,url:'/sales-presentation/assets/fake.jpg'}]})});
  await settle();
  assert.equal(p.el('project-photo').src,undefined);
  assert(p.el('project-photo').hidden);
  assert(!p.el('missing-photo').hidden);
  console.log('Presentation checks passed: trusted CRM handoff, adjustable wins, saved values, ad copy, scoped photos, and fullscreen.');
}
run().catch(error => {console.error(error);process.exitCode=1;});
