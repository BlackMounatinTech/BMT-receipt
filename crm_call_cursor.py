"""Small shared calling position; outcomes advance it in the same transaction."""
import crm_store as store
import crm_calling as calling
import crm_schedules as schedules
from crm_company_timezone import resolve


def schema(con):
    calling.schema(con)
    con.execute('''CREATE TABLE IF NOT EXISTS crm_call_cursor (
        id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL,
        list_id TEXT NOT NULL, lead_id INTEGER, updated_at TEXT NOT NULL)''')
    con.execute('''CREATE TABLE IF NOT EXISTS crm_call_cursor_events (
        revision INTEGER PRIMARY KEY, completed_lead_id INTEGER)''')
    if not con.execute('SELECT 1 FROM crm_call_cursor WHERE id=1').fetchone():
        con.execute("INSERT OR IGNORE INTO crm_call_cursor VALUES(1,0,'',NULL,?)",(store.now(),))


def _row(con):
    return dict(con.execute('SELECT revision,list_id,lead_id,updated_at FROM crm_call_cursor WHERE id=1').fetchone())


def _lead(con, lead_id):
    row=con.execute('''SELECT l.*,COALESCE(n.text,'') AS call_notes,COALESCE(n.version,0) AS note_version
        FROM crm_leads l LEFT JOIN crm_call_notes n ON n.lead_id=l.id WHERE l.id=?''',(lead_id,)).fetchone()
    if row is None or row['stage'] in ('Email research','Archived'):return None
    lead=dict(row);lead['company_timezone']=resolve(lead)
    history=con.execute('''SELECT outcome,created_at FROM (
        SELECT outcome,created_at FROM crm_call_events WHERE lead_id=?
        UNION ALL SELECT outcome,called_at FROM crm_call_items WHERE lead_id=? AND called_at IS NOT NULL
        ) ORDER BY created_at DESC LIMIT 1''',(lead_id,lead_id)).fetchone()
    lead.update(last_called_at=history['created_at'] if history else None,
                last_call_outcome=history['outcome'] if history else None)
    return lead


def _eligible(con, list_id, lead_id):
    if type(lead_id) is not int or lead_id<=0:return None
    lead=_lead(con,lead_id)
    if not lead or lead['is_test'] or lead['stage'] not in ('Cold','Prospect') or lead['status'] in ('Won','Lost','Call booked'):return None
    if con.execute('SELECT 1 FROM crm_followup_removals WHERE lead_id=?',(lead_id,)).fetchone():return None
    from crm_booking import schema as booking_schema
    booking_schema(con)
    if con.execute("SELECT 1 FROM crm_booking_jobs WHERE lead_id=? AND state!='abandoned'",(lead_id,)).fetchone():return None
    kind=schedules.kind_for(list_id)
    if kind:
        if con.execute("SELECT 1 FROM crm_call_items WHERE lead_id=? AND list_id IN ('dm-leads','warm-leads')",(lead_id,)).fetchone():return None
        if lead['stage']!='Cold' and not con.execute('SELECT 1 FROM crm_call_items WHERE lead_id=?',(lead_id,)).fetchone():return None
        if kind=='research':
            from crm_research import researched_hours
            import json
            return lead if not lead['last_called_at'] and (not resolve(lead) or not researched_hours(json.loads(lead['business_hours']),require_weekly=True)) else None
        selected=schedules.select(kind,[lead])
        return selected[0] if selected else None
    item=con.execute('SELECT outcome FROM crm_call_items WHERE list_id=? AND lead_id=?',(list_id,lead_id)).fetchone()
    if not item or item['outcome']:return None
    if list_id in ('dm-leads','warm-leads'):
        import crm_outreach_inbox as inbox
        inbox.schema(con)
        handoff=inbox.call_handoffs(con).get(lead_id)
        if handoff:
            if handoff['completed'] or handoff['list_id']!=list_id:return None
            lead['dm_context']=handoff['summary']
        elif lead['last_called_at']:return None
    elif lead['last_called_at']:return None
    return lead


def _state(con, after=None):
    state=_row(con)
    if after is not None and state['revision']==after:return dict(revision=after,unchanged=True)
    state['completed_lead_ids']=[r[0] for r in con.execute(
        'SELECT completed_lead_id FROM crm_call_cursor_events WHERE revision>? AND completed_lead_id IS NOT NULL ORDER BY revision',
        (after if after is not None else 0,))]
    state['lead']=_lead(con,state['lead_id']) if state['lead_id'] else None
    return state


def read(after=None):
    with store.connect() as con:
        schema(con)
        return _state(con,after)


def _write(con, list_id, lead_id, completed=None):
    con.execute('UPDATE crm_call_cursor SET revision=revision+1,list_id=?,lead_id=?,updated_at=? WHERE id=1',(list_id,lead_id,store.now()))
    state=_row(con)
    con.execute('INSERT INTO crm_call_cursor_events VALUES(?,?)',(state['revision'],completed))
    return _state(con,state['revision']-1)


def select(payload):
    if not isinstance(payload,dict) or type(payload.get('revision')) is not int:
        raise ValueError('Refresh the shared calling position.')
    list_id=payload.get('list_id');lead_id=payload.get('lead_id')
    if not isinstance(list_id,str) or not list_id or len(list_id)>200:raise ValueError('Choose a calling list.')
    with store.connect() as con:
        schema(con);con.commit();con.execute('BEGIN IMMEDIATE')
        previous=_row(con)
        if previous['list_id']==list_id and previous['lead_id']==lead_id:return _state(con)
        if previous['revision']!=payload['revision']:raise store.Conflict('The other screen has moved to another company.')
        if lead_id is not None and not _eligible(con,list_id,lead_id):raise store.Conflict('This company is no longer waiting in that calling list.')
        if lead_id is None and not schedules.kind_for(list_id) and not con.execute('SELECT 1 FROM crm_call_lists WHERE id=?',(list_id,)).fetchone():
            raise ValueError('Choose a calling list.')
        return _write(con,list_id,lead_id)


def check_outcome(con, payload, list_id, lead_id):
    schema(con)
    row=_row(con)
    if type(payload.get('cursor_revision')) is not int or row['revision']!=payload['cursor_revision'] or row['list_id']!=list_id or row['lead_id']!=lead_id:
        raise store.Conflict('The other screen has already moved. The call was not recorded again.')
    if not _eligible(con,list_id,lead_id):
        raise store.Conflict('This company has already been called or moved out of this queue.')
    candidates=payload.get('next_ids',[])
    if not isinstance(candidates,list) or len(candidates)>10000 or any(type(i) is not int or i<=0 for i in candidates):
        raise ValueError('Refresh the next calling company.')


def advance(con, payload, list_id, completed):
    next_id=next((i for i in payload.get('next_ids',[]) if i!=completed and _eligible(con,list_id,i)),None)
    return _write(con,list_id,next_id,completed)


def advance_legacy(con, list_id, completed):
    """Older open tabs can still finish a call without leaving newer screens behind."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='crm_call_cursor'").fetchone():return None
    row=_row(con)
    if row['list_id']!=list_id or row['lead_id']!=completed:return None
    # Only a legacy outcome takes this compatibility path; normal synced actions
    # already carry candidate IDs and never rebuild a queue.
    rows=calling.items(list_id,uncalled_only=True)
    ids=[lead['id'] for lead in rows]
    index=ids.index(completed) if completed in ids else -1
    candidates=ids[index+1:]+ids[:index] if index>=0 else ids
    return advance(con,{'next_ids':candidates},list_id,completed)
