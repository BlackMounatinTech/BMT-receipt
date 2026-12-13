"""Opening-hour calling views over existing imported contacts; no duplicate leads."""
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import crm_store as store
from crm_company_timezone import resolve

HOME=ZoneInfo('Etc/GMT+7')  # Vancouver's permanent UTC-7, matching the calling clock.
MOBILE_KIND='mobile-priority'
MOBILE_NAME='New Mobile Leads — earliest opening first'
MOBILE_DESCRIPTION='New mobile batch first, ordered by the next published weekday opening in Campbell River time. Unverified hours remain at the end of the batch.'
NAMES={'early-morning':'Early Morning','morning':'Morning','daytime':'Daytime','evening':'Evening','saturday':'Saturday','sunday':'Sunday'}
DESCRIPTIONS={
 'early-morning':'Published regular business hours overlapping 5–7 AM Campbell River time (UTC−7). Priority batch first, then earliest opening.',
 'morning':'Open at 6 AM your time, and 1 or 2 hours ahead. Sorted by opening time.',
 'daytime':'Same time as you or behind, open during 7 AM–5 PM your time. Sorted by opening time.',
 'evening':'Open during 5–8 PM your time. Sorted by opening time.',
 'saturday':'Published hours first, earliest opening in your time. Noon, midnight and overnight hours last.',
 'sunday':'Published Sunday hours, converted to your time. Earliest opening first.'}

def kind_for(list_id):
    return list_id[9:] if list_id.startswith('schedule:') and list_id[9:] in (*NAMES,'research',MOBILE_KIND) else None

def source_list(con,list_id,lead_id):
    if not list_id or not list_id.startswith('schedule:'):return list_id
    if not kind_for(list_id):raise ValueError('Choose a calling list.')
    row=con.execute('SELECT list_id FROM crm_call_items WHERE lead_id=? ORDER BY called_at DESC,position,list_id LIMIT 1',(lead_id,)).fetchone()
    if not row:
        lead=con.execute("""SELECT 1 FROM crm_leads WHERE id=? AND stage='Cold' AND is_test=0
            AND status NOT IN ('Won','Lost','Call booked')
            AND NOT EXISTS(SELECT 1 FROM crm_followup_removals WHERE lead_id=crm_leads.id)""",(lead_id,)).fetchone()
        if lead:
            # A legacy orphan is projected into schedules without a GET write.
            # Only this explicit call/booking action creates its queue membership.
            from crm_calling import ensure_manual_membership
            return ensure_manual_membership(con,lead_id)
    if not row:raise ValueError('This lead is not in an imported calling list.')
    return row['list_id']

def history(con,rows):
    latest={}
    for event in con.execute('SELECT lead_id,outcome,called_at AS created_at FROM crm_call_items WHERE called_at IS NOT NULL ORDER BY called_at'):
        latest[event['lead_id']]=dict(event)
    for event in con.execute('SELECT lead_id,outcome,created_at FROM crm_call_events ORDER BY created_at,id'):
        if event['created_at'] >= latest.get(event['lead_id'],{}).get('created_at',''):
            latest[event['lead_id']]=dict(event)
    for row in rows:
        row['company_timezone']=resolve(row)
        event=latest.get(row['id'])
        row['last_called_at']=event['created_at'] if event else None
        row['last_call_outcome']=event['outcome'] if event else None
    return rows

def imported(include_unassigned=True):
    from crm_calling import schema
    with store.connect() as con:
        schema(con)
        membership="(l.stage='Cold' OR EXISTS(SELECT 1 FROM crm_call_items i WHERE i.lead_id=l.id AND i.list_id NOT IN ('dm-leads','warm-leads')))" if include_unassigned else "EXISTS(SELECT 1 FROM crm_call_items i WHERE i.lead_id=l.id AND i.list_id NOT IN ('dm-leads','warm-leads'))"
        rows=[dict(r) for r in con.execute('''SELECT l.*,
            EXISTS(SELECT 1 FROM crm_call_items pi JOIN crm_call_lists pl ON pl.id=pi.list_id
                   WHERE pi.lead_id=l.id AND pl.priority_schedule='mobile-opening') AS mobile_priority,
            EXISTS(SELECT 1 FROM crm_call_items pi JOIN crm_call_lists pl ON pl.id=pi.list_id
                   WHERE pi.lead_id=l.id AND pl.priority_schedule='saturday') AS saturday_priority,
            EXISTS(SELECT 1 FROM crm_call_items pi JOIN crm_call_lists pl ON pl.id=pi.list_id
                   WHERE pi.lead_id=l.id AND pl.priority_schedule='early-morning') AS early_priority,
            COALESCE(n.text,(SELECT SUBSTR(text,INSTR(text,CHAR(10))+1) FROM crm_notes WHERE lead_id=l.id AND text LIKE 'Phone: %' AND INSTR(text,CHAR(10))>0 ORDER BY id DESC LIMIT 1),'') AS call_notes,COALESCE(n.version,0) AS note_version
            FROM crm_leads l LEFT JOIN crm_call_notes n ON n.lead_id=l.id
            WHERE l.is_test=0 AND l.stage NOT IN ('Outreach','Archived','Test')
            AND l.status NOT IN ('Won','Lost','Call booked')
            AND NOT EXISTS(SELECT 1 FROM crm_followup_removals f WHERE f.lead_id=l.id)
            AND NOT EXISTS(SELECT 1 FROM crm_call_items h WHERE h.lead_id=l.id AND h.list_id IN ('dm-leads','warm-leads'))
            AND '''+membership)]
        return history(con,rows)


