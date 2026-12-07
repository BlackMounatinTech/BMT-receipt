"""Saved company facts for the live sales-call opening."""
import json
import re
import sqlite3
import crm_store as store

FIELDS=('services','service_areas','google_reviews','project_photos','sources')
COACHING_SECTIONS=('opening','questions','presentation','objections','close')
COACHING_CONCERNS=('fit','lead_quality','budget','trust','capacity','decision','timing')
CLOSE_POSITIONS=('','open','considering','not_now','no')

def validate_coaching(value):
    if not isinstance(value,dict) or set(value)-set(COACHING_SECTIONS):
        raise ValueError('Check the meeting section check-ins.')
    result={}
    for section,item in value.items():
        fields={'warmth','discussed','concerns','resolved','notes','responses'}
        if section=='close':fields.add('position')
        if not isinstance(item,dict) or set(item)-fields:
            raise ValueError('Check the meeting section check-in fields.')
        warmth=item.get('warmth')
        if warmth is not None and (type(warmth) is not int or warmth not in (1,2,3)):
            raise ValueError('Choose warmth 1, 2 or 3, or leave it unrated.')
        discussed=item.get('discussed',False)
        if type(discussed) is not bool:
            raise ValueError('Check whether the section was discussed.')
        flags={}
        for key in ('concerns','resolved'):
            values=item.get(key,[])
            if (not isinstance(values,list) or len(values)>len(COACHING_CONCERNS)
                    or any(not isinstance(v,str) or v not in COACHING_CONCERNS for v in values)
                    or len(set(values))!=len(values)):
                raise ValueError('Choose each concern or resolved concern once from the available options.')
            flags[key]=list(values)
        if not set(flags['resolved']).issubset(flags['concerns']):
            raise ValueError('A resolved concern must also be selected as a concern.')
        notes=item.get('notes','')
        if not isinstance(notes,str) or len(notes)>3000:
            raise ValueError('Keep each section note under 3,000 characters.')
        responses=item.get('responses',{})
        if not isinstance(responses,dict) or len(responses)>30:
            raise ValueError('Keep at most 30 saved follow-up questions per section.')
        clean_responses={}
        for key,response in responses.items():
            if (not isinstance(key,str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,79}',key)
                    or not isinstance(response,dict) or set(response)!={'prompt','answer'}):
                raise ValueError('Check the saved follow-up questions and answers.')
            if (not isinstance(response['prompt'],str) or len(response['prompt'])>1500
                    or not isinstance(response['answer'],str) or len(response['answer'])>5000):
                raise ValueError('Keep each follow-up question under 1,500 characters and its answer under 5,000.')
            clean_responses[key]=dict(prompt=response['prompt'],answer=response['answer'])
        clean=dict(warmth=warmth,discussed=discussed,**flags,notes=notes.strip(),responses=clean_responses)
        if section=='close':
            position=item.get('position','')
            if not isinstance(position,str) or position not in CLOSE_POSITIONS:
                raise ValueError('Choose the current closing position.')
            clean['position']=position
        result[section]=clean
    return result

TEST_NAME='TEST — Sales Call'
TEST_EMAIL='michael@blackmountaintechnologies.ca'
RYAN_TEST_NAME='TEST — Ryan AI · Cedar Ridge Concrete'
def is_sales_test(lead):return bool(lead.get('is_test') and lead.get('company') in (TEST_NAME,RYAN_TEST_NAME) and lead.get('email','').lower()==TEST_EMAIL)

def test_prospect():
    from datetime import datetime,timezone
    from zoneinfo import ZoneInfo
    now=datetime.now(ZoneInfo('Etc/GMT+7'));start=now.replace(hour=9,minute=0,second=0,microsecond=0).astimezone(timezone.utc).isoformat(timespec='seconds')
    with store.connect() as con:
        con.execute('BEGIN IMMEDIATE')
        lead=con.execute('SELECT id FROM crm_leads WHERE company=? AND is_test=1',(TEST_NAME,)).fetchone()
        if lead:lid=lead['id']
        else:
            lid=con.execute("INSERT INTO crm_leads(company,contact,email,location,need,status,stage,is_test,call_zone,lead_timezone,call_start_utc,created_at,updated_at) VALUES(?,?,?,?,?,'New','Test',1,'Vancouver','Etc/GMT+7',?,?,?)",(TEST_NAME,'Michael',TEST_EMAIL,'Campbell River, BC','Sales Call test fixture. Emails go only to Michael; no actual payment or meeting is recorded.',start,store.now(),store.now())).lastrowid
    return read(lid)

