"""Paused-by-default, evidence-backed Instagram/Skool setter recruiting queue.

This module records work; it never drives a browser or sends a message itself.
Twenty initial DMs are a campaign total, including unresolved delivery reservations.
"""
import hashlib
import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, unquote

import crm_employees as employees
import crm_store as store

CHANNELS=('Instagram','Skool')
BATCH_LIMIT=20
LEASE_SECONDS=720


def _schema(con):
    con.executescript('''
      CREATE TABLE IF NOT EXISTS crm_setter_auto_config (
        id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL DEFAULT 0,
        heartbeat_at TEXT, last_check_at TEXT, attention TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS crm_setter_auto_channels (
        channel TEXT PRIMARY KEY,state TEXT NOT NULL DEFAULT 'unknown',proof TEXT NOT NULL DEFAULT '',
        reason TEXT NOT NULL DEFAULT '',checked_at TEXT,run_id TEXT);
      CREATE TABLE IF NOT EXISTS crm_setter_auto_enrollments (
        candidate_id INTEGER PRIMARY KEY REFERENCES crm_employee_candidates(id),channel TEXT NOT NULL,
        canada_evidence TEXT NOT NULL,experience_evidence TEXT NOT NULL,source_url TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT 'ready',created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS crm_setter_auto_identities (
        identity TEXT PRIMARY KEY,candidate_id INTEGER NOT NULL REFERENCES crm_employee_candidates(id));
      CREATE TABLE IF NOT EXISTS crm_setter_auto_runs (
        id TEXT PRIMARY KEY,state TEXT NOT NULL,started_at TEXT NOT NULL,expires_at TEXT NOT NULL,
        heartbeat_at TEXT NOT NULL,finished_at TEXT,summary TEXT NOT NULL DEFAULT '',intro_limit INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS crm_setter_auto_inbound (
        id TEXT PRIMARY KEY,candidate_id INTEGER NOT NULL REFERENCES crm_employee_candidates(id),
        external_key TEXT NOT NULL,text TEXT NOT NULL,classification TEXT NOT NULL,source_url TEXT NOT NULL,
        proof TEXT NOT NULL,observed_at TEXT NOT NULL,replied_at TEXT,UNIQUE(candidate_id,external_key));
      CREATE TABLE IF NOT EXISTS crm_setter_auto_outbound (
        id TEXT PRIMARY KEY,candidate_id INTEGER NOT NULL REFERENCES crm_employee_candidates(id),
        run_id TEXT,kind TEXT NOT NULL,text TEXT NOT NULL,channel TEXT NOT NULL,source_url TEXT NOT NULL,
        state TEXT NOT NULL,proof TEXT NOT NULL DEFAULT '',reply_to TEXT,idempotency_key TEXT,
        created_at TEXT NOT NULL,confirmed_at TEXT,UNIQUE(candidate_id,idempotency_key));
    ''')
    con.execute('INSERT OR IGNORE INTO crm_setter_auto_config(id,updated_at) VALUES(1,?)',(store.now(),))
    for channel in CHANNELS:con.execute('INSERT OR IGNORE INTO crm_setter_auto_channels(channel) VALUES(?)',(channel,))
    con.commit()


def _time(value):return datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(timezone.utc)
def _now():return _time(store.now())
def _text(value,label,limit=4000,required=True):
    if not isinstance(value,str) or '\x00' in value or len(value)>limit or (required and not value.strip()):raise ValueError('Add valid '+label+'.')
    return value.strip()
def _channel(value):
    if value not in CHANNELS:raise ValueError('Use Instagram or Skool for this recruiting campaign.')
    return value

def _url(channel,value):
    value=_text(value,'platform source URL',2000)
    try:
        parsed=urlsplit(value);host=(parsed.hostname or '').lower();domain='instagram.com' if channel=='Instagram' else 'skool.com'
        if parsed.scheme not in ('http','https') or not (host==domain or host.endswith('.'+domain)) or parsed.username or parsed.password or re.search(r'\s',value):raise ValueError()
        parsed.port
    except ValueError:raise ValueError('Use the verified '+channel+' profile or conversation URL.') from None
    return value


def _identity(channel,value):
    parsed=urlsplit(_url(channel,value))
    host='instagram.com' if channel=='Instagram' else 'skool.com'
    path=unquote(parsed.path).rstrip('/').casefold()
    return channel.lower()+':'+host+path


