"""Conversation view over confirmed outreach; viewing never marks a reply answered."""
from datetime import datetime, timezone
import crm_store as store


def schema(con):
    con.execute('''CREATE TABLE IF NOT EXISTS crm_outreach_read (
        lead_id INTEGER PRIMARY KEY REFERENCES crm_leads(id), seen_through INTEGER NOT NULL DEFAULT 0)''')
    con.execute('''CREATE TABLE IF NOT EXISTS crm_outreach_call_handoffs (
        lead_id INTEGER PRIMARY KEY REFERENCES crm_leads(id), pushed_at TEXT NOT NULL,
        summary TEXT NOT NULL, channel TEXT NOT NULL, account TEXT NOT NULL,
        list_id TEXT NOT NULL DEFAULT 'dm-leads')''')
    columns={r[1] for r in con.execute('PRAGMA table_info(crm_outreach_call_handoffs)')}
    if 'contacted_at' not in columns:
        con.execute('ALTER TABLE crm_outreach_call_handoffs ADD COLUMN contacted_at TEXT')
    if 'list_id' not in columns:
        con.execute("ALTER TABLE crm_outreach_call_handoffs ADD COLUMN list_id TEXT NOT NULL DEFAULT 'dm-leads'")


def instant(value):
    if not value:return 0
    try:return datetime.fromisoformat(value.replace('Z','+00:00')).replace(tzinfo=timezone.utc).timestamp() if len(value)==10 else datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()
    except (ValueError,TypeError):return 0


