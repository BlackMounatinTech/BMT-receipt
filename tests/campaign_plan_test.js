'use strict';
const assert=require('node:assert/strict');
const {prepare,parseJobValue}=require('../crm_static/campaign_plan.js');
function amount(input,low,high=low){const result=parseJobValue(input);assert.equal(result.low,low,input);assert.equal(result.high,high,input);}
amount('$8,000',8000);
amount('$10k',10000);
amount('$12–15k',12000,15000);
amount('12-25k\n3k',12000,25000);
amount('typical15k,min3k',15000);
amount('min $3k, typical $15k',15000);
amount('$3k minimum, $15,000 typical',15000);
amount('3kminimum,15k typical',15000);
amount('Typical job value\n$15,000\nMinimum $3,000',15000);
amount('12k–25k typical, 3k minimum',12000,25000);
amount('between $8,000 and $12,000',8000,12000);
amount('8000–15k',8000,15000);
amount('12k to 25',12000,25000);
amount('8.5k',8500);
amount('8 to 20 grand',8000,20000);
amount('8–20 thousand',8000,20000);
amount('8-20grand',8000,20000);
amount('8 thousand to 20 thousand',8000,20000);
amount('Typical job value\n8–20 thousand\nMinimum 3 grand',8000,20000);
amount('3 grand minimum; average 8 to 20 grand',8000,20000);
amount('USD 1.2–1.5 million',1200000,1500000);
amount('Typical USD15k; minimum CAD3k',15000);
amount('.5k',500);
amount('$.5k',500);
amount('.5–.8k',500,800);
console.log('PASS: job values and ranges preserve the typical value without using later minimums');
for(const value of ['',undefined,null,'minimum $3k','$3k minimum','12–25k minimum','8–20 thousand minimum','from $3k','up to $15k','under $15k','15k+','15k or 20k','8k, 10k, 12k, 15k','25k–12k','-15k','8k to','to20k','eight to 20 grand','8 grand–','$8k–$20k–','8k to 20k to','15k CAD','C$15,000','£15,000','CAD typical8–20 grand','CAD\n8–20 thousand','AUD8–20k','50% close rate','8 months','6 qualified leads',0,NaN,Infinity]){
 const result=parseJobValue(value);assert.equal(result.low,null,String(value));assert.equal(result.high,null,String(value));
}
console.log('PASS: missing, minimum-only, conflicting and foreign-currency values require confirmation');
const exact=prepare({leadId:1931,company:'G & FB GRADING LLC',trade:'Excavation',service:'resideantal grading, site prep, foundations',area:'cary, wendel, raleigh',knownAreas:['Wendell','Raleigh','Cary'],job_value:'$15,000',capacity:'2',inquiry:'location, project, budget and timing',coaching:{notes:'PRIVATE'}});
assert.equal(exact.service,'Residential grading, site preparation, foundations');
assert.equal(exact.area,'Cary, Wendell, Raleigh');
assert.equal(exact.adServices,'Residential grading · Site preparation · Foundations');
assert.equal(exact.headline,'Have a project in mind?');
assert.equal(exact.jobLow,15000);assert.equal(exact.twoJobLow,30000);assert.equal(exact.twoJobHigh,30000);
assert.equal(exact.twoJobLabel,'$30,000 USD');assert.equal(exact.illustrativeWins,2);assert.equal(exact.qualifiedLeads,6);
assert.equal(exact.illustrativeCloseRate,2/6);assert(!('coaching' in exact));assert(!JSON.stringify(exact).includes('PRIVATE'));
assert.equal(exact.monthlySpendLow,exact.dailySpendLow*exact.monthDays);assert.equal(exact.monthlySpendHigh,exact.dailySpendHigh*exact.monthDays);
assert(exact.revenueExplanation.includes('potential gross revenue before costs'));
assert(exact.guaranteeLabel.includes('each funded, active 30-day period'));assert(exact.guaranteeTerms.includes('funded $1,500 USD'));assert(exact.guaranteeTerms.includes('Ad spend is not refunded'));
console.log('PASS: two closes produce $30,000 at a $15,000 job value, independently of the six-lead guarantee');
const range=prepare({service:'Patios, driveways',area:'sacramento',job_value:'12-25k\n3k',capacity:'one job per month'});
assert.equal(range.headline,'Have a project in mind?');
assert.equal(range.area,'Sacramento');assert.equal(range.twoJobLow,24000);assert.equal(range.twoJobHigh,50000);assert.equal(range.twoJobLabel,'$24,000–$50,000 USD');
assert.equal(range.capacityCount,1);assert(range.capacityNote.includes('illustration'));assert.equal(range.illustrativeWins,2);
const repeated=prepare(range);
assert.equal(repeated.job_value,'12-25k\n3k');assert.equal(repeated.jobLow,12000);assert.equal(repeated.jobHigh,25000);assert.equal(repeated.twoJobLow,24000);assert.equal(repeated.twoJobHigh,50000);
const missing=prepare({trade:'Concrete',capacity:'30% more',job_value:'min 3k'});
assert.equal(missing.hasJobValue,false);assert.equal(missing.twoJobLow,null);assert.equal(missing.twoJobHigh,null);assert.equal(missing.capacityCount,null);assert.equal(missing.headline,'Have a project in mind?');
console.log('PASS: range maths and limited capacity remain explicit illustrations, with no invented price');
const safe=prepare({leadId:'not-a-lead',company:'A'.repeat(1000),service:'B'.repeat(1000),area:'C'.repeat(1000),capacity:{secret:'x'},inquiry:'D'.repeat(1000),job_value:{secret:'x'},knownAreas:['Raleigh']});
assert.equal(safe.leadId,null);assert.equal(safe.company.length,160);assert.equal(safe.service.length,200);assert.equal(safe.area.length,200);assert.equal(safe.inquiry.length,240);assert.equal(safe.capacity,'');assert.equal(safe.job_value,'');
assert.equal(prepare({area:'wendel'}).area,'Wendel');
assert.equal(prepare({area:'wendel',knownAreas:['Wendell','Wendels']}).area,'Wendel');
assert.equal(prepare({service:'retaining walls, concrete patios'}).headline,'Have a project in mind?');
assert.equal(prepare(null).hasJobValue,false);
assert.equal(prepare({leadId:true}).leadId,null);
assert.equal(prepare({inquiry:'Location\nProject\nBudget\nTiming'}).inquiry,'Location · Project · Budget · Timing');
console.log('PASS: campaign snapshots bound all display fields and do not infer unsupported city names or private notes');

