'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vision = require('../crm_static/vision.js');

const initial = vision.compute();
assert.equal(initial.newClients, 25);
assert.equal(initial.selectedMonth, 'Jan 2027');
assert.equal(initial.rampMonths[0].clients, 25);
assert.equal(initial.rampMonths[0].mrr, 75000);
assert.equal(initial.churned, 0);
assert.equal(initial.netAdds, 25);
assert.equal(initial.held, 84);
assert.equal(initial.booked, 112);
assert.equal(initial.dials, 2240);
assert.equal(initial.value, 108000000);

const may = vision.compute({month: 5});
assert.equal(may.newClients, 40);
assert(Math.abs(may.selectedMrr - 363237.372) < .001);
const december = vision.compute({month: 12});
assert.equal(december.newClients, 300);
assert.equal(december.held, 1000);
assert.equal(december.booked, 1334);
assert.equal(december.dials, 26680);
assert(Math.abs(december.rampClients - 1080.5219016833857) < 1e-9);
assert(december.rampMonths.slice(0, 11).every(month => month.grossNew < 300));

const custom = vision.compute({month: 1, newClients: 300});
assert.equal(custom.acquisitionContext, 'Custom goal for Jan 2027');
assert.deepEqual(custom.rampMonths, initial.rampMonths);
assert.equal(vision.compute({fee: 3300}).rampMonths[0].mrr, 82500);
assert(vision.compute({churn: 5}).rampClients < initial.rampClients);
assert.equal(vision.compute({month: 1, cac: 1000}).overheadBudget, -2500);
assert.equal(vision.compute({cac: 0}).acquisitionSpend, 0);
assert.equal(vision.compute({cac: ''}).acquisitionSpend, null);

class Element {
  constructor(tag, document) { this.tagName=tag; this.ownerDocument=document; this.children=[]; this.attrs={}; this.handlers={}; this.textContent=''; }
  setAttribute(key,value) { this.attrs[key]=String(value); }
  getAttribute(key) { return this.attrs[key] || null; }
  hasAttribute(key) { return key === 'value'; }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children=items; }
  addEventListener(type,handler) { this.handlers[type]=handler; }
  removeEventListener(type) { delete this.handlers[type]; }
  getBoundingClientRect() { return {width:260}; }
}
const document = {defaultView:{}, createElement:tag=>new Element(tag,document), createElementNS:(_,tag)=>new Element(tag,document)};
const page = new Element('main',document), elements={};
const fields={clients:1000,fee:3000,margin:30,multiple:10,month:1,new:25,churn:2,cac:''};
for (const [key,value] of Object.entries(fields)) {
  const input=new Element('input',document); input.value=String(value);input.min='';input.max='';elements['#vision-'+key]=input;
}
for(const id of ['vision-growth-chart','vision-ramp-table']) elements['#'+id]=new Element('div',document);
const output=new Element('strong',document);output.setAttribute('data-vision-output','newClients');
page.querySelector=selector=>elements[selector] || null;
page.querySelectorAll=selector=>selector==='[data-vision-output]'?[output]:[];
document.querySelector=selector=>selector==='#vision-page'?page:null;
const binding=vision.bind(document);
const chart=elements['#vision-growth-chart'];
const description=()=>chart.children.find(item=>item.tagName==='desc').textContent;
assert(description().includes('January targets 25 active clients'));
assert(description().includes('first reach 300 in December'));
assert(chart.children.some(item=>item.tagName==='text'&&item.textContent==='Jan'));
assert(!chart.children.some(item=>item.tagName==='text'&&item.textContent==='300'));
assert.equal(elements['#vision-ramp-table'].children[0].children[1].textContent,'25');
elements['#vision-month'].value='12';elements['#vision-month'].handlers.change();
assert.equal(elements['#vision-new'].value,'300');
assert.equal(output.textContent,'300');
assert(description().includes('January targets 25 active clients'));
elements['#vision-month'].value='1';elements['#vision-month'].handlers.change();
assert.equal(elements['#vision-new'].value,'25');
assert.equal(output.textContent,'25');
binding.destroy();

const template=fs.readFileSync('crm_templates/crm.html','utf8');
assert(template.indexOf('id="vision-roadmap"')<template.indexOf('2. Work backwards from the exit'));
assert(!template.includes('id="vision-growth-table"'));
assert(!/id="vision-new"[^>]*value="300"/.test(template));
assert.equal((template.match(/vision-prose-table/g)||[]).length,5);
assert(template.includes('data-label="Hiring and delegation priority"'));
assert(template.includes('class="vision-scroll-hint"'));
assert(template.includes('role="region"'));
assert(template.includes('tabindex="0"'));
console.log('Vision launch ramp, month switching, mobile chart and table-label regressions passed.');