def snapshot(operator=False,compact=False,lead_id=None,now=None):
    import crm_outreach_system as machine
    with store.connect() as con:
        machine.schema(con);schema(con)
        prospects=[dict(r) for r in con.execute('SELECT * FROM crm_ai_prospects WHERE sent_at IS NOT NULL AND lead_id IS NOT NULL')]
        handoffs={r['lead_id']:dict(r) for r in con.execute('SELECT * FROM crm_outreach_call_handoffs')}
        from crm_calling import schema as calling_schema
        calling_schema(con)
        for lid,handoff in handoffs.items():
            item=con.execute('SELECT outcome FROM crm_call_items WHERE lead_id=? AND list_id=?',(lid,handoff['list_id'])).fetchone()
            handoff['completed']=bool((item and item['outcome']) or con.execute('SELECT 1 FROM crm_followup_removals WHERE lead_id=?',(lid,)).fetchone())
        by_lead={}
        for p in prospects:by_lead.setdefault(p['lead_id'],[]).append(p)
        seen={r['lead_id']:r['seen_through'] for r in con.execute('SELECT * FROM crm_outreach_read')}
        messages={}
        for r in con.execute('SELECT rowid AS sequence,* FROM crm_ai_messages ORDER BY rowid'):
            messages.setdefault(r['prospect_id'],[]).append(dict(r))
        pending={r['id'] for r in machine.intelligence.pending(con)}
        notes={}
        for r in con.execute('SELECT * FROM crm_notes ORDER BY id'):
            notes.setdefault(r['lead_id'],[]).append(dict(r))
        rows=[]
        for raw in con.execute('SELECT * FROM crm_leads'):
            lead=dict(raw)
            if lead_id is not None and lead['id']!=lead_id:continue
            linked=by_lead.get(lead['id'],[])
            if lead['stage']!='Outreach' and not linked and lead['id'] not in handoffs:continue
            timeline=[];last_check='';newest_inbound=0;needs_reply=False;uncertain=False;stopped=False
            for p in linked:
                last_check=max(last_check,p['last_thread_check'] or '')
                stopped=stopped or p['state']=='stopped' or p['conversation_stage']=='Not interested'
                timeline.append(dict(id='intro:'+p['id'],direction='outbound',text=p['message'],at=p['sent_at'],state='sent',classification='Introduction',source_url=p['profile_url']))
                for m in messages.get(p['id'],[]):
                    if m['direction']=='inbound' and m['classification']!='Auto-reply':newest_inbound=max(newest_inbound,m['sequence'])
                    needs_reply=needs_reply or m['id'] in pending
                    uncertain=uncertain or (m['direction']=='outbound' and m['state'] in ('unconfirmed','blocked','sending'))
                    timeline.append(dict(id=m['id'],direction=m['direction'],text=m['text'],at=m['observed_at'],state=m['state'],classification=m['classification'],source_url=m['source_url']))
            if not linked:
                for n in notes.get(lead['id'],[]):
                    if '\nExact message:\n' in n['text']:
                        text=n['text'].split('\nExact message:\n',1)[1].split('\nResponse:',1)[0]
                        original=handoffs.get(lead['id'],{}).get('contacted_at') or lead['last_contacted_at']
                        timeline.append(dict(id='note:'+str(n['id']),direction='outbound',text=text,at=original or n['created_at'],state='sent',classification='Introduction',source_url=''))
            timeline.sort(key=lambda m:instant(m['at']))
            latest=timeline[-1] if timeline else None
            booked=lead['status']=='Call booked' or any(p['conversation_stage']=='Booked' for p in linked)
            state='Meeting booked' if booked else 'Waiting on them'
            if needs_reply:state='Needs reply'
            if uncertain:state='Needs review'
            if stopped or lead['status'] in ('Won','Lost'):state='Closed'
            if not timeline and not lead['last_contacted_at']:state='Date not recorded'
            # Filing is a reversible view, not a deletion or stop-contact instruction.
            # A human reply or pending review always keeps a conversation visible.
            human_reply=any(m['direction']=='inbound' and m['classification']!='Auto-reply' for m in timeline)
            outbound=[m['at'] for m in timeline if m['direction']=='outbound' and m['state']=='sent' and instant(m['at'])]
            contacted=max(outbound,key=instant) if outbound else handoffs.get(lead['id'],{}).get('contacted_at') or lead['last_contacted_at']
            new_reply=newest_inbound>seen.get(lead['id'],0)
            handoff=handoffs.get(lead['id'])
            followup=bool(lead['follow_up'] or lead['status']=='Follow-up')
            archived=bool(state=='Waiting on them' and not human_reply and not new_reply and not handoff and not followup and instant(contacted) and (now or datetime.now(timezone.utc)).timestamp()-instant(contacted)>=3*86400)
            if handoff:lead.update(contact_method=handoff['channel'],contact_account=handoff['account'])
            elif linked:lead['contact_method']=max(linked,key=lambda p:instant(p['sent_at']))['channel']+' DM'
            row=dict(lead,conversation_state=state,new_reply=new_reply,
                inbound_sequence=newest_inbound,last_checked_at=last_check or None,
                last_activity_at=latest['at'] if latest else contacted,
                last_message=latest,conversation=timeline,linked_to_system=bool(linked),
                outreach_archived=archived,has_human_reply=human_reply,dm_call_handoff=handoff,
                last_dm_contacted_at=contacted,outreach_followup=followup)
            if compact:row.pop('conversation')
            rows.append(row)
        cfg=machine.config(con)
        running=con.execute("SELECT id FROM crm_ai_runs WHERE state='running' AND mode='check'").fetchone()
        return dict(conversations=rows,checked_at=store.now(),operator=operator,check_queued=bool(cfg['manual_check']),check_running=bool(running),heartbeat=cfg['heartbeat'],automation_enabled=bool(cfg['enabled']))


