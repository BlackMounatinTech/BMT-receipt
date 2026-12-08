/* Pure clock helpers. Vancouver stays at UTC-7; US zones retain seasonal changes. */
globalThis.BMTLeadTime = (() => {
  const labels={
    Eastern:'America/New_York', Central:'America/Chicago', Mountain:'America/Denver',
    'Pacific (US)':'America/Los_Angeles', Arizona:'America/Phoenix', Vancouver:'Etc/GMT+7',
    Alaska:'America/Anchorage', Aleutian:'America/Adak', Hawaii:'Pacific/Honolulu',
    Atlantic:'America/Halifax', Newfoundland:'America/St_Johns', Saskatchewan:'America/Regina',
    Yukon:'America/Whitehorse', 'Eastern Standard':'America/Atikokan', 'Atlantic Standard':'America/Blanc-Sablon'
  };
  const names=Object.fromEntries(Object.entries(labels).map(([name,zone])=>[zone,name]));
  function zoneFor(lead){
    const value=lead?.company_timezone ?? lead?.lead_timezone;
    return Object.hasOwn(names,value) ? value : '';
  }
  function labelFor(lead){
    return names[zoneFor(lead)] || '';
  }
  function clock(zone,instant=new Date()){
    const time=new Intl.DateTimeFormat('en-US',{timeZone:zone,hour:'numeric',minute:'2-digit'}).format(instant);
    const offsetText=new Intl.DateTimeFormat('en-US',{timeZone:zone,timeZoneName:'shortOffset'}).formatToParts(instant).find(p=>p.type==='timeZoneName').value;
    const match=offsetText.match(/^GMT(?:([+-])(\d{1,2})(?::(\d{2}))?)?$/);
    if(!match)throw Error('Could not determine the time difference.');
    const offset=match[1]?(match[1]==='-'?-1:1)*(Number(match[2])+Number(match[3]||0)/60):0;
    const difference=offset+7;
    return {time,difference,label:difference===0?'Same time':`${difference>0?'+':''}${difference} ${Math.abs(difference)===1?'hour':'hours'}`};
  }
  return {labels,zoneFor,labelFor,clock};
})();