def _expire(con):
    expired=con.execute("SELECT id FROM crm_setter_auto_runs WHERE state='running' AND expires_at<=?",(store.now(),)).fetchall()
    for row in expired:
        con.execute("UPDATE crm_setter_auto_runs SET state='attention',finished_at=?,summary='Worker lease expired; review any unresolved delivery.' WHERE id=?",(store.now(),row['id']))
        _uncertain(con,row['id'])
        con.execute("UPDATE crm_setter_auto_config SET enabled=0,attention='Worker lease expired. Review delivery before resuming.',updated_at=? WHERE id=1",(store.now(),))


def _uncertain(con,run_id):
    ids=[r['candidate_id'] for r in con.execute("SELECT candidate_id FROM crm_setter_auto_outbound WHERE run_id=? AND state='sending'",(run_id,))]
    con.execute("UPDATE crm_setter_auto_outbound SET state='unconfirmed',proof='Worker ended without confirmed delivery.' WHERE run_id=? AND state='sending'",(run_id,))
    for candidate_id in ids:con.execute("UPDATE crm_setter_auto_enrollments SET state='needs_review',updated_at=? WHERE candidate_id=? AND state!='stopped'",(store.now(),candidate_id))


def _run(con,payload):
    run_id=_text(payload.get('run_id'),'active run ID',100)
    row=con.execute("SELECT * FROM crm_setter_auto_runs WHERE id=? AND state='running'",(run_id,)).fetchone()
    if not row or _time(row['expires_at'])<=_now():raise store.Conflict('This worker lease is no longer active. Do not send; claim a new run after review.')
    return dict(row)


def _enrolled(con,candidate_id):
    if type(candidate_id) is not int:raise ValueError('Choose an enrolled setter candidate.')
    row=con.execute('''SELECT e.*,c.name,c.role,c.stage,c.profile_url,c.email,c.next_step
        FROM crm_setter_auto_enrollments e JOIN crm_employee_candidates c ON c.id=e.candidate_id WHERE e.candidate_id=?''',(candidate_id,)).fetchone()
    if not row:raise ValueError('Enroll a source-verified Canada-based setter first.')
    row=dict(row)
    if row['role']!='setter' or row['stage'] in ('Not proceeding','Hired') or row['state']=='stopped':raise ValueError('This candidate is stopped or no longer eligible for recruiting outreach.')
    return row


def _counts(con):
    confirmed=con.execute("SELECT COUNT(*) FROM crm_setter_auto_outbound WHERE kind='intro' AND state='sent'").fetchone()[0]
    held=con.execute("SELECT COUNT(*) FROM crm_setter_auto_outbound WHERE kind='intro' AND state IN ('sending','sent','unconfirmed','retired')").fetchone()[0]
    uncertain=con.execute("SELECT COUNT(*) FROM crm_setter_auto_outbound WHERE state='unconfirmed'").fetchone()[0]
    return confirmed,held,uncertain


def _activity(con,candidate_id,kind,text,channel,occurred_at,key):
    fingerprint=hashlib.sha256(json.dumps(dict(kind=kind,text=text,channel=channel,occurred_at=occurred_at),sort_keys=True).encode()).hexdigest()
    result=con.execute('''INSERT OR IGNORE INTO crm_employee_activities(candidate_id,kind,text,channel,occurred_at,created_at,idempotency_key,request_fingerprint)
        VALUES(?,?,?,?,?,?,?,?)''',(candidate_id,kind,text,channel,occurred_at,store.now(),key,fingerprint))
    if not result.rowcount:return
    candidate=con.execute('SELECT stage,next_step FROM crm_employee_candidates WHERE id=?',(candidate_id,)).fetchone()
    stage=candidate['stage'];step=candidate['next_step']
    early=stage in ('Sourced','Contacted','Replied','Screening')
    if kind=='outreach' and stage=='Sourced':stage='Contacted'
    if kind=='reply' and stage in ('Sourced','Contacted'):stage='Replied'
    if early:
        generic=not step or any(word in step.lower() for word in ('introduce','message history','chrome free','awaiting reply','screening','respond to','screen canada'))
        if generic:step='Respond to the candidate and complete Canada-based setter screening.' if kind=='reply' else 'Awaiting reply; screen location, setter experience, availability and paid trial fit.'
    con.execute('UPDATE crm_employee_candidates SET stage=?,next_step=?,revision=revision+1,updated_at=? WHERE id=?',(stage,step,store.now(),candidate_id))