def research_items():
    from crm_research import researched_hours
    result=[]
    for lead in imported(include_unassigned=True):
        if lead.get('last_called_at'):continue
        try:
            zone=resolve(lead)
            ZoneInfo(zone)
            known=researched_hours(json.loads(lead.get('business_hours') or '{}'),require_weekly=True)
        except (ValueError,TypeError,KeyError):known=False
        if not zone or not known:
            result.append(dict(lead,outcome=None,called_at=None,research_needed=True))
    result.sort(key=lambda lead:(lead['created_at'],lead['id']),reverse=True)
    for index,lead in enumerate(result):lead['position']=index
    return result

def windows(lead,target):
    try:
        weekly=json.loads(lead.get('business_hours') or '{}').get('weekly',{})
        zone=ZoneInfo(resolve(lead))
    except (ValueError,TypeError,KeyError):return []
    if not isinstance(weekly,dict):return []
    result=[]
    # Include the local prior day for overnight periods crossing into the target day.
    for delta in (-1,0,1):
        day=target+timedelta(days=delta)
        for start,end in weekly.get(str(day.weekday()),[]):
            local_start=datetime.combine(day,datetime.min.time(),zone)+timedelta(minutes=start)
            local_end=datetime.combine(day,datetime.min.time(),zone)+timedelta(minutes=end+(1440 if end<start else 0))
            a=(local_start.astimezone(HOME).date()-target).days*1440+local_start.astimezone(HOME).hour*60+local_start.astimezone(HOME).minute
            b=(local_end.astimezone(HOME).date()-target).days*1440+local_end.astimezone(HOME).hour*60+local_end.astimezone(HOME).minute
            if a<1440 and b>0:result.append((max(0,a),min(1440,b)))
    merged=[]
    for a,b in sorted(result):
        if merged and a<=merged[-1][1]:merged[-1]=(merged[-1][0],max(merged[-1][1],b))
        else:merged.append((a,b))
    return merged

def saturday_hours_priority(lead,target):
    """Deprioritize ambiguous source hours without changing the published facts."""
    hours=json.loads(lead.get('business_hours') or '{}')
    zone=ZoneInfo(resolve(lead))
    suspect=False
    for delta in (-1,0,1):
        day=target+timedelta(days=delta)
        for start,end in hours.get('weekly',{}).get(str(day.weekday()),[]):
            local_start=datetime.combine(day,datetime.min.time(),zone)+timedelta(minutes=start)
            local_end=datetime.combine(day,datetime.min.time(),zone)+timedelta(minutes=end+(1440 if end<start else 0))
            # Judge original company-local hours, not a noon produced by conversion.
            if local_start.astimezone(HOME).date()>target or local_end.astimezone(HOME)<=datetime.combine(target,datetime.min.time(),HOME):
                continue
            if start in (0,720) or end in (0,720,1440) or end<start:
                suspect=True
    sourced=all(hours.get(key) for key in ('source','source_url','checked_at'))
    return (int(suspect),int(not sourced))

def early_morning_periods(lead,target):
    """Use evidenced staffed hours, never 24-hour or overnight placeholders."""
    from crm_research import researched_hours
    try:
        hours=json.loads(lead.get('business_hours') or '{}')
        if not researched_hours(hours,require_weekly=True):return []
        zone=ZoneInfo(resolve(lead))
        window_start=datetime.combine(target,datetime.min.time(),HOME)+timedelta(minutes=300)
        window_end=window_start+timedelta(minutes=120)
        for delta in (-1,0,1):
            day=target+timedelta(days=delta)
            for start,end in hours['weekly'].get(str(day.weekday()),[]):
                local_start=datetime.combine(day,datetime.min.time(),zone)+timedelta(minutes=start)
                local_end=datetime.combine(day,datetime.min.time(),zone)+timedelta(minutes=end+(1440 if end<start else 0))
                contributes=local_start.astimezone(HOME)<window_end and local_end.astimezone(HOME)>window_start
                if contributes and (start in (0,720) or end in (0,1440) or end<=start or end-start>=1380):
                    return []
    except (ValueError,TypeError,KeyError):return []
    return windows(lead,target)

