"""Callback queue and moving completed follow-ups back to Called."""
import json
from datetime import date
import crm_store as store
import crm_calling as calling
from crm_company_timezone import resolve


def schema(con):
    calling.schema(con)
    con.execute('CREATE TABLE IF NOT EXISTS crm_followup_removals (lead_id INTEGER PRIMARY KEY REFERENCES crm_leads(id), previous TEXT NOT NULL, removed_at TEXT NOT NULL)')


def eligible(lead):
    """Allow callback updates without changing an active prospect's stage."""
    return not lead['is_test'] and lead['stage'] not in ('Outreach','Archived') and lead['status'] not in ('Won','Lost','Call booked') and (lead['status']=='Follow-up' or bool(lead['follow_up']))


def rows():
    with store.connect() as con:
        schema(con)
        from crm_booking import schema as booking_schema,public_job
        booking_schema(con)
        pending={}
        for job in con.execute("SELECT * FROM crm_booking_jobs WHERE state!='abandoned' ORDER BY updated_at"):
            pending[job['lead_id']]=public_job(dict(job),con)
        result=[]
        for row in con.execute("SELECT l.*,COALESCE(n.text,'') AS call_notes,COALESCE(n.version,0) AS note_version FROM crm_leads l LEFT JOIN crm_call_notes n ON n.lead_id=l.id"):
            lead=dict(row)
            # Interested prospects keep their next steps in Active prospects.
            if lead['stage']=='Prospect' or not eligible(lead):continue
            events=[dict(e) for e in con.execute('SELECT outcome,created_at FROM crm_call_events WHERE lead_id=? ORDER BY created_at DESC,id DESC',(lead['id'],))]
            lead['company_timezone']=resolve(lead)
            lead.update(call_count=len(events),last_called_at=events[0]['created_at'] if events else None,last_call_outcome=events[0]['outcome'] if events else None,call_history=events[:10])
            lead['booking_job']=pending.get(lead['id'])
            if not lead['call_notes']:
                note=con.execute("SELECT text FROM crm_notes WHERE lead_id=? AND text LIKE 'Phone: %' ORDER BY id DESC LIMIT 1",(lead['id'],)).fetchone()
                if note and '\n' in note['text']:lead['call_notes']=note['text'].split('\n',1)[1]
            result.append(lead)
        return sorted(result,key=lambda l:l['company'].lower())