def _views(con):
    rows=[]
    for raw in con.execute('''SELECT e.*,c.name,c.role,c.stage,c.profile_url,c.email,c.location,c.next_step
        FROM crm_setter_auto_enrollments e JOIN crm_employee_candidates c ON c.id=e.candidate_id ORDER BY e.created_at,e.candidate_id'''):
        item=dict(raw);cid=item['candidate_id']
        item['messages']=[dict(r) for r in con.execute('SELECT * FROM crm_setter_auto_inbound WHERE candidate_id=? ORDER BY observed_at,rowid',(cid,))]
        item['attempts']=[dict(r) for r in con.execute('SELECT * FROM crm_setter_auto_outbound WHERE candidate_id=? ORDER BY created_at,rowid',(cid,))]
        rows.append(item)
    return rows


def _next_due(con):
    last=con.execute('SELECT started_at FROM crm_setter_auto_runs ORDER BY started_at DESC LIMIT 1').fetchone()
    if not last:return None
    return (_time(last['started_at'])+timedelta(minutes=15)).isoformat(timespec='seconds')


def _snapshot(con,operator=False):
    config=dict(con.execute('SELECT * FROM crm_setter_auto_config WHERE id=1').fetchone())
    running=con.execute("SELECT * FROM crm_setter_auto_runs WHERE state='running' ORDER BY started_at DESC LIMIT 1").fetchone()
    confirmed,held,uncertain=_counts(con)
    connected=bool(config['heartbeat_at'] and _time(config['heartbeat_at'])>_now()-timedelta(minutes=25))
    state='running' if running else 'needs_attention' if config['attention'] else 'paused' if not config['enabled'] else 'idle' if connected else 'worker_not_connected'
    channels={r['channel']:{key:r[key] for key in ('state','reason','checked_at')} for r in con.execute('SELECT * FROM crm_setter_auto_channels')}
    result=dict(running=bool(running),enabled=bool(config['enabled']),worker_state=state,channels=channels,
        last_check_at=config['last_check_at'],heartbeat_at=config['heartbeat_at'],worker_connected=connected,
        confirmed_outreach_count=confirmed,reserved_count=held,uncertain_count=uncertain,
        reply_count=con.execute("SELECT COUNT(*) FROM crm_setter_auto_inbound WHERE classification!='auto_reply'").fetchone()[0],
        sent_reply_count=con.execute("SELECT COUNT(*) FROM crm_setter_auto_outbound WHERE kind='reply' AND state='sent'").fetchone()[0],
        batch_limit=BATCH_LIMIT,remaining=max(0,BATCH_LIMIT-held),mode='reply_only' if held>=BATCH_LIMIT else 'initial_and_replies',
        attention=config['attention'],next_check_at=_next_due(con),enrolled_count=con.execute('SELECT COUNT(*) FROM crm_setter_auto_enrollments').fetchone()[0],check_interval_minutes=15)
    if operator:
        result['candidates']=_views(con);result['active_run']=dict(running) if running else None
    return result


def snapshot(operator=False):
    employees.snapshot()
    with store.connect() as con:
        _schema(con);con.execute('BEGIN IMMEDIATE');_expire(con)
        return _snapshot(con,operator)