def push_to_call_list(lead_id,payload):
    """Explicit human handoff; retain the same lead and never create a call event."""
    import re,json
    import crm_calling as calling
    from crm_appointments import ZONES
    from crm_research import validate_hours,researched_hours
    if not isinstance(payload,dict) or not (payload.get('agreed') is True or payload.get('manually_selected') is True):raise ValueError('Confirm they agreed to a phone call or explicitly select a manual handoff.')
    manual=payload.get('agreed') is not True
    list_id=payload.get('list_id','warm-leads' if payload.get('manually_selected') is True else 'dm-leads')
    names={'dm-leads':'DM leads','warm-leads':'Warm Leads'}
    if not isinstance(list_id,str) or list_id not in names:raise ValueError('Choose Warm Leads or DM leads.')
    if list_id=='dm-leads' and payload.get('agreed') is not True:raise ValueError('DM leads requires confirmation they agreed to a phone call.')
    list_name=names[list_id]
    if type(payload.get('revision')) is not int:raise ValueError('Refresh the conversation before pushing it.')
    summary=payload.get('summary','')
    phone=payload.get('phone','')
    if not isinstance(summary,str) or not summary.strip() or len(summary)>4000:raise ValueError('Add a short call context, under 4,000 characters.')
    if not isinstance(phone,str):raise ValueError('Add a valid US phone number.')
    digits=calling.phone_key(phone)
    if not re.fullmatch(r'[2-9]\d{2}[2-9]\d{6}',digits):raise ValueError('Add a 10-digit US phone number, with optional +1.')
    row=next(iter(snapshot(lead_id=lead_id)['conversations']),None)
    if not row:raise ValueError('Choose an existing outreach conversation.')
    if row['conversation_state']=='Closed':raise ValueError('Closed or opted-out conversations cannot be pushed to calling.')
    with store.connect() as con:
        schema(con);calling.schema(con);con.execute('BEGIN IMMEDIATE')
        lead=con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone()
        if lead['status'] in ('Won','Lost','Call booked'):raise ValueError('This company is already booked or closed.')
        handoff=con.execute('SELECT * FROM crm_outreach_call_handoffs WHERE lead_id=?',(lead_id,)).fetchone()
        item=con.execute('SELECT outcome FROM crm_call_items WHERE lead_id=? AND list_id=?',(lead_id,list_id)).fetchone()
        removed=con.execute('SELECT 1 FROM crm_followup_removals WHERE lead_id=?',(lead_id,)).fetchone()
        completed=bool((item and item['outcome']) or removed)
        if handoff and handoff['list_id']==list_id and not completed:return dict(ok=True,duplicate=True,list_id=list_id,lead_id=lead_id)
        if handoff and handoff['list_id']==list_id and payload.get('new_call_cycle') is not True:raise ValueError('This calling cycle is finished. Explicitly reopen it to add another call, keeping the history.')
        if handoff and handoff['list_id']!='warm-leads' and handoff['list_id']!=list_id:raise ValueError('This company is already in DM leads.')
        if lead['revision']!=payload['revision']:raise store.Conflict('This company changed. Refresh before pushing it to calling.')
        zone=payload.get('zone') or lead['lead_timezone']
        if zone not in set(ZONES.values()):raise ValueError('Verify and save the company time zone before moving it to '+list_name+'.')
        try:
            hours=validate_hours(json.loads(lead['business_hours'] or '{}'))
            if not researched_hours(hours):raise ValueError()
        except (ValueError,TypeError,AttributeError):
            raise ValueError('Research and save business hours with a source and check date before moving this company to '+list_name+'. If hours are not published, record that explicitly instead of guessing.') from None
        # Recheck opt-out evidence inside the write transaction.
        if con.execute("SELECT 1 FROM crm_ai_prospects WHERE lead_id=? AND (state='stopped' OR conversation_stage='Not interested')",(lead_id,)).fetchone():raise ValueError('This company has opted out.')
        stamp=store.now();formatted=f'{digits[:3]}-{digits[3:6]}-{digits[6:]}'
        con.execute('INSERT OR IGNORE INTO crm_call_lists(id,name,created_at) VALUES(?,?,?)',(list_id,list_name,stamp))
        position=con.execute('SELECT COALESCE(MAX(position),-1)+1 FROM crm_call_items WHERE list_id=?',(list_id,)).fetchone()[0]
        con.execute("DELETE FROM crm_call_items WHERE lead_id=? AND list_id IN ('warm-leads','dm-leads')",(lead_id,))
        con.execute('INSERT INTO crm_call_items(list_id,lead_id,position) VALUES(?,?,?)',(list_id,lead_id,position))
        con.execute('DELETE FROM crm_followup_removals WHERE lead_id=?',(lead_id,))
        context=summary.strip()
        note='DM call agreed — added to '+list_name+'.\n'+context
        if manual:
            disclaimer='Manually selected by Michael; no phone-call agreement recorded'
            note=disclaimer+' — added to '+list_name+'.\n'+context
            context=disclaimer+'\n'+context
        con.execute('''INSERT INTO crm_outreach_call_handoffs(lead_id,pushed_at,summary,channel,account,contacted_at,list_id) VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(lead_id) DO UPDATE SET pushed_at=excluded.pushed_at,summary=excluded.summary,list_id=excluded.list_id''',
            (lead_id,stamp,context,row['contact_method'] or '',row['contact_account'] or '',row['last_dm_contacted_at'],list_id))
        # Permission to call is not interest in working with us. Keep existing
        # prospects active, but make other outreach contacts eligible for Calling.
        con.execute("UPDATE crm_leads SET phone=?,lead_timezone=?,stage=CASE WHEN stage='Outreach' THEN 'Cold' ELSE stage END,updated_at=?,revision=revision+1 WHERE id=?",(formatted,zone,stamp,lead_id))
        con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',(lead_id,'Michael',note,stamp))
    return dict(ok=True,list_id=list_id,lead_id=lead_id)