def update(lead_id,p):
    if not isinstance(p,dict) or type(p.get('revision')) is not int:raise ValueError('Refresh the prospect before saving.')
    action=p.get('action')
    if action not in ('save','No answer','Follow up','Not interested','remove','restore','nurture','promote'):raise ValueError('Choose a follow-up action.')
    text=p.get('notes','');day=p.get('follow_up') or None
    if not isinstance(text,str) or len(text)>10000:raise ValueError('Keep notes under 10,000 characters.')
    if day:date.fromisoformat(day)
    if action=='promote':
        reason=p.get('reason','')
        if not isinstance(reason,str) or not reason.strip() or len(reason)>4000:
            raise ValueError('Add your reason for moving this company to Active prospects, under 4,000 characters.')
        tier=p.get('prospect_tier',2)
        if isinstance(tier,str) and tier in ('1','2'):tier=int(tier)
        tier=store.valid_prospect_tier(tier)
    with store.connect() as con:
        schema(con);con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone()
        if not row:raise LookupError('Prospect not found.')
        lead=dict(row)
        if lead['revision']!=p['revision']:raise store.Conflict('This prospect changed elsewhere. Refresh before saving.')
        stamp=store.now()
        if action=='restore':
            removed=con.execute('SELECT * FROM crm_followup_removals WHERE lead_id=?',(lead_id,)).fetchone()
            if not removed or lead['stage'] not in ('Cold','Archived') or lead['status'] not in ('Contacted','Lost'):raise ValueError('This prospect is no longer a removed follow-up.')
            old=json.loads(removed['previous'])
            con.execute('UPDATE crm_leads SET status=?,stage=?,follow_up=?,revision=revision+1,updated_at=? WHERE id=?',(old['status'],old['stage'],old['follow_up'],stamp,lead_id))
            con.execute('DELETE FROM crm_followup_removals WHERE lead_id=?',(lead_id,))
        else:
            if not eligible(lead):raise ValueError('Choose an active callback prospect. Outreach conversations stay in Outreach until handed to Calling.')
            if action=='promote' and lead['stage']!='Cold':raise ValueError('Choose a company in Follow-ups to move to Active prospects.')
            if action=='remove' and lead['stage']=='Prospect':action='nurture'
            from crm_booking import schema as booking_schema,ensure_schedule_ready,correction_schema
            booking_schema(con)
            job=con.execute("SELECT * FROM crm_booking_jobs WHERE lead_id=? AND state!='abandoned' ORDER BY updated_at DESC LIMIT 1",(lead_id,)).fetchone()
            returned_meeting=(lead['stage']=='Prospect' and lead['status'] in ('Follow-up','Contacted') and lead['meeting_followup_reason'] in ('reschedule_pending','no_show'))
            if job and not (returned_meeting and job['state']=='complete' and not job['busy']):raise ValueError('Review this prospect’s existing booking first.')
            ensure_schedule_ready(con,lead_id);correction_schema(con)
            if con.execute("SELECT 1 FROM crm_booking_corrections WHERE lead_id=? AND state!='complete'",(lead_id,)).fetchone():raise ValueError('Finish the pending booking email correction first.')
            if action=='nurture' and lead['stage']!='Prospect':raise ValueError('Choose an active prospect to move to Tier 2.')
            n=con.execute('SELECT * FROM crm_call_notes WHERE lead_id=?',(lead_id,)).fetchone()
            version=n['version'] if n else 0
            if type(p.get('note_version')) is not int or p.get('note_version')!=version:raise store.Conflict('Call notes changed elsewhere. Refresh before saving.')
            con.execute('INSERT OR REPLACE INTO crm_call_notes VALUES(?,?,?,?)',(lead_id,text,version+1,stamp))
            if action=='promote':
                next_day=day if 'follow_up' in p else lead['follow_up']
                con.execute("UPDATE crm_leads SET stage='Prospect',prospect_tier=?,follow_up=?,revision=revision+1,updated_at=? WHERE id=?",(tier,next_day,stamp,lead_id))
                note=f'Manually moved from Follow-ups to Active prospects — Tier {tier} by Michael.\nOwner decision / rationale: '+reason.strip()
                con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',(lead_id,'Michael',note,stamp))
            elif action=='nurture':
                con.execute("UPDATE crm_leads SET prospect_tier=2,status='Contacted',follow_up=NULL,revision=revision+1,updated_at=? WHERE id=?",(stamp,lead_id))
                con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',(lead_id,'Michael','Moved to Tier 2 for ongoing nurturing in Active prospects. Contact and meeting history retained.',stamp))
            elif action=='remove':
                con.execute('INSERT OR REPLACE INTO crm_followup_removals VALUES(?,?,?)',(lead_id,json.dumps({k:lead[k] for k in ('status','stage','follow_up')}),stamp))
                con.execute("UPDATE crm_leads SET status='Contacted',stage='Cold',follow_up=NULL,revision=revision+1,updated_at=? WHERE id=?",(stamp,lead_id))
            else:
                status='Lost' if action=='Not interested' else 'Follow-up'
                con.execute('UPDATE crm_leads SET status=?,follow_up=?,updated_at=?,revision=revision+1 WHERE id=?',(status,None if action=='Not interested' else day,stamp,lead_id))
                if action!='save':
                    con.execute("UPDATE crm_leads SET contact_method='Phone',last_contacted_at=? WHERE id=?",(stamp,lead_id))
                    note=con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',(lead_id,'Michael','Phone: '+action+('\n'+text.strip() if text.strip() else ''),stamp)).lastrowid
                    calling.record_event(con,'note:'+str(note),lead_id,action,stamp)
        return dict(ok=True,revision=lead['revision']+1)