for(const [answer,expected] of [
 ['larger grading projects','Grading'],
 ['higherpaying excavation jobs','Excavation'],
 ['we want more residential grading, site prep, and foundations','Residential grading, site preparation, foundations'],
 ['our goal is to win higher-value retaining wall projects','Retaining wall'],
 ['bigger jobs like patios and driveways','Patios and driveways'],
 ['more of the larger grading projects','Grading'],
 ['larger projects, like grading and site prep','Grading and site preparation'],
 ['better residential grading jobs','Residential grading'],
 ['30% more grading projects','Grading'],
 ['we want more helical pile installations','Helical pile installations'],
 ['French drain installations','French drain installations'],
 ['We want jobs that pay more like French drain installations','French drain installations'],
 ["We don't do foundations, only grading",'Grading'],
 ["We don't do excavation, only grading",'Grading']
]){
 const plan=prepare({trade:'Excavation',service:answer,area:'raleigh'});
 assert.equal(plan.service,expected,answer);
 assert.equal(plan.adBody,`${expected} in Raleigh. Tell us about your project and request a quote.`,answer);
 assert(!/larger|higher[- ]?paying|higher[- ]value|more jobs|we want|our goal|30%/i.test(plan.adServices+' '+plan.adBody),answer);
 assert.equal(prepare(plan).service,plan.service,answer);
}
for(const service of ['',undefined,null,{},'morejobs','more work please','big projects','projects that pay more','higher-paying clients','not sure yet','whatever pays','we want to hire another crew','30% more revenue','profitable work','larger jobs and more work','not sure, something with better margins',"We don't do foundations",'grading only, no foundations','???']){
 const plan=prepare({trade:'Excavation',service});
 assert.equal(plan.service,'Excavation projects',String(service));
 assert(!/site preparation|foundations|drainage/i.test(plan.adBody),String(service));
 assert.equal(prepare(plan).adBody,plan.adBody,String(service));
}
assert.equal(prepare({trade:'Carpentry',service:'better jobs'}).adServices,'Carpentry projects');
assert.equal(prepare({trade:'Excavation',service:"We don't do excavation"}).service,'Your next project');
assert.equal(prepare({trade:'unknown',service:'more work'}).adBody,'Your next project. Tell us about your project and request a quote.');
assert.equal(prepare(prepare({trade:'unknown',service:'more work'})).service,'Your next project');
assert.equal(prepare({trade:'Concrete',service:'Stamped concrete patios'}).service,'Stamped concrete patios');
console.log('PASS: owner goals become homeowner service copy, preserving stated work without adding capabilities');