def mark_read(lead_id,sequence):
    if type(sequence) is not int or sequence<0:raise ValueError('Provide the displayed reply sequence.')
    import crm_outreach_system as machine
    with store.connect() as con:
        machine.schema(con);schema(con)
        valid=con.execute("SELECT MAX(m.rowid) FROM crm_ai_messages m JOIN crm_ai_prospects p ON p.id=m.prospect_id WHERE p.lead_id=? AND m.direction='inbound'",(lead_id,)).fetchone()[0] or 0
        if sequence>valid:raise ValueError('Refresh the conversation before marking it read.')
        if not con.execute('SELECT 1 FROM crm_leads WHERE id=?',(lead_id,)).fetchone():raise ValueError('Lead not found.')
        con.execute('INSERT INTO crm_outreach_read VALUES (?,?) ON CONFLICT(lead_id) DO UPDATE SET seen_through=MAX(seen_through,excluded.seen_through)',(lead_id,sequence))


def record_manual_reply(lead_id,p):
    """Log an evidenced reply already sent by the owner; never send or resume a worker."""
    import hashlib
    from datetime import timedelta
    from urllib.parse import urlparse
    import crm_outreach_system as machine
    if not isinstance(p,dict):raise ValueError('Provide the confirmed outgoing reply details.')
    reply_to=machine.short(p,'reply_to',200)
    external_key=machine.short(p,'external_key',1000)
    text=p.get('text')
    if not isinstance(text,str) or not text.strip() or len(text)>10000:
        raise ValueError('Provide the exact sent reply, under 10,000 characters.')
    source=machine.url(p.get('source_url'),'verified conversation')
    proof=machine.intelligence.evidence(p.get('proof'),'the manually sent reply')
    try:
        sent=datetime.fromisoformat(p.get('sent_at','').replace('Z','+00:00'))
        if sent.tzinfo is None or sent.utcoffset() is None:raise ValueError()
        sent=sent.astimezone(timezone.utc)
        if sent>datetime.now(timezone.utc)+timedelta(minutes=2):raise ValueError()
    except (ValueError,TypeError,AttributeError):
        raise ValueError('Use the actual, timezone-aware send time; it cannot be in the future.') from None
    sent_at=sent.isoformat(timespec='seconds')
    with store.connect() as con:
        machine.schema(con);schema(con);con.commit();con.execute('BEGIN IMMEDIATE')
        lead=con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone()
        if not lead:raise LookupError('Lead not found.')
        incoming=con.execute('''SELECT m.rowid AS sequence,m.*,p.lead_id,p.channel,p.state AS prospect_state,
            p.conversation_stage FROM crm_ai_messages m JOIN crm_ai_prospects p ON p.id=m.prospect_id
            WHERE m.id=?''',(reply_to,)).fetchone()
        if not incoming or incoming['lead_id']!=lead_id or incoming['direction']!='inbound':
            raise ValueError('Choose the existing incoming message from this company.')
        domains={'Instagram':('instagram.com',),'Facebook':('facebook.com','messenger.com'),'Skool':('skool.com',)}
        domain=machine.host(source)
        if not any(domain==allowed or domain.endswith('.'+allowed) for allowed in domains.get(incoming['channel'],())):
            raise ValueError('Match the recorded conversation platform.')
        def thread(url):
            parsed=urlparse(url)
            return (machine.host(url),parsed.path.rstrip('/'),parsed.query)
        if thread(source)!=thread(incoming['source_url']):
            raise ValueError('Use the verified incoming message’s conversation URL.')
        if sent.timestamp()<instant(incoming['observed_at']):
            raise ValueError('The sent reply must follow the recorded incoming message.')
        existing=con.execute('''SELECT * FROM crm_ai_messages WHERE reply_to=? OR
            (prospect_id=? AND direction='outbound' AND external_key=?)''',
            (reply_to,incoming['prospect_id'],external_key)).fetchall()
        if existing:
            old=existing[0]
            if len(existing)==1 and old['direction']=='outbound' and old['state']=='sent' and old['reply_to']==reply_to and old['text']==text and thread(old['source_url'])==thread(source):
                return dict(ok=True,message_id=old['id'],duplicate=True)
            raise store.Conflict('A different or uncertain reply is already recorded. Review the thread before logging again.')
        if incoming['state']!='received':
            raise store.Conflict('This incoming message has already been handled. Refresh the conversation.')
        stopped=con.execute("SELECT 1 FROM crm_ai_prospects WHERE lead_id=? AND (state='stopped' OR conversation_stage IN ('Not interested','Closed'))",(lead_id,)).fetchone()
        opted_out=con.execute("SELECT 1 FROM crm_ai_messages m JOIN crm_ai_prospects p ON p.id=m.prospect_id WHERE p.lead_id=? AND m.direction='inbound' AND m.classification='Not interested'",(lead_id,)).fetchone()
        if stopped or opted_out or lead['status'] in ('Won','Lost') or lead['is_test'] or lead['stage']=='Archived':
            raise ValueError('Do not log a new outreach reply for an opted-out or closed conversation.')
        if con.execute("SELECT 1 FROM crm_ai_messages WHERE prospect_id=? AND direction='outbound' AND state IN ('sending','unconfirmed','blocked')",(incoming['prospect_id'],)).fetchone():
            raise store.Conflict('Resolve the existing uncertain outgoing reply before logging another.')
        message_id=hashlib.sha256((incoming['prospect_id']+'\nmanual-reply\n'+external_key).encode()).hexdigest()
        con.execute('''INSERT INTO crm_ai_messages(id,prospect_id,external_key,direction,text,observed_at,
            source_url,classification,reply_to,state,proof,run_id) VALUES(?,?,?,'outbound',?,?,?,'Reply',?,'sent',?,'')''',
            (message_id,incoming['prospect_id'],external_key,text,sent_at,source,reply_to,proof))
        con.execute("UPDATE crm_ai_messages SET state='answered' WHERE prospect_id=? AND direction='inbound' AND state='received' AND rowid<=?",(incoming['prospect_id'],incoming['sequence']))
        con.execute('''INSERT INTO crm_outreach_read VALUES (?,?) ON CONFLICT(lead_id)
            DO UPDATE SET seen_through=MAX(seen_through,excluded.seen_through)''',(lead_id,incoming['sequence']))
        if sent.timestamp()>=instant(lead['last_contacted_at']):
            con.execute('UPDATE crm_leads SET last_contacted_at=?,contact_method=? WHERE id=?',(sent_at,incoming['channel']+' DM',lead_id))
        con.execute('UPDATE crm_leads SET updated_at=?,revision=revision+1 WHERE id=?',(store.now(),lead_id))
        note='Outreach reply sent (manually confirmed)\nSent at: '+sent_at+'\n'+source+'\nMessage key: '+external_key+'\nExact message:\n'+text+'\nEvidence: '+proof
        con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',(lead_id,'Michael',note,store.now()))
        return dict(ok=True,message_id=message_id,duplicate=False)