def ryan_test_prospect():
    """Fictional buyer matching the concrete practice scenario; no real prospect or revenue."""
    from datetime import datetime,timezone
    with store.connect() as con:
        schema(con);con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT id FROM crm_leads WHERE company=? AND is_test=1',(RYAN_TEST_NAME,)).fetchone()
        if row:lid=row['id']
        else:
            stamp=store.now()
            lid=con.execute("INSERT INTO crm_leads(company,contact,email,location,need,status,stage,is_test,call_zone,lead_timezone,call_start_utc,created_at,updated_at) VALUES(?,?,?,?,?,'New','Test',1,'Pacific (US)','America/Los_Angeles',?,?,?)",(RYAN_TEST_NAME,'Ryan',TEST_EMAIL,'Sacramento, California','Fictional AI practice buyer. Cedar Ridge Concrete serves Sacramento and nearby suburbs. 20+ completed-project photos on Facebook, 4.8 stars from 47 Google reviews, and currently running Meta ads. These are scenario facts, not real-world research. Ask Ryan the discovery questions and save his answers. Test emails go only to Michael. No actual payment or booking is recorded.',datetime.now(timezone.utc).isoformat(timespec='seconds'),stamp,stamp)).lastrowid
            facts=dict(services='Driveways, stamped patios, concrete slabs',service_areas='Sacramento and nearby suburbs',google_reviews='4.8 stars from 47 Google reviews',project_photos='Completed-project photos verified',sources='Fictional Ryan AI concrete practice scenario. 20+ completed-project photos on Facebook. Currently running Meta ads.')
            con.execute('INSERT INTO crm_sales_call_facts(lead_id,data,revision,updated_at,answers) VALUES(?,?,?,?,?)',(lid,json.dumps(facts),1,stamp,json.dumps({'trade':'Concrete'})))
    return read(lid)

def schema(con):
    con.execute('''CREATE TABLE IF NOT EXISTS crm_sales_call_facts (
        lead_id INTEGER PRIMARY KEY REFERENCES crm_leads(id),
        data TEXT NOT NULL, revision INTEGER NOT NULL, updated_at TEXT NOT NULL)''')
    columns={r[1] for r in con.execute('PRAGMA table_info(crm_sales_call_facts)')}
    for field in ('answers','coaching'):
        if field not in columns:
            try:
                con.execute(f"ALTER TABLE crm_sales_call_facts ADD COLUMN {field} TEXT NOT NULL DEFAULT '{{}}'")
            except sqlite3.OperationalError:
                if field not in {r[1] for r in con.execute('PRAGMA table_info(crm_sales_call_facts)')}:
                    raise
    con.execute('''CREATE TABLE IF NOT EXISTS crm_sales_call_meetings (
        id TEXT PRIMARY KEY, lead_id INTEGER NOT NULL REFERENCES crm_leads(id) ON DELETE CASCADE,
        number INTEGER NOT NULL, snapshot TEXT NOT NULL, revision INTEGER NOT NULL,
        created_at TEXT NOT NULL, saved_at TEXT NOT NULL, UNIQUE(lead_id,number))''')
    con.execute('''CREATE TABLE IF NOT EXISTS crm_sales_call_meeting_trash (
        id TEXT PRIMARY KEY, lead_id INTEGER NOT NULL REFERENCES crm_leads(id) ON DELETE CASCADE,
        meeting_json TEXT NOT NULL, facts_json TEXT NOT NULL, cleared_revision INTEGER,
        discarded_at TEXT NOT NULL, reason TEXT NOT NULL, restored_at TEXT)''')

def _meeting_summary(row):
    return dict(id=row['id'],number=row['number'],saved_at=row['saved_at'])