const scenarios=prepare({job_value:'8 to 20 grand',capacity:'2 jobs per month'});
assert.equal(scenarios.threeJobLow,24000);assert.equal(scenarios.threeJobHigh,60000);assert.equal(scenarios.threeJobLabel,'$24,000–$60,000 USD');
assert.deepEqual(scenarios.closeScenarios.map(row=>[row.wins,row.qualifiedLeads,row.closeRate,row.revenueLow,row.revenueHigh,row.revenueLabel]),[
 [2,6,2/6,16000,40000,'$16,000–$40,000 USD'],
 [3,6,3/6,24000,60000,'$24,000–$60,000 USD']
]);
for(const row of scenarios.closeScenarios){
 assert.deepEqual(row.adSpendMultiples.map(item=>item.adBudget),[900,1500]);
 for(const item of row.adSpendMultiples){assert.equal(item.low,row.revenueLow/item.adBudget);assert.equal(item.high,row.revenueHigh/item.adBudget);}
 assert.equal(row.multipleLow,row.revenueLow/1500);assert.equal(row.multipleHigh,row.revenueHigh/900);
}
assert.deepEqual(scenarios.closeScenarios.map(row=>row.adSpendMultiples.map(item=>item.label)),[
 ['17.8×–44.4×','10.7×–26.7×'],['26.7×–66.7×','16×–40×']
]);
assert.equal(scenarios.scenarioRevenueLow,16000);assert.equal(scenarios.scenarioRevenueHigh,60000);
assert.equal(scenarios.scenarioMultipleLow,16000/1500);assert.equal(scenarios.scenarioMultipleHigh,60000/900);
assert.equal(scenarios.managementFee,3000);assert(scenarios.multipleExplanation.includes('Job costs and the $3,000 USD management fee have not been deducted'));
assert(scenarios.multipleExplanation.includes('not profit or guaranteed returns'));
assert(scenarios.revenueExplanation.includes('not a prediction of closes'));
assert(!/normally|typically close|consistent (?:verified )?returns|guaranteed (?:jobs|revenue|profit)/i.test(scenarios.revenueExplanation+' '+scenarios.multipleExplanation));
assert(scenarios.capacityNote.includes('illustrations'));
assert.equal(scenarios.guaranteeAdBudget,1500);assert(scenarios.guaranteeTerms.includes('funded $1,500 USD Meta ad budget'));
assert(scenarios.guaranteeTerms.includes('management fees paid for that period are refunded'));
console.log('PASS: separate two/three-close scenarios use exact $900/$1,500 ad-spend denominators before all costs');

assert.equal(scenarios.totalMarketingCostLow,3900);assert.equal(scenarios.totalMarketingCostHigh,4500);
assert.equal(scenarios.totalMarketingCostLabel,'$3,900–$4,500 USD');
for(const row of scenarios.closeScenarios){
 assert.deepEqual(row.totalMarketingMultiples.map(item=>[item.adBudget,item.managementFee,item.totalMarketingCost]),[[900,3000,3900],[1500,3000,4500]]);
 for(const item of row.totalMarketingMultiples){
  assert.equal(item.totalMarketingCost,item.adBudget+scenarios.managementFee);
  assert.equal(item.low,row.revenueLow/item.totalMarketingCost);assert.equal(item.high,row.revenueHigh/item.totalMarketingCost);
 }
 assert.equal(row.totalMarketingMultipleLow,row.revenueLow/4500);assert.equal(row.totalMarketingMultipleHigh,row.revenueHigh/3900);
}
assert.deepEqual(scenarios.closeScenarios.map(row=>row.totalMarketingMultiples.map(item=>item.label)),[
 ['4.1×–10.3×','3.6×–8.9×'],['6.2×–15.4×','5.3×–13.3×']
]);
assert(scenarios.totalMarketingExplanation.includes('$3,000 USD management fee plus Meta ad spend'));
assert(scenarios.totalMarketingExplanation.includes('Project costs have not been deducted'));
assert(scenarios.totalMarketingExplanation.includes('not profit or guaranteed returns'));
assert(scenarios.totalMarketingExplanation.includes('Your team quotes and closes the jobs'));
console.log('PASS: total marketing multiples include the full $3,000 management fee plus $900/$1,500 Meta spend');

