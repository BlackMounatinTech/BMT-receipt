/* Shared, read-only campaign copy and illustrative job-value maths. */
(() => {
 'use strict';
 const MAX_JOB_VALUE=10000000;
 const clean=(value,limit=200)=>typeof value==='string'?value.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g,'').trim().replace(/\s+/g,' ').slice(0,limit):'';
 const jobValueText=value=>typeof value==='number'?String(value):typeof value==='string'?value.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g,'').replace(/\r\n?/g,'\n').split('\n').map(line=>line.trim().replace(/[ \t]+/g,' ')).join('\n').trim().slice(0,500):'';
 const typical=/\b(?:typical(?:ly)?|average|avg|usually|normal|standard)(?=\b|\d)/i;
 const minimum=/\b(?:minimum|min|smallest|floor)(?=\b|\d)/i;
 const amountPattern=/\d+(?:,\d{3})*(?:\.\d+)?\s*[km]?/gi;
 const empty=(kind,reason)=>({low:null,high:null,kind,reason});
 const valid=value=>Number.isFinite(value)&&value>0&&value<=MAX_JOB_VALUE;
 function parseJobValue(value){
  if(typeof value==='number')return valid(value)?{low:value,high:value,kind:'single',reason:''}:empty('ambiguous','Confirm a positive typical job value.');
  if(typeof value!=='string'||!value.trim())return empty('missing','Confirm the typical job value.');
  const raw=value.slice(0,1000).replace(/[\u2010-\u2015\u2212]/g,'-');
  const lines=raw.split(/\r?\n/).map(line=>line.trim()).filter(Boolean);
  let candidate='';
  // Explicit typical/average labels take precedence, even when a minimum is
  // written first. A later unlabelled line is never averaged into line one.
  for(const line of lines){
   const marker=typical.exec(line);if(!marker||!/\d/.test(line))continue;
   const before=line.slice(0,marker.index),after=line.slice(marker.index+marker[0].length);
   const precedingClause=before.split(/;|,(?!\d{3}(?:\D|$))/).pop();
   candidate=/\d[\d,.]*\s*[km]?\s*$/i.test(precedingClause)&&!minimum.test(precedingClause)?precedingClause:/\d/.test(after)?after:line;break;
  }
  if(!candidate)candidate=lines.find(line=>/\d/.test(line)&&!minimum.test(line.slice(0,(line.search(/\d/)+1))))||'';
  if(!candidate)return empty('missing','Only a minimum or no typical job value was provided.');
  // "15k, 3k minimum" and "15k, minimum 3k" both keep the typical value.
  candidate=candidate.replace(/[,;/]\s*(?:\$\s*)?\d[\d,.]*\s*[km]?\s*(?:minimum|min|smallest)\b.*$/i,'');
  const min=minimum.exec(candidate);
  if(min){
   const before=candidate.slice(0,min.index),after=candidate.slice(min.index+min[0].length);
   if(!/\d/.test(after)&&!/[;,/]/.test(before))return empty('missing','Only a minimum was provided; confirm the typical job value.');
   candidate=before;
  }
  if(/(?:\bCAD\b|\bCA\s*\$|\bC\s*\$|\bEUR\b|\bGBP\b|[€£])/i.test(candidate))return empty('currency','Confirm the typical job value in USD.');
  if(/\b(?:from|starting|at least|up to|maximum|max|under|over|less than|more than)\b|[%+]/i.test(candidate))return empty('ambiguous','Confirm the typical job value rather than a minimum or maximum.');
  const matches=[...candidate.matchAll(amountPattern)];
  if(!matches.length)return empty('missing','Confirm the typical job value.');
  if(matches.length>2)return empty('ambiguous','Confirm one typical job value or a clear low-to-high range.');
  const values=matches.map(match=>{
   const text=match[0].trim();const suffix=/[km]$/i.exec(text)?.[0].toLowerCase()||'';
   return {number:Number(text.replace(/[\s,km]/gi,'')),suffix};
  });
  if(/-\s*$/.test(candidate.slice(0,matches[0].index)))return empty('ambiguous','Confirm a positive typical job value.');
  if(values.length===2){
   const between=candidate.slice(matches[0].index+matches[0][0].length,matches[1].index).replace(/\bUSD\b|US\s*\$|\$/gi,'').trim();
   if(!/^(?:-|to)$/i.test(between)&&!(/^and$/i.test(between)&&/\bbetween\b/i.test(candidate.slice(0,matches[0].index))))return empty('ambiguous','Confirm whether those values are a range.');
   if(!values[0].suffix&&values[1].suffix&&values[0].number<1000)values[0].suffix=values[1].suffix;
   if(!values[1].suffix&&values[0].suffix&&values[1].number<1000)values[1].suffix=values[0].suffix;
  }
  const numbers=values.map(row=>row.number*(row.suffix==='k'?1000:row.suffix==='m'?1000000:1));
  const low=numbers[0],high=numbers[numbers.length-1];
  if(!valid(low)||!valid(high)||high<low)return empty('ambiguous','Confirm a positive, ordered typical job-value range.');
  return {low,high,kind:low===high?'single':'range',reason:''};
 }
 const money=value=>new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',minimumFractionDigits:Number.isInteger(value)?0:2,maximumFractionDigits:2}).format(value);
 const moneyRange=(low,high)=>low===high?`${money(low)} USD`:`${money(low)}–${money(high)} USD`;
 function workCopy(value,trade){
  const normalized=clean(value).replace(/\b(?:resideantal|residental)\b/gi,'residential').replace(/\bsite\s*prep\b/gi,'site preparation');
  const fallback={Excavation:'Excavation and site preparation',Concrete:'Concrete projects',Landscaping:'Landscaping projects',Carpentry:'Deck and fence projects'}[trade]||'Your next project';
  const work=normalized||fallback;
  return work.charAt(0).toUpperCase()+work.slice(1);
 }
 function areaCopy(value,knownAreas){
  const known=(Array.isArray(knownAreas)?knownAreas:typeof knownAreas==='string'?knownAreas.split(/[,;\n]/):[]).slice(0,30).map(value=>clean(value)).filter(Boolean);
  return clean(value).split(/[,;·]/).map(part=>{
   const place=part.trim();if(!place)return '';
   const lower=place.toLowerCase();
   let canonical=known.find(item=>item.trim().toLowerCase()===lower);
   // Only repair a shortened spelling when one supplied, verified place is
   // the unique match. No city is inferred from trade, company or price.
   if(!canonical&&lower.length>=4){const matches=known.filter(item=>item.trim().toLowerCase().startsWith(lower)&&item.trim().length===place.length+1);if(matches.length===1)canonical=matches[0];}
   return canonical?canonical.trim():place.replace(/\b[a-z]/g,char=>char.toUpperCase());
  }).filter(Boolean).join(', ').slice(0,200);
 }
 function headlineCopy(work){
  const singular=value=>value.trim().replace(/^(?:more|new)\s+/i,'').replace(/\s+(?:projects?|jobs?|work)$/i,'').replace(/\bpatios\b/gi,'patio').replace(/\bdriveways\b/gi,'driveway').replace(/\bfoundations\b/gi,'foundation').replace(/\bdecks\b/gi,'deck').replace(/\bfences\b/gi,'fence').replace(/\bwalls\b/gi,'wall').replace(/\bslabs\b/gi,'slab').replace(/\brepairs\b/gi,'repair').replace(/\bwalkways\b/gi,'walkway');
  const parts=work.split(/[,;\n]|\s+and\s+/i).map(singular).filter(Boolean).slice(0,2);
  const phrase=parts.join(' or ').toLowerCase();
  if(!phrase||phrase==='your next'||phrase.length>85||/[<>]/.test(phrase))return 'Have a project in mind?';
  const article=/^(?:excavation|asphalt|outdoor|addition|irrigation)\b/i.test(phrase)?'an':'a';
  return `Have ${article} ${phrase} project in mind?`;
 }
 function capacityCount(value){
  const text=clean(value,160).toLowerCase();
  if(!text||/%/.test(text))return null;
  const words={none:0,zero:0,one:1,two:2,three:3,four:4,five:5,six:6};
  const match=/^\s*(\d+|none|zero|one|two|three|four|five|six)(?:\s+(?:extra\s+)?(?:jobs?|projects?))?(?:\s*(?:per|a|each|\/)?\s*month(?:ly)?)?\s*$/.exec(text);
  if(!match)return null;
  return Object.hasOwn(words,match[1])?words[match[1]]:Number(match[1]);
 }
 function prepare(input={}){
  if(!input||typeof input!=='object'||Array.isArray(input))input={};
  const lead=typeof input.leadId==='number'||(typeof input.leadId==='string'&&/^\d+$/.test(input.leadId.trim()))?Number(input.leadId):NaN,leadId=Number.isSafeInteger(lead)&&lead>0?lead:null;
  const inquiryText=typeof input.inquiry==='string'?input.inquiry.split(/\r?\n/).map(line=>clean(line,240)).filter(Boolean).join(' · '):'';
  const company=clean(input.company,160),trade=clean(input.trade,60),service=workCopy(input.service,trade),area=areaCopy(input.area,input.knownAreas),job_value=jobValueText(input.job_value),capacity=clean(input.capacity,160),inquiry=clean(inquiryText,240)||'Project, location, budget and contact details.';
  const job=parseJobValue(job_value),hasJobValue=job.low!==null;
  const twoJobLow=hasJobValue?job.low*2:null,twoJobHigh=hasJobValue?job.high*2:null;
  const jobValueLabel=hasJobValue?moneyRange(job.low,job.high):'Confirm typical job value';
  const twoJobLabel=hasJobValue?moneyRange(twoJobLow,twoJobHigh):'Confirm job value to calculate';
  const count=capacityCount(capacity);
  return {
   leadId,company,trade,service,area,job_value,capacity,inquiry,
   headline:headlineCopy(service),adBody:area?`${service} in ${area}. Tell us about your project and request a quote.`:`${service}. Tell us about your project and request a quote.`,
   currency:'USD',dailySpendLow:30,dailySpendHigh:50,monthlySpendLow:900,monthlySpendHigh:1500,monthDays:30,
   dailySpendLabel:'$30–$50 USD per day',monthlySpendLabel:'$900–$1,500 USD per 30 days',
   qualifiedLeads:6,illustrativeWins:2,illustrativeCloseRate:2/6,
   hasJobValue,jobLow:job.low,jobHigh:job.high,twoJobLow,twoJobHigh,jobValueLabel,twoJobLabel,jobValueStatus:job.kind,jobValueNote:job.reason,
   revenueExplanation:hasJobValue?`If you closed two of six qualified leads at ${jobValueLabel} per job, that would be ${twoJobLabel} in potential gross revenue before costs.`:'Two closed jobs is an illustration. Confirm the typical job value to calculate potential gross revenue before costs.',
   capacityCount:count,capacityNote:count!==null&&count<2?'The two-job example is an illustration. Confirm delivery capacity before planning for two additional jobs.':'',
   guaranteeDays:30,guaranteeAdBudget:1500,guaranteeLabel:'6 qualified leads in the first 30 days',
   guaranteeTerms:'The launch guarantee requires a funded $1,500 USD Meta ad budget. If six qualified leads are not delivered in the first 30 days from launch, management fees paid for that period are refunded. Ad spend is not refunded.'
  };
 }
 const api=Object.freeze({prepare,parseJobValue});
 if(typeof window!=='undefined')window.BMTCampaign=api;
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
})();