def read(lead_id):
    from crm_booked_research import status
    try:briefing=status(lead_id)
    except ValueError:briefing={'report':None,'checked_at':None}
    with store.connect() as con:
        schema(con)
        lead=con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone()
        if not lead:raise LookupError('Prospect not found.')
        lead=dict(lead)
        if lead['status']=='Won' and not lead['call_start_utc']:
            lead['call_start_utc']=store.appointment_start(lead)
        row=con.execute('SELECT * FROM crm_sales_call_facts WHERE lead_id=?',(lead_id,)).fetchone()
        call_notes=con.execute('SELECT text FROM crm_call_notes WHERE lead_id=?',(lead_id,)).fetchone() if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='crm_call_notes'").fetchone() else None
        return dict(practice_scenario='concrete' if lead['company']==RYAN_TEST_NAME and lead['is_test'] else None,practice_company='Cedar Ridge Concrete' if lead['company']==RYAN_TEST_NAME and lead['is_test'] else None,company_research=briefing['report'],research_checked_at=briefing['checked_at'],call_notes=call_notes['text'] if call_notes else '',lead=dict(lead),history=[dict(n) for n in con.execute('SELECT text,created_at FROM crm_notes WHERE lead_id=? ORDER BY id',(lead_id,))],lead_id=lead_id,company=lead['company'],location=lead['location'],contact=lead['contact'],
            phone=lead['phone'],email=lead['email'],website=lead['website'],research=lead['need'],call_start_utc=lead['call_start_utc'],
            lead_timezone=lead['lead_timezone'],call_zone=lead['call_zone'],status=lead['status'],
            answers=json.loads(row['answers']) if row else {},
            coaching=json.loads(row['coaching']) if row else {},
            data=json.loads(row['data']) if row else {key:'' for key in FIELDS},
            meetings=[_meeting_summary(m) for m in con.execute('SELECT id,number,saved_at FROM crm_sales_call_meetings WHERE lead_id=? ORDER BY number DESC',(lead_id,))],
            revision=row['revision'] if row else 0,updated_at=row['updated_at'] if row else None)

def _validated_payload(payload):
    if not isinstance(payload,dict) or type(payload.get('revision')) is not int:raise ValueError('Refresh the company facts before saving.')
    from crm_sales_questions import validate
    answers=validate(payload['answers']) if 'answers' in payload else None
    coaching=validate_coaching(payload['coaching']) if 'coaching' in payload else None
    data=payload.get('data')
    if not isinstance(data,dict) or set(data)-set(FIELDS):raise ValueError('Check the company facts.')
    if any(not isinstance(v,str) or len(v)>2000 for v in data.values()):raise ValueError('Keep each company fact under 2,000 characters.')
    clean={key:data.get(key,'').strip() for key in FIELDS}
    if clean['project_photos'] not in ('','Before-and-after photos verified','Completed-project photos verified','No project photos found'):raise ValueError('Choose the project-photo status.')
    return clean,answers,coaching

def _eligible_row(con,lead_id):
    lead=con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone()
    if not lead:raise LookupError('Prospect not found.')
    if not is_sales_test(dict(lead)) and (lead['is_test'] or lead['status'] not in ('Call booked','Won') or not store.appointment_start(dict(lead))):raise ValueError('Choose a prospect from Booked.')
    return con.execute('SELECT revision,answers,coaching FROM crm_sales_call_facts WHERE lead_id=?',(lead_id,)).fetchone()

def _write_facts(con,lead_id,revision,clean,answers,coaching,row,stamp):
    con.execute('INSERT OR REPLACE INTO crm_sales_call_facts(lead_id,data,revision,updated_at,answers,coaching) VALUES(?,?,?,?,?,?)',
        (lead_id,json.dumps(clean),revision,stamp,json.dumps(answers) if answers is not None else row['answers'] if row else '{}',
         json.dumps(coaching) if coaching is not None else row['coaching'] if row else '{}'))

def save(lead_id,payload):
    clean,answers,coaching=_validated_payload(payload)
    with store.connect() as con:
        schema(con);con.execute('BEGIN IMMEDIATE')
        row=_eligible_row(con,lead_id)
        rev=row['revision'] if row else 0
        if rev!=payload['revision']:raise store.Conflict('These company facts changed elsewhere. Reload before saving.')
        _write_facts(con,lead_id,rev+1,clean,answers,coaching,row,store.now())
    return read(lead_id)