def act(payload,owner=False):
    if not isinstance(payload,dict):raise ValueError('Provide a recruiting action.')
    op=payload.get('op')
    employees.snapshot()
    with store.connect() as con:
        _schema(con);con.execute('BEGIN IMMEDIATE');_expire(con);con.commit()
        con.execute('BEGIN IMMEDIATE');stamp=store.now()
        if op=='toggle':
            if not owner:raise ValueError('Only the owner can enable or pause recruiting automation.')
            if type(payload.get('enabled')) is not bool:raise ValueError('Choose enabled or paused.')
            if payload['enabled'] and con.execute("SELECT 1 FROM crm_setter_auto_outbound WHERE state IN ('sending','unconfirmed')").fetchone():raise store.Conflict('Review unresolved delivery before enabling recruiting. Resuming does not authorize a resend.')
            con.execute("UPDATE crm_setter_auto_config SET enabled=?,attention='',updated_at=? WHERE id=1",(int(payload['enabled']),stamp))
            return _snapshot(con,True)
        if op=='heartbeat':
            if payload.get('run_id'):_run(con,payload);con.execute('UPDATE crm_setter_auto_runs SET heartbeat_at=? WHERE id=?',(stamp,payload['run_id']))
            con.execute('UPDATE crm_setter_auto_config SET heartbeat_at=?,updated_at=? WHERE id=1',(stamp,stamp))
            return dict(ok=True,enabled=bool(con.execute('SELECT enabled FROM crm_setter_auto_config WHERE id=1').fetchone()[0]))
        if op=='enroll':
            cid=payload.get('candidate_id')
            if type(cid) is not int:raise ValueError('Choose a setter candidate.')
            candidate=con.execute('SELECT * FROM crm_employee_candidates WHERE id=?',(cid,)).fetchone()
            if not candidate or candidate['role']!='setter':raise ValueError('Choose an existing setter candidate.')
            channel=_channel(candidate['channel'])
            if payload.get('based_in_canada') is not True or payload.get('setter_experience_confirmed') is not True:raise ValueError('Confirm public evidence of Canada-based residency and setter experience.')
            canada=_text(payload.get('canada_evidence'),'Canada-based public evidence')
            experience=_text(payload.get('experience_evidence'),'setter experience evidence')
            source=_url(channel,payload.get('source_url',candidate['profile_url']))
            identity=_identity(channel,candidate['profile_url'])
            duplicate_identity=con.execute('SELECT candidate_id FROM crm_setter_auto_identities WHERE identity=?',(identity,)).fetchone()
            if duplicate_identity and duplicate_identity['candidate_id']!=cid:raise ValueError('This platform profile is already enrolled under another candidate. Do not contact the same person twice.')
            con.execute('INSERT OR IGNORE INTO crm_setter_auto_identities(identity,candidate_id) VALUES(?,?)',(identity,cid))
            existing=con.execute('SELECT * FROM crm_setter_auto_enrollments WHERE candidate_id=?',(cid,)).fetchone()
            state=existing['state'] if existing else 'existing_conversation' if con.execute("SELECT 1 FROM crm_employee_activities WHERE candidate_id=? AND kind='outreach'",(cid,)).fetchone() else 'ready'
            con.execute('''INSERT INTO crm_setter_auto_enrollments(candidate_id,channel,canada_evidence,experience_evidence,source_url,state,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(candidate_id) DO UPDATE SET canada_evidence=excluded.canada_evidence,
                experience_evidence=excluded.experience_evidence,source_url=excluded.source_url,updated_at=excluded.updated_at''',
                (cid,channel,canada,experience,source,state,stamp,stamp))
            return dict(ok=True,candidate_id=cid,state=state)
        if op=='claim':
            config=con.execute('SELECT * FROM crm_setter_auto_config WHERE id=1').fetchone()
            if not config['enabled'] or config['attention']:raise ValueError('Recruiting is paused. No browser work or sending is authorized.')
            if con.execute("SELECT 1 FROM crm_setter_auto_outbound WHERE state='unconfirmed'").fetchone():raise store.Conflict('Owner delivery review is required before claiming another run.')
            if con.execute("SELECT 1 FROM crm_setter_auto_runs WHERE state='running'").fetchone():raise store.Conflict('Another recruiting run already holds the worker lease.')
            due=_next_due(con)
            if due and _time(due)>_now():return dict(run_id=None,next_check_at=due,intro_limit=0,work_minutes=10,timeout_seconds=LEASE_SECONDS)
            _,held,_=_counts(con);limit=min(2,max(0,BATCH_LIMIT-held));run_id=uuid.uuid4().hex
            expires=(_now()+timedelta(seconds=LEASE_SECONDS)).isoformat(timespec='seconds')
            con.execute("INSERT INTO crm_setter_auto_runs(id,state,started_at,expires_at,heartbeat_at,intro_limit) VALUES(?,'running',?,?,?,?)",(run_id,stamp,expires,stamp,limit))
            con.execute('UPDATE crm_setter_auto_config SET heartbeat_at=?,updated_at=? WHERE id=1',(stamp,stamp))
            return dict(run_id=run_id,intro_limit=limit,work_minutes=10,timeout_seconds=LEASE_SECONDS,
                        mode='reply_only' if held>=BATCH_LIMIT else 'initial_and_replies',channels=_snapshot(con)['channels'],candidates=_views(con))
        if op in ('channel-ready','channel-block'):
            run=_run(con,payload) if payload.get('run_id') else None
            channel=_channel(payload.get('channel'));proof=_text(payload.get('proof'),'live channel verification proof')
            reason=_text(payload.get('reason',''),'channel block reason',required=False)
            if op=='channel-block' and not reason:raise ValueError('Record why the channel is blocked.')
            con.execute('UPDATE crm_setter_auto_channels SET state=?,proof=?,reason=?,checked_at=?,run_id=? WHERE channel=?',
                        ('ready' if op=='channel-ready' else 'blocked',proof,reason,stamp,run['id'] if run else None,channel))
            return dict(ok=True,channel=channel,state='ready' if op=='channel-ready' else 'blocked')
        if op=='attention':
            reason=_text(payload.get('reason'),'attention reason')
            run_id=payload.get('run_id')
            if run_id:
                row=con.execute('SELECT id FROM crm_setter_auto_runs WHERE id=?',(run_id,)).fetchone()
                if not row:raise ValueError('Choose an existing worker run.')
                _uncertain(con,run_id)
                con.execute("UPDATE crm_setter_auto_runs SET state='attention',finished_at=?,summary=? WHERE id=?",(stamp,reason,run_id))
            con.execute('UPDATE crm_setter_auto_config SET enabled=0,attention=?,updated_at=? WHERE id=1',(reason,stamp))
            return _snapshot(con,True)
        if op=='finish':
            run=_run(con,payload);_uncertain(con,run['id'])
            if con.execute("SELECT 1 FROM crm_setter_auto_outbound WHERE state='unconfirmed'").fetchone():con.execute("UPDATE crm_setter_auto_config SET enabled=0,attention='Unconfirmed delivery requires owner review. Do not send or resend.',updated_at=? WHERE id=1",(stamp,))
            summary=_text(payload.get('summary','Run checked without a supplied summary.'),'run summary')
            con.execute("UPDATE crm_setter_auto_runs SET state='complete',finished_at=?,summary=? WHERE id=?",(stamp,summary,run['id']))
            con.execute('UPDATE crm_setter_auto_config SET last_check_at=?,heartbeat_at=?,updated_at=? WHERE id=1',(stamp,stamp,stamp))
            return _snapshot(con,True)
        if op=='inbound':
            _run(con,payload);enrollment=_enrolled(con,payload.get('candidate_id'));cid=enrollment['candidate_id']
            text=_text(payload.get('text'),'actual inbound message',10000);source=_url(enrollment['channel'],payload.get('source_url'))
            key=_text(payload.get('external_key'),'inbound message key',200);proof=_text(payload.get('proof'),'live inbound verification proof')
            classification=str(payload.get('classification','other')).lower().replace(' ','_').replace('-','_')
            if classification not in ('interested','booking_requested','question','not_interested','other','auto_reply'):raise ValueError('Classify the verified candidate reply.')
            duplicate=con.execute('SELECT * FROM crm_setter_auto_inbound WHERE candidate_id=? AND external_key=?',(cid,key)).fetchone()
            if duplicate:
                if duplicate['text']!=text:raise store.Conflict('That inbound key already identifies a different message.')
                return dict(ok=True,id=duplicate['id'],duplicate=True)
            if con.execute('SELECT 1 FROM crm_setter_auto_outbound WHERE candidate_id=? AND text=?',(cid,text)).fetchone():raise ValueError('That text matches an outgoing message; verify the inbound speaker.')
            observed=employees._occurred_at(payload.get('observed_at')) or stamp
            stopped=classification=='not_interested' or payload.get('opt_out') is True or bool(re.search(r'\b(stop (?:messaging|contacting)|do not (?:message|contact)|remove me)\b',text,re.I))
            if stopped:classification='not_interested'
            ident=uuid.uuid4().hex
            con.execute('INSERT INTO crm_setter_auto_inbound(id,candidate_id,external_key,text,classification,source_url,proof,observed_at) VALUES(?,?,?,?,?,?,?,?)',(ident,cid,key,text,classification,source,proof,observed))
            con.execute('UPDATE crm_setter_auto_enrollments SET state=?,updated_at=? WHERE candidate_id=?',('stopped' if stopped else 'replied',stamp,cid))
            if classification!='auto_reply':_activity(con,cid,'reply',text,enrollment['channel'],observed,'setter-inbound:'+ident)
            if stopped:
                candidate=con.execute('SELECT stage FROM crm_employee_candidates WHERE id=?',(cid,)).fetchone()
                if candidate['stage'] not in ('Trial','Hired'):con.execute("UPDATE crm_employee_candidates SET next_step='Candidate opted out. Do not contact again.',revision=revision+1,updated_at=? WHERE id=?",(stamp,cid))
            return dict(ok=True,id=ident,stopped=stopped)
        if op in ('begin-send','import-confirmed'):
            importing=op=='import-confirmed'
            if importing and not owner:raise ValueError('Only the owner can import confirmed manual outreach evidence.')
            run=None if importing else _run(con,payload)
            if not importing:
                config=con.execute('SELECT * FROM crm_setter_auto_config WHERE id=1').fetchone()
                if not config['enabled'] or config['attention']:raise ValueError('Recruiting is paused. Do not start any new browser send.')
                if _now()>=_time(run['started_at'])+timedelta(minutes=10):raise ValueError('The ten-minute work budget ended. Record outcomes and finish; do not send again.')
            enrollment=_enrolled(con,payload.get('candidate_id'));cid=enrollment['candidate_id'];channel=enrollment['channel']
            kind=payload.get('kind')
            if kind not in ('intro','reply'):raise ValueError('Choose an initial DM or a reply.')
            text=_text(payload.get('text'),'exact outgoing message',1800);source=_url(channel,payload.get('source_url'))
            key=_text(payload.get('idempotency_key',''),'outbound idempotency key',200,required=False) or None
            if key:
                duplicate=con.execute('SELECT * FROM crm_setter_auto_outbound WHERE candidate_id=? AND idempotency_key=?',(cid,key)).fetchone()
                if duplicate:
                    if duplicate['text']!=text or duplicate['kind']!=kind:raise store.Conflict('This outgoing key belongs to a different message.')
                    return dict(ok=True,attempt_id=duplicate['id'],state=duplicate['state'],duplicate=True,send_authorized=False)
            if con.execute("SELECT 1 FROM crm_setter_auto_outbound WHERE state IN ('sending','unconfirmed')").fetchone():raise store.Conflict('An outgoing delivery is unresolved. Verify it before starting any other send.')
            reply_to=payload.get('reply_to')
            if not importing:
                channel_state=con.execute('SELECT * FROM crm_setter_auto_channels WHERE channel=?',(channel,)).fetchone()
                if channel_state['state']!='ready' or channel_state['run_id']!=run['id']:raise ValueError('Verify this channel in the current worker run before sending.')
                if payload.get('history_checked') is not True:raise ValueError('Check the actual thread history before sending.')
                _text(payload.get('history_evidence'),'thread-history evidence')
            if kind=='intro':
                _,held,_=_counts(con)
                if held>=BATCH_LIMIT:raise ValueError('The twenty initial-DM campaign cap is reached. Reply-only work remains available.')
                if enrollment['state']!='ready' or con.execute("SELECT 1 FROM crm_setter_auto_outbound WHERE candidate_id=? AND kind='intro' AND state!='failed'",(cid,)).fetchone():raise ValueError('This candidate already has a conversation. Do not send another introduction.')
                if run and con.execute("SELECT COUNT(*) FROM crm_setter_auto_outbound WHERE run_id=? AND kind='intro'",(run['id'],)).fetchone()[0]>=run['intro_limit']:raise ValueError('This run has reached its two-introduction limit.')
            elif not importing:
                message=con.execute("SELECT * FROM crm_setter_auto_inbound WHERE candidate_id=? AND replied_at IS NULL AND classification NOT IN ('not_interested','auto_reply') ORDER BY observed_at DESC,rowid DESC LIMIT 1",(cid,)).fetchone()
                if not reply_to or not message or reply_to!=message['id']:raise ValueError('Supply the exact latest unanswered candidate reply ID before responding.')
                reply_to=message['id']
            ident=uuid.uuid4().hex;proof=_text(payload.get('proof'),'actual sent-message evidence') if importing else ''
            sent_at=(employees._occurred_at(payload.get('sent_at')) or stamp) if importing else None
            con.execute('''INSERT INTO crm_setter_auto_outbound(id,candidate_id,run_id,kind,text,channel,source_url,state,proof,reply_to,idempotency_key,created_at,confirmed_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',(ident,cid,run['id'] if run else None,kind,text,channel,source,'sent' if importing else 'sending',proof,reply_to,key,stamp,sent_at))
            if importing:_confirmed(con,ident,sent_at)
            return dict(ok=True,attempt_id=ident,state='sent' if importing else 'sending',send_authorized=not importing)
        if op=='review-delivery':
            if not owner:raise ValueError('Only the owner can resolve delivery review.')
            ident=_text(payload.get('attempt_id'),'outbound attempt ID',100)
            attempt=con.execute('SELECT * FROM crm_setter_auto_outbound WHERE id=?',(ident,)).fetchone()
            if not attempt or attempt['state'] not in ('unconfirmed','sending'):raise ValueError('Choose an unresolved outgoing attempt.')
            state=payload.get('state') or {'sent':'sent','not_sent':'failed','retired':'retired'}.get(payload.get('result'))
            if state not in ('sent','failed','retired'):raise ValueError('Record visibly confirmed sent, definitively not_sent, or retired without resend.')
            proof=_text(payload.get('proof'),'owner delivery review evidence')
            _url(attempt['channel'],payload.get('source_url',attempt['source_url']))
            con.execute('UPDATE crm_setter_auto_outbound SET state=?,proof=?,confirmed_at=? WHERE id=?',(state,proof,stamp if state=='sent' else None,ident))
            if state=='sent':_confirmed(con,ident,stamp)
            else:con.execute("UPDATE crm_setter_auto_enrollments SET state=CASE WHEN state='stopped' THEN 'stopped' ELSE ? END,updated_at=? WHERE candidate_id=?",('stopped' if state=='retired' else 'ready',stamp,attempt['candidate_id']))
            if not con.execute("SELECT 1 FROM crm_setter_auto_outbound WHERE state IN ('unconfirmed','sending')").fetchone():
                con.execute("UPDATE crm_setter_auto_config SET attention='',updated_at=? WHERE id=1",(stamp,))
            return dict(ok=True,attempt_id=ident,state=state,send_authorized=False)
        if op=='send-result':
            run=_run(con,payload);ident=_text(payload.get('attempt_id'),'outbound attempt ID',100)
            attempt=con.execute('SELECT * FROM crm_setter_auto_outbound WHERE id=?',(ident,)).fetchone()
            if not attempt or attempt['run_id']!=run['id']:raise ValueError('Choose an outgoing attempt from this worker run.')
            state=payload.get('state')
            if state not in ('sent','unconfirmed','failed'):raise ValueError('Record sent, unconfirmed or definitely failed delivery.')
            proof=_text(payload.get('proof'),'observed delivery evidence')
            if attempt['state']=='sent':return dict(ok=True,attempt_id=ident,state='sent',duplicate=True)
            if attempt['state']=='unconfirmed' and state!='sent':raise store.Conflict('Uncertain delivery stays blocked until the existing message is visibly confirmed.')
            con.execute('UPDATE crm_setter_auto_outbound SET state=?,proof=?,confirmed_at=? WHERE id=?',(state,proof,stamp if state=='sent' else None,ident))
            if state=='sent':_confirmed(con,ident,stamp)
            elif state=='unconfirmed':
                con.execute("UPDATE crm_setter_auto_enrollments SET state='needs_review',updated_at=? WHERE candidate_id=? AND state!='stopped'",(stamp,attempt['candidate_id']))
                con.execute("UPDATE crm_setter_auto_config SET enabled=0,attention='Unconfirmed delivery requires owner review. Do not send or resend.',updated_at=? WHERE id=1",(stamp,))
            return dict(ok=True,attempt_id=ident,state=state)
        raise ValueError('Choose a supported recruiting automation action.')


def _confirmed(con,attempt_id,stamp):
    attempt=con.execute('SELECT * FROM crm_setter_auto_outbound WHERE id=?',(attempt_id,)).fetchone()
    _activity(con,attempt['candidate_id'],'outreach',attempt['text'],attempt['channel'],stamp,'setter-outbound:'+attempt_id)
    con.execute("UPDATE crm_setter_auto_enrollments SET state='contacted',updated_at=? WHERE candidate_id=? AND state!='stopped'",(store.now(),attempt['candidate_id']))
    if attempt['reply_to']:
        message=con.execute('SELECT observed_at,rowid AS sequence FROM crm_setter_auto_inbound WHERE id=?',(attempt['reply_to'],)).fetchone()
        if message:con.execute('UPDATE crm_setter_auto_inbound SET replied_at=? WHERE candidate_id=? AND replied_at IS NULL AND observed_at<=? AND rowid<=?',(stamp,attempt['candidate_id'],message['observed_at'],message['sequence']))