def mobile_queue(rows,instant=None):
    """Keep the entire new batch before older leads without inventing unknown hours."""
    today=(instant or datetime.now(timezone.utc)).astimezone(HOME).date()
    target=today+timedelta(days=(7-today.weekday())%7 if today.weekday()>4 else 0)
    picked=[]
    for lead in rows:
        if lead.get('last_called_at') or lead.get('is_test') or lead.get('status') in ('Won','Lost','Call booked') or lead.get('stage') in ('Outreach','Archived','Test'):continue
        row=dict(lead,outcome=None,called_at=None,opening_minute=None,closing_minute=None,schedule_date=target.isoformat(),research_needed=True)
        try:
            from crm_research import researched_hours
            hours=json.loads(lead.get('business_hours') or '{}')
            if not resolve(lead) or not researched_hours(hours,require_weekly=True):raise ValueError('Unverified hours or time zone')
            for delta in range(7):
                day=target+timedelta(days=delta)
                if day.weekday()>4:continue
                if str(day.weekday()) not in hours['weekly']:break  # missing does not mean closed
                periods=hours['weekly'][str(day.weekday())]
                if not periods:continue
                if any(a==0 or b==1440 or b<=a for a,b in periods):break  # no staffed opening established
                converted=windows(lead,day)
                if not converted:break
                row.update(opening_minute=min(a for a,b in converted),closing_minute=max(b for a,b in converted),schedule_date=day.isoformat(),research_needed=False)
                break
        except (ValueError,TypeError,KeyError):pass
        row['_opening_rank']=((date_from_iso(row['schedule_date'])-target).days*1440+row['opening_minute']) if row['opening_minute'] is not None else 999999
        picked.append(row)
    picked.sort(key=lambda r:(not bool(r.get('mobile_priority')),r['_opening_rank'],r['company'].casefold(),r['id']))
    for i,row in enumerate(picked):row['position']=i;row.pop('_opening_rank',None)
    return picked

def date_from_iso(value):
    return datetime.fromisoformat(value).date()

def select(kind,rows,instant=None):
    if kind==MOBILE_KIND:return mobile_queue(rows,instant)
    if kind not in NAMES:raise ValueError('Choose a calling list.')
    today=(instant or datetime.now(timezone.utc)).astimezone(HOME).date()
    if kind in ('saturday','sunday'):
        weekday=5 if kind=='saturday' else 6
        target=today+timedelta(days=(weekday-today.weekday())%7)
    else:
        target=today+timedelta(days=(7-today.weekday())%7 if today.weekday()>4 else 0)
    picked=[]
    for lead in rows:
        if lead.get('last_called_at') or lead.get('is_test') or lead.get('status') in ('Won','Lost','Call booked') or lead.get('stage') in ('Outreach','Archived','Test'):
            continue
        periods=early_morning_periods(lead,target) if kind=='early-morning' else windows(lead,target)
        try:
            z=ZoneInfo(resolve(lead))
            offset=(datetime.combine(target,datetime.min.time(),z).utcoffset()-datetime.combine(target,datetime.min.time(),HOME).utcoffset()).total_seconds()/3600
        except (ValueError,TypeError,KeyError):continue
        if kind=='early-morning':matches=[p for p in periods if p[0]<420 and p[1]>300]
        elif kind=='morning':matches=[p for p in periods if p[0]<=360<p[1]] if offset in (1,2) else []
        elif kind=='daytime':matches=[p for p in periods if p[0]<1020 and p[1]>420] if offset<=0 else []
        elif kind=='evening':matches=[p for p in periods if p[0]<1200 and p[1]>1020]
        else:matches=periods
        if not matches:continue
        row=dict(lead);row.update(outcome=lead.get('last_call_outcome'),called_at=lead.get('last_called_at'),
            opening_minute=min(p[0] for p in matches),closing_minute=max(p[1] for p in matches),schedule_date=target.isoformat())
        picked.append(row)
    picked.sort(key=lambda r:((0 if r.get('mobile_priority') else 1,)+((0 if r.get('early_priority') else 1,) if kind=='early-morning' else saturday_hours_priority(r,target)+(0 if r.get('saturday_priority') else 1,) if kind=='saturday' else ())+
                             (r['opening_minute'],r['company'].casefold(),r['id'])))
    for i,row in enumerate(picked):row['position']=i
    return picked

def lists():
    rows=imported();result=[]
    if any(r.get('mobile_priority') for r in rows):
        result.append(dict(id='schedule:'+MOBILE_KIND,name=MOBILE_NAME,total=len(mobile_queue(rows)),completed=0,kind=MOBILE_KIND,description=MOBILE_DESCRIPTION,scheduled=True))
    for kind,name in NAMES.items():
        selected=select(kind,rows)
        result.append(dict(id='schedule:'+kind,name='BMT USA Marketing Leads '+name+' List 1',
            total=len(selected),completed=sum(bool(r['last_called_at']) for r in selected),
            kind=kind,description=DESCRIPTIONS[kind],scheduled=True))
    return result

def items(list_id):return research_items() if kind_for(list_id)=='research' else select(kind_for(list_id),imported())