def save_meeting(lead_id,payload):
    clean,answers,coaching=_validated_payload(payload)
    meeting_id=payload.get('meeting_id')
    if not isinstance(meeting_id,str) or not re.fullmatch(r'[a-zA-Z0-9-]{1,80}',meeting_id):raise ValueError('Start a new meeting before saving.')
    if answers is None or coaching is None:raise ValueError('Include the meeting answers and section check-ins.')
    worksheet=dict(data=clean,answers=answers,coaching=coaching)
    with store.connect() as con:
        schema(con);con.execute('BEGIN IMMEDIATE')
        row=_eligible_row(con,lead_id)
        if con.execute('SELECT 1 FROM crm_sales_call_meeting_trash WHERE id=? AND restored_at IS NULL',(meeting_id,)).fetchone():
            raise store.Conflict('This test save was undone. Start a new meeting before saving.')
        existing=con.execute('SELECT * FROM crm_sales_call_meetings WHERE id=?',(meeting_id,)).fetchone()
        if existing and existing['lead_id']!=lead_id:raise ValueError('This meeting belongs to another prospect. Start a new meeting.')
        # A retried request after a lost HTTP reply must not create another
        # meeting, increment revisions, or restore an older snapshot.
        previous=json.loads(existing['snapshot']) if existing else {}
        if existing and all(previous.get(key)==value for key,value in worksheet.items()):
            summary=_meeting_summary(existing)
        else:
            rev=row['revision'] if row else 0
            if rev!=payload['revision']:raise store.Conflict('This meeting changed elsewhere. Reload the saved meeting before saving.')
            from crm_sales_questions import COMMON
            prompts=previous.get('question_prompts') or [[key,prompt.splitlines()[0]] for key,prompt in COMMON]
            snapshot=json.dumps({**worksheet,'question_prompts':prompts},sort_keys=True,separators=(',',':'))
            stamp=store.now()
            _write_facts(con,lead_id,rev+1,clean,answers,coaching,row,stamp)
            if existing:
                number=existing['number']
                con.execute('UPDATE crm_sales_call_meetings SET snapshot=?,revision=?,saved_at=? WHERE id=?',(snapshot,rev+1,stamp,meeting_id))
            else:
                number=con.execute('SELECT COALESCE(MAX(number),0)+1 FROM crm_sales_call_meetings WHERE lead_id=?',(lead_id,)).fetchone()[0]
                con.execute('INSERT INTO crm_sales_call_meetings(id,lead_id,number,snapshot,revision,created_at,saved_at) VALUES(?,?,?,?,?,?,?)',
                    (meeting_id,lead_id,number,snapshot,rev+1,stamp,stamp))
            summary=dict(id=meeting_id,number=number,saved_at=stamp)
    result=read(lead_id);result['meeting']=summary
    return result

def read_meeting(lead_id,meeting_id):
    if not isinstance(meeting_id,str) or not re.fullmatch(r'[a-zA-Z0-9-]{1,80}',meeting_id):raise LookupError('Saved meeting not found.')
    with store.connect() as con:
        schema(con)
        if not con.execute('SELECT 1 FROM crm_leads WHERE id=?',(lead_id,)).fetchone():raise LookupError('Prospect not found.')
        row=con.execute('SELECT * FROM crm_sales_call_meetings WHERE lead_id=? AND id=?',(lead_id,meeting_id)).fetchone()
        if not row:raise LookupError('Saved meeting not found.')
        return dict(meeting=_meeting_summary(row),**json.loads(row['snapshot']))

def _discard_summary(row):
    meeting=json.loads(row['meeting_json'])
    return dict(id=row['id'],number=meeting['number'],saved_at=meeting['saved_at'],
        discarded_at=row['discarded_at'],reason=row['reason'],answers_cleared=row['cleared_revision'] is not None,
        restored_at=row['restored_at'])

def _current_facts(con,lead_id):
    if not con.execute('SELECT 1 FROM crm_leads WHERE id=?',(lead_id,)).fetchone():raise LookupError('Prospect not found.')
    return con.execute('SELECT * FROM crm_sales_call_facts WHERE lead_id=?',(lead_id,)).fetchone()

def _revision(payload):
    if not isinstance(payload,dict) or type(payload.get('revision')) is not int:
        raise ValueError('Reload the saved meeting details before continuing.')
    return payload['revision']

def discarded_meetings(lead_id):
    with store.connect() as con:
        schema(con);_current_facts(con,lead_id)
        return [_discard_summary(row) for row in con.execute('SELECT * FROM crm_sales_call_meeting_trash WHERE lead_id=? AND restored_at IS NULL ORDER BY discarded_at DESC',(lead_id,))]

def read_discarded_meeting(lead_id,meeting_id):
    with store.connect() as con:
        schema(con);_current_facts(con,lead_id)
        row=con.execute('SELECT * FROM crm_sales_call_meeting_trash WHERE lead_id=? AND id=?',(lead_id,meeting_id)).fetchone()
        if not row:raise LookupError('Discarded meeting not found.')
        meeting=json.loads(row['meeting_json'])
        return dict(discarded_meeting=_discard_summary(row),**json.loads(meeting['snapshot']))