def record_check(con,p):
    """Worker reports evidence from a real thread, including legacy manual sends."""
    from urllib.parse import urlparse
    import crm_outreach_system as machine
    machine.live_run(con,p.get('run_id'))
    schema(con)
    proof=machine.intelligence.evidence(p.get('proof'),'live thread inspection')
    lead=con.execute('SELECT * FROM crm_leads WHERE id=?',(p.get('lead_id'),)).fetchone()
    if not lead:raise ValueError('Choose an existing contacted lead.')
    row=con.execute('SELECT * FROM crm_ai_prospects WHERE lead_id=? AND sent_at IS NOT NULL ORDER BY sent_at DESC LIMIT 1',(lead['id'],)).fetchone()
    handoff=con.execute('SELECT * FROM crm_outreach_call_handoffs WHERE lead_id=?',(lead['id'],)).fetchone()
    if not row and lead['stage']!='Outreach' and not handoff:raise ValueError('Only existing outreach conversations can be checked.')
    channel=p.get('channel');source=machine.url(p.get('source_url'),'conversation')
    allowed={'Facebook':('facebook.com','messenger.com'),'Instagram':('instagram.com',),'Skool':('skool.com',)}
    host=(urlparse(source).hostname or '').removeprefix('www.')
    if channel not in allowed or not any(host==h or host.endswith('.'+h) for h in allowed[channel]):raise ValueError('Use the verified platform conversation link.')
    if row and row['channel']!=channel:raise ValueError('This conversation is tracked on a different platform.')
    incoming=p.get('messages',[])
    if not isinstance(incoming,list) or len(incoming)>50:raise ValueError('Provide up to 50 verified inbound messages.')
    if not row:
        contacted=handoff['contacted_at'] if handoff else lead['last_contacted_at']
        recorded_channel=handoff['channel'] if handoff else lead['contact_method']
        if not contacted:raise ValueError('Record the known original contact date before importing this thread.')
        if recorded_channel!=channel+' DM':raise ValueError('Match the recorded contact platform.')
        pid='inbox:'+str(lead['id'])
        original=''
        for n in con.execute('SELECT text FROM crm_notes WHERE lead_id=? ORDER BY id',(lead['id'],)):
            if '\nExact message:\n' in n['text']:original=n['text'].split('\nExact message:\n',1)[1].split('\nResponse:',1)[0]
        # No new send or conversion event is generated by importing a tracked thread.
        con.execute('''INSERT INTO crm_ai_prospects(id,identity,lead_id,company,location,trade,channel,profile_url,website,phone,email,ad_url,issue,improvement,scale_evidence,evidence,checked_at,message,state,created_at,sent_at,source_type)
          VALUES(?,?,?,?,?,'',?,?,?,?,?,'','','','',?,?,?,'sent',?,?,'existing_conversation')''',
          (pid,pid,lead['id'],lead['company'],lead['location'],channel,source,lead['website'],lead['phone'],lead['email'],proof,store.now(),original,store.now(),contacted))
        row=con.execute('SELECT * FROM crm_ai_prospects WHERE id=?',(pid,)).fetchone()
    added=0
    for item in incoming:
        if not isinstance(item,dict) or item.get('classification') not in ('Interested','Booking requested','Question','Not interested','Auto-reply','Other'):raise ValueError('Classify each verified inbound message.')
        text=machine.short(item,'text',10000)
        machine.intelligence.reject_outbound_echo(con,row,text)
        result=machine.intelligence.inbound(con,dict(item,text=text,source_url=source),row)
        added+=not result.get('duplicate',False)
        if handoff and not result.get('duplicate') and row['state']!='stopped' and row['conversation_stage']!='Not interested' and item['classification'] in ('Interested','Booking requested'):
            con.execute("UPDATE crm_leads SET stage='Prospect',status=CASE WHEN status IN ('New','Contacted') THEN 'Follow-up' ELSE status END,updated_at=?,revision=revision+1 WHERE id=? AND status NOT IN ('Won','Lost')",(store.now(),lead['id']))
        if item['classification']=='Not interested':con.execute("UPDATE crm_ai_prospects SET state='stopped',stop_reason='Not interested / do not contact again' WHERE id=?",(row['id'],))
        row=con.execute('SELECT * FROM crm_ai_prospects WHERE id=?',(row['id'],)).fetchone()
    con.execute('UPDATE crm_ai_prospects SET last_thread_check=? WHERE id=?',(store.now(),row['id']))
    return dict(ok=True,new_replies=added)
