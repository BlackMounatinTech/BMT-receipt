/* Contact dates are distinct from import dates. Never infer a send from creation. */
const OutreachList = (() => {
  const zone = 'America/Vancouver';
  function day(value) {
    if (!value) return '';
    if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return Number.isNaN(Date.parse(value)) ? '' : value;
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return '';
    const parts = new Intl.DateTimeFormat('en-CA', {timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(date);
    const part = type => parts.find(p=>p.type===type).value;
    return `${part('year')}-${part('month')}-${part('day')}`;
  }
  function label(value) {
    const date = day(value);
    return date ? new Intl.DateTimeFormat('en-US', {timeZone:'UTC',month:'short',day:'numeric',year:'numeric'}).format(new Date(date+'T12:00:00Z')) : 'Date not recorded';
  }
  function select(rows, {platform='',status='',from='',to='',sort='activity'}={}) {
    const canonical=value=>({'Instagram':'Instagram DM','Facebook':'Facebook DM','Skool':'Skool DM','Website contact form':'Website form'}[value]||value);
    const contacted=l=>l.last_dm_contacted_at||l.last_contacted_at;
    const result=rows.filter(l=>(!platform || (platform==='unknown' ? !l.contact_method : canonical(l.contact_method)===canonical(platform))) && (!status || l.status===status) && (!from || day(contacted(l))>=from) && (!to || (day(contacted(l)) && day(contacted(l))<=to)));
    result.sort((a,b)=>{
      const name=()=>a.company.localeCompare(b.company) || a.id-b.id;
      if(sort==='company') return name();
      if(sort==='followup') return (a.follow_up||'9999-12-31').localeCompare(b.follow_up||'9999-12-31') || name();
      if(sort==='activity') {
        const rank=l=>l.new_reply?3:l.conversation_state==='Needs reply'?2:l.conversation_state==='Needs review'?1:0;
        if(rank(a)!==rank(b))return rank(b)-rank(a);
        const activity=l=>Date.parse(l.last_activity_at||l.last_contacted_at||'')||0;
        return activity(b)-activity(a)||name();
      }
      const x=day(contacted(a)),y=day(contacted(b));
      if(!x || !y) return x ? -1 : y ? 1 : name();
      return (sort==='oldest' ? x.localeCompare(y) : y.localeCompare(x)) || name();
    });
    return result;
  }
  function contactedCount(rows) {
    return new Set(rows.filter(l=>!l.is_test && (l.last_dm_contacted_at || l.last_contacted_at || l.linked_to_system || (l.last_message?.direction==='outbound' && l.last_message.state==='sent'))).map(l=>l.id)).size;
  }
  function handoffListId(lead) {
    return lead.dm_call_handoff ? lead.dm_call_handoff.list_id || 'dm-leads' : '';
  }
  function callListName(listId) {
    return listId === 'warm-leads' ? 'Warm Leads' : 'DM leads';
  }
  function bucket(l,view) {
    if(view==='all')return true;
    if(view==='old')return !!l.outreach_archived;
    if(view==='dm')return handoffListId(l)==='dm-leads';
    if(view==='warm')return handoffListId(l)==='warm-leads';
    if(view==='replies')return l.conversation_state!=='Closed' && (l.new_reply||l.has_human_reply||l.outreach_followup||['Needs reply','Needs review'].includes(l.conversation_state));
    if(view==='Waiting on them')return l.conversation_state==='Waiting on them'&&!l.outreach_archived&&!l.has_human_reply&&!l.dm_call_handoff;
    return l.conversation_state===view;
  }
  return {day,label,select,bucket,contactedCount,handoffListId,callListName};
})();
if(typeof module!=='undefined') module.exports=OutreachList;