const recurring=prepare();
assert.equal(recurring.guaranteeDays,30);assert.equal(recurring.guaranteeRepeats,true);assert.equal(recurring.qualifiedLeads,6);
assert.equal(recurring.guaranteeAdBudget,1500);assert.equal(recurring.guaranteeLaunchAdBudget,1500);
assert.equal(recurring.guaranteeRenewalAdBudgetLow,recurring.monthlySpendLow);assert.equal(recurring.guaranteeRenewalAdBudgetHigh,recurring.monthlySpendHigh);
assert.equal(recurring.managementFee,3000);assert.equal(recurring.managementPeriodDays,30);
assert.deepEqual(recurring.managementSplitOption,{optional:true,upfront:1500,balance:1500,balanceAfterQualifiedLeads:6});
assert.equal(recurring.managementSplitOption.upfront+recurring.managementSplitOption.balance,recurring.managementFee);
assert(recurring.guaranteeTerms.includes('Subsequent periods require the agreed $900–$1,500 USD Meta ad budget per 30 days to be funded'));
assert(recurring.guaranteeTerms.includes('any unpaid balance for that period is waived'));
assert.equal(recurring.guaranteeRefundPaidFees,true);assert.equal(recurring.guaranteeWaiveUnpaidBalance,true);assert.equal(recurring.guaranteeRefundAdSpend,false);
assert.deepEqual(recurring.qualifiedLeadCriteria.map(row=>row.key),['area','service','intent','budget','timing']);
assert(recurring.qualifiedLeadDefinition.includes('valid contact details'));assert(recurring.qualifiedLeadDefinition.includes('project budget and timing'));
assert(recurring.closingResponsibility.includes('Your team follows up, quotes, and closes the jobs'));
assert(recurring.closingResponsibility.includes('do not guarantee closed jobs, revenue, profit or returns'));
assert(!/first (?:period|30 days) only|no lead guarantee applies to renewals/i.test(recurring.guaranteeTerms+' '+recurring.guaranteeLabel));
console.log('PASS: every funded active period has a six-lead guarantee, scoped qualification and period-specific refund/waiver terms');

for(const row of prepare({job_value:'minimum 3 grand'}).closeScenarios){
 assert.equal(row.revenueLow,null);assert.equal(row.revenueHigh,null);assert.equal(row.multipleLow,null);assert.equal(row.multipleHigh,null);
 for(const budget of row.adSpendMultiples){assert.equal(budget.low,null);assert.equal(budget.high,null);assert.equal(budget.label,'Confirm job value to calculate');}
 assert.equal(row.totalMarketingMultipleLow,null);assert.equal(row.totalMarketingMultipleHigh,null);
 for(const budget of row.totalMarketingMultiples){assert.equal(budget.low,null);assert.equal(budget.high,null);assert.equal(budget.label,'Confirm job value to calculate');assert.equal(budget.totalMarketingCost,budget.adBudget+3000);}
}
const onePrice=prepare({job_value:'$15,000'});
assert.equal(onePrice.closeScenarios[0].adSpendMultiples[1].label,'20×');
assert.equal(onePrice.closeScenarios[1].adSpendMultiples[1].label,'30×');
assert.equal(onePrice.illustrativeWins,2);assert.equal(onePrice.twoJobLow,30000);
console.log('PASS: unknown values stay unknown and legacy two-job fields remain compatible');

const injected=prepare({company:'<img src=x onerror="alert(1)">Example Co',trade:'Excavation',service:'<img src=x onerror="alert(1)">larger grading projects<script>PRIVATE alert(8000)</script>',area:'<svg onload="alert(1)">Raleigh</svg>',job_value:'<b>8–20 thousand</b>',coaching:{notes:'PRIVATE'}});
assert.equal(injected.company,'Example Co');assert.equal(injected.service,'Grading');assert.equal(injected.area,'Raleigh');
assert.equal(injected.jobLow,8000);assert.equal(injected.jobHigh,20000);
assert(!/[<>]/.test(JSON.stringify(injected)));assert(!/onerror|onload|PRIVATE|alert\(/.test(JSON.stringify(injected)));
assert.equal(parseJobValue('<script>8000</script>').low,null);
console.log('PASS: ad display values are plain text and markup/private fields never become ad facts or job prices');
console.log('PASS: campaign plan checks');