def discard_meeting(lead_id,meeting_id,payload):
    revision=_revision(payload)
    if payload.get('reason','test_run')!='test_run':raise ValueError('Choose the test-run undo action.')
    with store.connect() as con:
        schema(con);con.execute('BEGIN IMMEDIATE')
        facts=_current_facts(con,lead_id)
        meeting=con.execute('SELECT * FROM crm_sales_call_meetings WHERE lead_id=? AND id=?',(lead_id,meeting_id)).fetchone()
        archived=con.execute('SELECT * FROM crm_sales_call_meeting_trash WHERE lead_id=? AND id=? AND restored_at IS NULL',(lead_id,meeting_id)).fetchone()
        if not meeting:
            if not archived:raise LookupError('Saved meeting not found.')
            summary=_discard_summary(archived)
        else:
            current_revision=facts['revision'] if facts else 0
            if revision!=current_revision:raise store.Conflict('This worksheet changed elsewhere. Reload its saved details before undoing the test save.')
            snapshot=json.loads(meeting['snapshot'])
            current={key:json.loads(facts[key]) for key in ('data','answers','coaching')} if facts else None
            clear_answers=bool(current and all(snapshot.get(key)==value for key,value in current.items()))
            cleared_revision=current_revision+1 if clear_answers else None
            stamp=store.now()
            # Archive the complete row and current worksheet before removing the
            # active record. A later restore never overwrites newer work.
            con.execute('INSERT OR REPLACE INTO crm_sales_call_meeting_trash(id,lead_id,meeting_json,facts_json,cleared_revision,discarded_at,reason,restored_at) VALUES(?,?,?,?,?,?,?,NULL)',
                (meeting_id,lead_id,json.dumps(dict(meeting)),json.dumps(dict(facts)) if facts else 'null',cleared_revision,stamp,'test_run'))
            if clear_answers:
                con.execute("UPDATE crm_sales_call_facts SET answers='{}',coaching='{}',revision=?,updated_at=? WHERE lead_id=?",(cleared_revision,stamp,lead_id))
            con.execute('DELETE FROM crm_sales_call_meetings WHERE lead_id=? AND id=?',(lead_id,meeting_id))
            summary=_discard_summary(con.execute('SELECT * FROM crm_sales_call_meeting_trash WHERE id=?',(meeting_id,)).fetchone())
    result=read(lead_id);result['discarded_meeting']=summary
    return result

def restore_meeting(lead_id,meeting_id,payload):
    revision=_revision(payload)
    with store.connect() as con:
        schema(con);con.execute('BEGIN IMMEDIATE')
        facts=_current_facts(con,lead_id)
        archived=con.execute('SELECT * FROM crm_sales_call_meeting_trash WHERE lead_id=? AND id=?',(lead_id,meeting_id)).fetchone()
        active=con.execute('SELECT * FROM crm_sales_call_meetings WHERE lead_id=? AND id=?',(lead_id,meeting_id)).fetchone()
        if not archived:raise LookupError('Discarded meeting not found.')
        if archived['restored_at']:
            if not active:raise LookupError('Restored meeting not found.')
            summary=_meeting_summary(active);answers_restored=False
        else:
            current_revision=facts['revision'] if facts else 0
            if revision!=current_revision:raise store.Conflict('This worksheet changed elsewhere. Reload its saved details before restoring.')
            if active:raise store.Conflict('This meeting already exists. Reload its saved details.')
            original=json.loads(archived['meeting_json']);number=original['number']
            if con.execute('SELECT 1 FROM crm_sales_call_meetings WHERE lead_id=? AND number=?',(lead_id,number)).fetchone():
                number=con.execute('SELECT COALESCE(MAX(number),0)+1 FROM crm_sales_call_meetings WHERE lead_id=?',(lead_id,)).fetchone()[0]
            con.execute('INSERT INTO crm_sales_call_meetings(id,lead_id,number,snapshot,revision,created_at,saved_at) VALUES(?,?,?,?,?,?,?)',
                (meeting_id,lead_id,number,original['snapshot'],original['revision'],original['created_at'],original['saved_at']))
            backup=json.loads(archived['facts_json'])
            answers_restored=bool(facts and backup and archived['cleared_revision']==current_revision and facts['data']==backup['data'] and json.loads(facts['answers'])=={} and json.loads(facts['coaching'])=={})
            stamp=store.now()
            if answers_restored:
                con.execute('UPDATE crm_sales_call_facts SET answers=?,coaching=?,revision=?,updated_at=? WHERE lead_id=?',
                    (backup['answers'],backup['coaching'],current_revision+1,stamp,lead_id))
            con.execute('UPDATE crm_sales_call_meeting_trash SET restored_at=? WHERE id=?',(stamp,meeting_id))
            summary=dict(id=meeting_id,number=number,saved_at=original['saved_at'])
    result=read(lead_id);result.update(meeting=summary,answers_restored=answers_restored)
    return result
