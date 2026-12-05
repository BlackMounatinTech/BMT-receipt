/* Shared, read-only campaign copy and illustrative job-value maths. */
(() => {
 'use strict';
 const MAX_JOB_VALUE=10000000;
 const plainText=value=>value.replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1\s*>/gi,' ').replace(/<[^>]*>/g,' ').replace(/[<>]/g,'').replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g,'');
 const clean=(value,limit=200)=>typeof value==='string'?plainText(value).trim().replace(/\s+/g,' ').slice(0,limit):'';
 const jobValueText=value=>typeof value==='number'?String(value):typeof value==='string'?plainText(value).replace(/\r\n?/g,'\n').split('\n').map(line=>line.trim().replace(/[ \t]+/g,' ')).join('\n').trim().slice(0,500):'';
 const typical=/\b(?:typical(?:ly)?|average|avg|usually|normal|standard)(?=\b|\d)/i;
 const minimum=/\b(?:minimum|min|smallest|floor)(?=\b|\d)/i;
 const amountPattern=/(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)\s*(?:[km](?![a-z]))?/gi;
 const foreignCurrency=/(?:\b(?:CAD|AUD|NZD|EUR|GBP|JPY|CHF|INR|CNY|RMB|MXN|SEK|NOK|DKK)(?=\b|\d)|\bCA\s*\$|\bC\s*\$|[€£¥₹₱])/i;
 const empty=(kind,reason)=>({low:null,high:null,kind,reason});
 const valid=value=>Number.isFinite(value)&&value>0&&value<=MAX_JOB_VALUE;
 function parseJobValue(value){
  if(typeof value==='number')return valid(value)?{low:value,high:value,kind:'single',reason:''}:empty('ambiguous','Confirm a positive typical job value.');
  if(typeof value!=='string'||!value.trim())return empty('missing','Confirm the typical job value.');
  const raw=plainText(value.slice(0,1000)).replace(/[\u2010-\u2015\u2212]/g,'-').replace(/(\d)\s*(?:thousands?|grand)\b/gi,'$1k').replace(/(\d)\s*millions?\b/gi,'$1m');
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
  if(foreignCurrency.test(candidate)||(foreignCurrency.test(raw)&&!/(?:\bUSD(?=\b|\d)|\bUS\s*\$)/i.test(candidate)))return empty('currency','Confirm the typical job value in USD.');
  if(/\b(?:from|starting|at least|up to|maximum|max|under|over|less than|more than)\b|[%+]/i.test(candidate))return empty('ambiguous','Confirm the typical job value rather than a minimum or maximum.');
  if(/\b(?:months?|days?|weeks?|years?|hours?|leads?|calls?|meetings?)\b/i.test(candidate))return empty('ambiguous','Confirm a typical job value rather than a count or time period.');
  const matches=[...candidate.matchAll(amountPattern)];
  if(!matches.length)return empty('missing','Confirm the typical job value.');
  if(matches.length>2)return empty('ambiguous','Confirm one typical job value or a clear low-to-high range.');
  const rangeTail=candidate.slice(matches.at(-1).index+matches.at(-1)[0].length).replace(/\bUSD\b|US\s*\$|\$/gi,'').trim();
  if(/^(?:-|to\b|and\b)/i.test(rangeTail))return empty('ambiguous','Confirm both ends of the typical job-value range.');
  if(matches.length===1){
   const before=candidate.slice(0,matches[0].index).replace(/\bUSD\b|US\s*\$|\$/gi,'').trim();
   const after=candidate.slice(matches[0].index+matches[0][0].length).replace(/\bUSD\b|US\s*\$|\$/gi,'').trim();
   if(/(?:\b(?:between|to|and)|-)\s*$/i.test(before)||/^(?:-|to\b|and\b)/i.test(after))return empty('ambiguous','Confirm both ends of the typical job-value range.');
  }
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
 const multiple=value=>value>0&&value<0.1?'<0.1×':`${new Intl.NumberFormat('en-US',{maximumFractionDigits:1}).format(value)}×`;
 const multipleRange=(low,high)=>low===null||high===null?'Confirm job value to calculate':low===high?multiple(low):`${multiple(low)}–${multiple(high)}`;
 const capitalize=value=>value.charAt(0).toUpperCase()+value.slice(1);
 const genericWork=/^(?:(?:more|better|good|best|quality|big|bigger|larger|smaller|small|large|enough|steady|consistent|regular|higher[- ]paying|higher[- ]value|high[- ]ticket)\s+)*(?:n\/?a|unknown|unsure|not sure(?: yet)?|tbd|none|anything|everything|whatever(?: pays)?|all(?: kinds of)?(?: work| jobs| projects)?|residential|commercial|industrial|work|jobs?|projects?|clients?|customers?|revenue|profit)$/i;
 const genericGoalOnly=/^(?:(?:profitable|profit|margins?|higher|better|larger|bigger|more|additional|jobs?|projects?|work|clients?|customers?|and|or|something|with|good|the|best|pay|paying|that|of)\b[\s-]*)+$/i;
 const negatedWork=/\b(?:don['’]t|doesn['’]t|do not|does not|no|not|never|without|except|excluding|avoid)\b/i;
 const ownerLanguage=/\b(?:we|our|i|my|want|need|looking|trying|hoping|goal|growth|grow|revenue|profit|pay|paying|earn|clients?|customers?|crews?|book|booking|sell|sales|larger|bigger|more|higher|better|anything|everything)\b/i;
 const serviceFacts=/\b(?:(?:residential|commercial|industrial|agricultural|backyard|custom|concrete|paver|asphalt|wood|vinyl|chain[- ]link|aluminum|steel|cedar|stamped|decorative)\s+){0,3}(?:retaining walls?|land clearing|site preparation|site work|foundation(?:s| excavation| repairs?)?|drainage(?: systems?| installation| repairs?)?|septic(?: systems?| installation| repairs?)?|helical pile(?:s| installation)?|pool(?:s| installation)?|fence(?:s| installation| repairs?)?|deck(?:s| installation| repairs?)?|pergolas?|patios?|driveways?|walkways?|hardscap(?:e|es|ing)|landscap(?:e|es|ing)|grading|excavation|demolition|concrete(?: flatwork)?|roofing|siding|paving|tree removal|stump grinding|property maintenance)\b/gi;
 function workCopy(value,trade){
  let normalized=clean(value).replace(/\b(?:resideantal|residental)\b/gi,'residential').replace(/\bsite\s*prep\b/gi,'site preparation').replace(/\b(higher|high|better)(paying|value|ticket|dollar)\b/gi,'$1 $2').replace(/\bmore(jobs?|projects?|work|clients?|customers?)\b/gi,'more $1');
  const fallback={excavation:'Excavation projects',concrete:'Concrete projects',landscaping:'Landscaping projects',carpentry:'Carpentry projects',roofing:'Roofing projects',fencing:'Fencing projects',hardscaping:'Hardscaping projects'}[trade.toLowerCase()]||'Your next project';
  // Never extract a named capability from a negative statement. An explicit
  // "only ..." ending can supply affirmative work; otherwise use the trade.
  if(negatedWork.test(normalized)){
   const affirmative=/\bonly\s+([^.!?]+)[.!?]?\s*$/i.exec(normalized)?.[1]?.trim();
   if(!affirmative||negatedWork.test(affirmative))return trade&&normalized.toLowerCase().includes(trade.toLowerCase())?'Your next project':fallback;
   normalized=affirmative;
  }
  if(!normalized||!/[a-z]/i.test(normalized)||genericWork.test(normalized)||genericGoalOnly.test(normalized)||normalized.toLowerCase()===fallback.toLowerCase()||normalized.toLowerCase()==='your next project')return fallback;
  const parts=normalized.split(/[,;·]/).map(part=>{
   let text=part.trim().replace(/^(?:and|&|like|such as|e\.g\.?)\s+/i,'');
   if(!text||genericWork.test(text)||genericGoalOnly.test(text))return '';
   // Discovery answers describe the owner's growth goals. Strip that framing
   // while keeping the named work, without promising new capabilities.
   text=text.replace(/^(?:our|my|the)\s+(?:goal|focus|target)\s+(?:is|would be)\s+(?:to\s+)?/i,'').replace(/^(?:we(?:'re| are)|i(?:'m| am))\s+/i,'');
   for(let n=0;n<4;n++)text=text.replace(/^(?:(?:we|i)\s+)?(?:would(?: really)? like(?: to)?|want(?: to)?|need(?: to)?|looking(?: for| to)?|trying to|hoping to|get|book|land|secure|win|take on|do|offer|speciali[sz]e in)\s+/i,'');
   text=text.replace(/\b\d+(?:\.\d+)?\s*(?:%|percent)\s*more\s+/gi,'').replace(/\bmore\s+of(?:\s+the)?\s+/gi,'').replace(/\b(?:higher[- ]paying|high[- ]paying|higher[- ]value|higher[- ]ticket|high[- ]ticket|higher[- ]dollar|high[- ]dollar|more profitable|better[- ]paying|larger|bigger|better|more|additional|please|ideally|preferably)\b\s*/gi,'').replace(/^(?:jobs?|projects?|work)\b.*?\b(?:like|such as|including|for)\s+/i,'').replace(/\s+(?:to|so (?:we|i) can|so that (?:we|i) can)\s+(?:increase|grow|make|earn|add|hire|book|win)\b.*$/i,'').replace(/\s+(?:jobs?|projects?|work)\s*$/i,'').replace(/^[\s:—–-]+|[\s.!:—–-]+$/g,'');
   if(!text||genericWork.test(text)||genericGoalOnly.test(text))return '';
   if(ownerLanguage.test(text)){
    const facts=[...text.matchAll(serviceFacts)].map(match=>match[0].trim());
    return [...new Set(facts.map(fact=>fact.toLowerCase()))].join(' and ');
   }
   return text;
  }).filter(Boolean);
  const work=parts.filter((part,index)=>parts.findIndex(other=>other.toLowerCase()===part.toLowerCase())===index).join(', ');
  return capitalize(work||fallback).slice(0,200);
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
  const threeJobLow=hasJobValue?job.low*3:null,threeJobHigh=hasJobValue?job.high*3:null;
  const jobValueLabel=hasJobValue?moneyRange(job.low,job.high):'Confirm typical job value';
  const twoJobLabel=hasJobValue?moneyRange(twoJobLow,twoJobHigh):'Confirm job value to calculate';
  const threeJobLabel=hasJobValue?moneyRange(threeJobLow,threeJobHigh):'Confirm job value to calculate';
  const managementFee=3000,totalMarketingCostLow=managementFee+900,totalMarketingCostHigh=managementFee+1500;
  const closeScenarios=[2,3].map(wins=>{
   const revenueLow=hasJobValue?job.low*wins:null,revenueHigh=hasJobValue?job.high*wins:null;
   const adSpendMultiples=[900,1500].map(adBudget=>{
    const low=hasJobValue?revenueLow/adBudget:null,high=hasJobValue?revenueHigh/adBudget:null;
    return {adBudget,adBudgetLabel:moneyRange(adBudget,adBudget),low,high,label:multipleRange(low,high)};
   });
   const multipleLow=hasJobValue?revenueLow/1500:null,multipleHigh=hasJobValue?revenueHigh/900:null;
   const totalMarketingMultiples=adSpendMultiples.map(({adBudget})=>{
    const totalMarketingCost=managementFee+adBudget,low=hasJobValue?revenueLow/totalMarketingCost:null,high=hasJobValue?revenueHigh/totalMarketingCost:null;
    return {adBudget,managementFee,totalMarketingCost,totalMarketingCostLabel:moneyRange(totalMarketingCost,totalMarketingCost),low,high,label:multipleRange(low,high)};
   });
   const totalMarketingMultipleLow=hasJobValue?revenueLow/totalMarketingCostHigh:null,totalMarketingMultipleHigh=hasJobValue?revenueHigh/totalMarketingCostLow:null;
   return {wins,qualifiedLeads:6,closeRate:wins/6,revenueLow,revenueHigh,revenueLabel:hasJobValue?moneyRange(revenueLow,revenueHigh):'Confirm job value to calculate',adSpendMultiples,multipleLow,multipleHigh,multipleLabel:multipleRange(multipleLow,multipleHigh),totalMarketingMultiples,totalMarketingMultipleLow,totalMarketingMultipleHigh,totalMarketingMultipleLabel:multipleRange(totalMarketingMultipleLow,totalMarketingMultipleHigh)};
  });
  const scenarioRevenueLow=twoJobLow,scenarioRevenueHigh=threeJobHigh;
  const scenarioMultipleLow=hasJobValue?scenarioRevenueLow/1500:null,scenarioMultipleHigh=hasJobValue?scenarioRevenueHigh/900:null;
  const count=capacityCount(capacity);
  return {
   leadId,company,trade,service,area,job_value,capacity,inquiry,
   headline:'Have a project in mind?',adServices:service.split(/[,;\n]/).map(part=>part.trim()).filter(Boolean).slice(0,3).map(part=>part.charAt(0).toUpperCase()+part.slice(1)).join(' · '),adBody:area?`${service} in ${area}. Tell us about your project and request a quote.`:`${service}. Tell us about your project and request a quote.`,
   currency:'USD',dailySpendLow:30,dailySpendHigh:50,monthlySpendLow:900,monthlySpendHigh:1500,monthDays:30,
   dailySpendLabel:'$30–$50 USD per day',monthlySpendLabel:'$900–$1,500 USD per 30 days',
   qualifiedLeads:6,illustrativeWins:2,illustrativeCloseRate:2/6,
   hasJobValue,jobLow:job.low,jobHigh:job.high,twoJobLow,twoJobHigh,threeJobLow,threeJobHigh,jobValueLabel,twoJobLabel,threeJobLabel,jobValueStatus:job.kind,jobValueNote:job.reason,
   closeScenarios,scenarioRevenueLow,scenarioRevenueHigh,scenarioRevenueLabel:hasJobValue?moneyRange(scenarioRevenueLow,scenarioRevenueHigh):'Confirm job value to calculate',scenarioMultipleLow,scenarioMultipleHigh,scenarioMultipleLabel:multipleRange(scenarioMultipleLow,scenarioMultipleHigh),
   managementFee,managementPeriodDays:30,
   managementFeeLabel:'$3,000 USD per 30 days',
   totalMarketingCostLow,totalMarketingCostHigh,totalMarketingCostLabel:moneyRange(totalMarketingCostLow,totalMarketingCostHigh),
   totalMarketingExplanation:'Potential gross job revenue divided by total marketing cost: the $3,000 USD management fee plus Meta ad spend. Project costs have not been deducted. These are illustrations, not profit or guaranteed returns. Your team quotes and closes the jobs.',
   managementSplitOption:{optional:true,upfront:1500,balance:1500,balanceAfterQualifiedLeads:6},
   managementPaymentLabel:'Optional split: $1,500 USD upfront and $1,500 USD after six qualified leads for that period.',
   multipleExplanation:'Potential gross job revenue divided by Meta ad spend. Job costs and the $3,000 USD management fee have not been deducted. These are illustrations, not profit or guaranteed returns.',
   revenueExplanation:hasJobValue?`If you closed two of six qualified leads at ${jobValueLabel} per job, that would be ${twoJobLabel}; if you closed three, ${threeJobLabel}, in potential gross revenue before costs. Job costs and the $3,000 USD management fee have not been deducted. These scenarios are illustrations, not a prediction of closes or guaranteed returns.`:'Two and three closed jobs are illustrations, not predictions. Confirm the typical job value to calculate potential gross revenue before costs, including job costs and the $3,000 USD management fee.',
   capacityCount:count,capacityNote:count!==null&&count<3?'The two- and three-job scenarios are illustrations. Confirm delivery capacity before planning for additional jobs beyond the stated capacity.':'',
   guaranteeDays:30,guaranteeRepeats:true,
   // Preserve the existing ad-budget field as the funded launch requirement.
   guaranteeAdBudget:1500,guaranteeLaunchAdBudget:1500,guaranteeRenewalAdBudgetLow:900,guaranteeRenewalAdBudgetHigh:1500,
   guaranteeLabel:'6 qualified leads in each funded, active 30-day period',
   qualifiedLeadCriteria:[{key:'area',label:'In the agreed service area'},{key:'service',label:'Requests a scoped service'},{key:'intent',label:'Confirmed intent to obtain a quote'},{key:'budget',label:'Project budget fits the agreed criteria'},{key:'timing',label:'Project timing fits the agreed criteria'}],
   qualifiedLeadDefinition:'A unique new homeowner or decision-maker in the agreed service area requesting a scoped service, with valid contact details, confirmed intent to obtain a quote, and a project budget and timing that fit the agreed criteria.',
   guaranteeRefundPaidFees:true,guaranteeWaiveUnpaidBalance:true,guaranteeRefundAdSpend:false,
   guaranteeTerms:'The guarantee is six qualified leads in each funded, active 30-day period. Launch requires a funded $1,500 USD Meta ad budget. Subsequent periods require the agreed $900–$1,500 USD Meta ad budget per 30 days to be funded. Management is $3,000 USD per 30 days, optionally split into $1,500 USD upfront and $1,500 USD after six qualified leads for that period. If six qualified leads are not delivered in a covered period, management fees paid for that period are refunded and any unpaid balance for that period is waived. Ad spend is not refunded.',
   closingResponsibility:'Your team follows up, quotes, and closes the jobs. Six qualified leads do not guarantee closed jobs, revenue, profit or returns.'
  };
 }
 const api=Object.freeze({prepare,parseJobValue});
 if(typeof window!=='undefined')window.BMTCampaign=api;
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
})();
