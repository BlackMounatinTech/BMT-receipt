"""Durable campaign activity, reply handoff and capacity for the Outreach tab."""
import csv
import io
import json
import os
import re
from collections import Counter
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import crm_store as store
from crm_company_timezone import LEGACY_LABELS

UTC = timezone.utc
# Share the booking clock on hosts still shipping outdated 2026 Vancouver rules.
LOCAL = ZoneInfo(LEGACY_LABELS['Vancouver'])
POLL_MINUTES = 15


def schema(con):
    con.executescript("""
        CREATE TABLE IF NOT EXISTS crm_email_plan (
            id INTEGER PRIMARY KEY CHECK(id=1), daily_limit INTEGER NOT NULL, followup_count INTEGER NOT NULL);
        INSERT OR IGNORE INTO crm_email_plan VALUES(1,225,3);
        CREATE TABLE IF NOT EXISTS crm_email_sync (
            campaign TEXT PRIMARY KEY, last_sync TEXT, next_check TEXT, note TEXT, inventory TEXT);
        CREATE TABLE IF NOT EXISTS crm_email_events (
            id TEXT PRIMARY KEY, campaign TEXT NOT NULL, email TEXT NOT NULL, kind TEXT NOT NULL,
            occurred_at TEXT NOT NULL, step INTEGER, mailbox TEXT);
        CREATE INDEX IF NOT EXISTS crm_email_events_date ON crm_email_events(campaign,occurred_at);
        CREATE INDEX IF NOT EXISTS crm_email_events_recipient ON crm_email_events(email);
        CREATE TABLE IF NOT EXISTS crm_email_replies (
            id TEXT PRIMARY KEY, campaign TEXT NOT NULL, email TEXT NOT NULL, lead_id INTEGER,
            company TEXT, phone TEXT, reply_text TEXT NOT NULL, received_at TEXT NOT NULL, status TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS crm_email_replies_inbox ON crm_email_replies(campaign,email,received_at);
        CREATE TABLE IF NOT EXISTS crm_email_stops (email TEXT PRIMARY KEY, reason TEXT);
        CREATE TABLE IF NOT EXISTS crm_email_drafts (
            lead_id INTEGER PRIMARY KEY REFERENCES crm_leads(id), email TEXT UNIQUE NOT NULL,
            draft TEXT NOT NULL, followup_count INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS crm_email_staging (
            list_id TEXT NOT NULL,email TEXT NOT NULL,state TEXT NOT NULL,updated_at TEXT NOT NULL,payload TEXT NOT NULL,
            PRIMARY KEY(list_id,email));
        CREATE TABLE IF NOT EXISTS crm_email_stage_feedback (
            list_id TEXT NOT NULL, email TEXT NOT NULL, detail TEXT NOT NULL, retry_at TEXT,
            PRIMARY KEY(list_id,email));
        CREATE TABLE IF NOT EXISTS crm_email_intro (
            campaign TEXT NOT NULL,email TEXT NOT NULL,subject TEXT,body TEXT,occurred_at TEXT NOT NULL,
            PRIMARY KEY(campaign,email));
        CREATE TABLE IF NOT EXISTS crm_email_history (
            campaign TEXT PRIMARY KEY, oldest TEXT NOT NULL, target TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS crm_email_catchup (
            campaign TEXT NOT NULL, target TEXT NOT NULL, until_at TEXT NOT NULL,
            PRIMARY KEY(campaign,target));
    """)


def campaign_id():
    return os.environ.get('INSTANTLY_CAMPAIGN_ID', '').strip()


def iso(value):
    return value.astimezone(UTC).isoformat()


def parse(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def set_plan(payload):
    limit, count = payload.get('daily_limit'), payload.get('followup_count')
    if type(limit) is not int or not 1 <= limit <= 10000 or type(count) is not int or not 3 <= count <= 5:
        raise ValueError('Set a daily limit from 1 to 10,000 and choose 3 to 5 follow-ups.')
    with store.connect() as con:
        schema(con)
        con.execute('UPDATE crm_email_plan SET daily_limit=?,followup_count=? WHERE id=1', (limit,count))


def exclusions(con):
    # Keep bounced, contacted, or replied addresses out of any fresh introduction.
    return {r[0] for r in con.execute('SELECT email FROM crm_email_stops UNION SELECT email FROM crm_email_events')}


def staging_id():
    return os.environ.get('INSTANTLY_STAGING_LIST_ID','').strip()


def staging_available():
    import crm_instantly_enrollment as staging
    return bool(staging.configured() and staging.verification_enabled()
                and staging_id() != campaign_id()
                and os.environ.get('BMT_OUTREACH_POSTAL_ADDRESS', '').strip())


def prepare_drafts(maximum=25):
    import crm_email_sequence as seq
    with store.connect() as con:
        schema(con)
        con.execute('BEGIN IMMEDIATE')
        count = con.execute('SELECT followup_count FROM crm_email_plan').fetchone()[0]
        prior = list(con.execute('SELECT lead_id,email FROM crm_email_drafts'))
        candidates = seq.prepare_candidates(con, limit=maximum, followup_count=count,
            excluded_emails=exclusions(con) | {r['email'] for r in prior},
            excluded_lead_ids={r['lead_id'] for r in prior})
        added = 0
        for draft in candidates:
            inserted = con.execute('INSERT OR IGNORE INTO crm_email_drafts VALUES(?,?,?,?)',
                        (draft['lead_id'],draft['email'].casefold(),json.dumps(draft),count))
            added += inserted.rowcount
    return added


def current_drafts(con, count):
    # Recheck live CRM eligibility, suppressions, and evidence immediately before use.
    import crm_email_sequence as seq
    skipped = exclusions(con)
    skipped.update(r[0] for r in con.execute('SELECT email FROM crm_email_staging WHERE list_id=?',(staging_id(),)))
    saved = {r['lead_id']:r['email'] for r in con.execute('SELECT lead_id,email FROM crm_email_drafts')
             if r['email'] not in skipped}
    if not saved:
        return []
    result = seq.prepare_candidates(con,only_ids=saved,limit=len(saved),followup_count=count,excluded_emails=skipped)
    result = [d for d in result if saved.get(d['lead_id'])==d['email'].casefold()]
    for draft in result:
        draft['followups'] = [step['body'] for step in draft['steps'][1:]]
    return result


def stage_drafts(maximum=25, through_date=None):
    if not staging_available():
        raise ValueError('Connect the Instantly list and mailing address and enable credit-based verification first.')
    with store.connect() as con:
        schema(con)
        con.execute('BEGIN IMMEDIATE')
        count = con.execute('SELECT followup_count FROM crm_email_plan').fetchone()[0]
        available = current_drafts(con, count)
        drafts = [draft for draft in available if through_date is None or not draft.get('planned_date')
                  or draft['planned_date'] <= through_date][:maximum]
        for draft in drafts:
            con.execute('INSERT OR IGNORE INTO crm_email_staging VALUES(?,?,?,?,?)',
                (staging_id(),draft['email'].casefold(),'queued',store.now(),json.dumps(draft)))
    return dict(accepted=0, skipped=0, pending=len(drafts))


def process_staged(now=None):
    import crm_instantly_enrollment as enrollment
    import crm_email_sequence as seq
    if not staging_available():
        return
    now = now or datetime.now(UTC)
    list_id = staging_id()
    with store.connect() as con:
        schema(con)
        con.execute('BEGIN IMMEDIATE')
        row = con.execute("""SELECT s.* FROM crm_email_staging s LEFT JOIN crm_email_stage_feedback f
            ON f.email=s.email AND f.list_id=s.list_id WHERE s.list_id=? AND
            (s.state='queued' OR (s.state='retry' AND f.retry_at<=?)
            OR (s.state IN ('in_flight','pending') AND s.updated_at<?))
            ORDER BY s.updated_at,s.rowid LIMIT 1""", (list_id,iso(now),iso(now-timedelta(minutes=30)))).fetchone()
        if not row:
            return False
        draft=json.loads(row['payload'])
        count=con.execute('SELECT followup_count FROM crm_email_plan').fetchone()[0]
        fresh=seq.prepare_candidate(con,draft['lead_id'],followup_count=count,excluded_emails=exclusions(con))
        # Regenerating content after a retry could incur a new import charge.
        if not fresh or fresh['email']!=draft['email'] or fresh['steps']!=draft['steps']:
            con.execute("UPDATE crm_email_staging SET state='skipped',updated_at=? WHERE list_id=? AND email=?",
                        (iso(now),list_id,row['email']))
            return True
        con.execute("UPDATE crm_email_staging SET state='in_flight',updated_at=? WHERE list_id=? AND email=?",
                    (iso(now),list_id,row['email']))
    if row['state'] in ('in_flight', 'pending'):
        result = enrollment.reconcile_draft(draft)
    else:
        result = enrollment.stage_draft(draft)
    state = {'uploaded':'accepted', 'skipped':'skipped', 'uncertain':'pending', 'deferred':'retry'}[result['status']]
    retry_at = iso(now + timedelta(seconds=result['retry_after'])) if result.get('retry_after') else None
    with store.connect() as con:
        updated = con.execute("""UPDATE crm_email_staging SET state=?,updated_at=? WHERE list_id=?
                      AND email=? AND state='in_flight' AND updated_at=?""",
                      (state, iso(now), list_id, row['email'], iso(now)))
        if updated.rowcount:
            con.execute('INSERT OR REPLACE INTO crm_email_stage_feedback VALUES(?,?,?,?)',
                        (list_id, row['email'], result['detail'], retry_at))
    return True


def export_csv():
    with store.connect() as con:
        schema(con)
        count = con.execute('SELECT followup_count FROM crm_email_plan').fetchone()[0]
        drafts = current_drafts(con, count)
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(['email','company_name','bmt_subject','bmt_intro'] + ['bmt_followup_'+str(i) for i in range(1,count+1)])
    for draft in drafts:
        cells = [draft['email'],draft['company'],draft['subject'],draft['body'],*draft['followups']]
        writer.writerow(["'"+s if s.lstrip().startswith(('=','+','-','@')) else s for s in cells])
    return output.getvalue()


def reply_text(body):
    # Strip standard quoted history before interpreting an opt-out or a buying signal.
    return re.split(r'(?im)^\s*(?:on [^\n]{0,400}(?:\n[^\n]{0,400}){0,2}wrote:|from:\s|>|-{2,}\s*(?:original|forwarded) message|_{4,})',
                    body or '', maxsplit=1)[0].strip()


_DECLINE = re.compile(
    r"(?:^|[.!?,;]\s*|\n)\s*(?:(?:hey|hi|hello|thanks)[^,.!\n]{0,40}[,.!]\s*)?"
    r"(?:(?:sorry[, ]*|please\s+|no[, ]+|we(?:'re| are)\s+|i(?:'m| am)\s+){0,3})"
    r"(?:unsubscribe\b|remove (?:me|us|our (?:name|email|address))\b|take (?:me|us) off\b|"
    r"stop (?:emailing|contacting|messaging|sending)\b|(?:do not|don't) (?:email|contact|message)\b|"
    r"not interested\b|no[, ]+(?:thank you|thanks)\b)|"
    r"\b(?:please unsubscribe|unsubscribe (?:me|us)|(?:please|you) remove (?:me|us) from)\b",
    re.I,
)
_INTEREST = re.compile(
    r"(?:^|[.!?,;]\s*|\n)\s*(?:yes[,!. ]+|sure[,!. ]+)?(?:give me a call|call me|let's "
    r"(?:talk|book a call)|i'm interested|i am interested|tell me more)\b", re.I,
)


def classify(message):
    text = reply_text(message.get('body')).replace('’', "'")
    if _DECLINE.search(text) or message.get('interest_status') == -1:
        return 'declined'
    if re.search(r"\b(?:don't|do not) (?:phone|call)\b|\bemail only\b", text, re.I):
        return 'review'
    if _INTEREST.search(text):
        return 'interested'
    if message.get('interest_status') == 1 and re.search(
            r"(?:^|[,.!;?]\s*|\n)\s*(?:yes|sure|absolutely|sounds good|i'd like to hear more)\b", text, re.I):
        return 'interested'
    return 'review'


def reflect_reply(con, reply, status):
    if not reply['lead_id']:
        return
    lead = con.execute('SELECT stage,status,is_test FROM crm_leads WHERE id=?',(reply['lead_id'],)).fetchone()
    if not lead or lead['is_test'] or lead['stage']=='Archived' or lead['status'] in ('Won','Lost','Call booked'):
        return
    now = store.now()
    if status == 'interested' and lead['stage'] != 'Prospect':
        con.execute("""UPDATE crm_leads SET stage='Prospect',prospect_tier=2,status='Contacted',
            follow_up=NULL,updated_at=?,revision=revision+1 WHERE id=?""",(now,reply['lead_id']))
    if status == 'later' and lead['stage'] != 'Prospect':
        con.execute("""UPDATE crm_leads SET stage='Cold',status='Follow-up',updated_at=?,
            revision=revision+1 WHERE id=?""",(now,reply['lead_id']))
    con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',
        (reply['lead_id'],'Email outreach','Email reply ('+status+') from '+reply['email']+'\n'+reply['reply_text'],now))


def resolve_step(con, campaign, email, msg):
    if msg['kind'] != 'sent_unknown':
        return msg['kind'], msg.get('step')
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='crm_email_moves'").fetchone():
        return 'sent_unknown', None
    record = con.execute("""SELECT s.payload FROM crm_email_moves m JOIN crm_email_staging s
        ON s.email=m.email AND s.list_id=m.list_id WHERE m.campaign=? AND m.email=?""",
                         (campaign, email)).fetchone()
    if record:
        observed = ' '.join((msg.get('body') or '').split())
        frozen = json.loads(record['payload'])['steps']
        matches = [step['step'] for step in frozen if ' '.join(step['body'].split()) == observed]
        if len(matches) == 1:
            step = matches[0]
            return 'initial' if step == 0 else 'followup', step
    return 'sent_unknown', None


def ingest(con, campaign, messages):
    for msg in messages:
        if msg.get('campaign_id') != campaign:
            continue
        email = (msg.get('email') or '').strip().casefold()
        if not email:
            continue
        when = iso(parse(msg['occurred_at']))
        kind, step = resolve_step(con, campaign, email, msg)
        inserted = con.execute('INSERT OR IGNORE INTO crm_email_events VALUES(?,?,?,?,?,?,?)',
            (msg['id'],campaign,email,kind,when,step,msg.get('mailbox')))
        if not inserted.rowcount and kind in ('initial', 'followup'):
            con.execute("""UPDATE crm_email_events SET kind=?,step=? WHERE id=? AND campaign=?
                AND email=? AND kind='sent_unknown'""", (kind,step,msg['id'],campaign,email))
        if kind == 'initial':
            # Opaque steps cannot be called the original. A confirmed initial wins
            # even if a historical release stored an unverified earlier email.
            con.execute("""INSERT INTO crm_email_intro VALUES(?,?,?,?,?)
                ON CONFLICT(campaign,email) DO UPDATE SET subject=excluded.subject,
                body=excluded.body,occurred_at=excluded.occurred_at
                WHERE excluded.occurred_at < crm_email_intro.occurred_at OR NOT EXISTS(
                    SELECT 1 FROM crm_email_events e WHERE e.campaign=excluded.campaign AND e.email=excluded.email
                    AND e.kind='initial' AND e.occurred_at=crm_email_intro.occurred_at)""",
                (campaign,email,(msg.get('subject') or '')[:1000],(msg.get('body') or '')[:12000],when))
        if not inserted.rowcount:
            continue
        if msg['kind'] in ('bounce','unsubscribe'):
            con.execute('INSERT OR REPLACE INTO crm_email_stops VALUES(?,?)',(email,msg['kind']))
        if msg['kind'] != 'reply':
            continue
        leads = con.execute('SELECT id,company,phone FROM crm_leads WHERE lower(trim(email))=? LIMIT 2',(email,)).fetchall()
        lead = dict(leads[0]) if len(leads)==1 else {}
        if not leads and con.execute("SELECT 1 FROM sqlite_master WHERE name='crm_email_research_leads'").fetchone():
            import crm_email_intake
            lead = crm_email_intake.linked_contact(con, email) or {}
        status = classify(msg)
        previous = con.execute("""SELECT received_at,id FROM crm_email_replies WHERE campaign=? AND email=?
            ORDER BY received_at DESC,id DESC LIMIT 1""", (campaign, email)).fetchone()
        reply = dict(id=msg['id'],campaign=campaign,email=email,lead_id=lead.get('id'),company=lead.get('company',''),
            phone=lead.get('phone',''),reply_text=reply_text(msg.get('body'))[:12000],received_at=when,status=status)
        con.execute("""INSERT INTO crm_email_replies VALUES(:id,:campaign,:email,:lead_id,:company,
            :phone,:reply_text,:received_at,:status)""",reply)
        if status == 'declined':
            con.execute('INSERT OR REPLACE INTO crm_email_stops VALUES(?,?)',(email,status))
        if not previous or tuple(previous) < (when, msg['id']):
            if status != 'interested' or not con.execute('SELECT 1 FROM crm_email_stops WHERE email=?',(email,)).fetchone():
                reflect_reply(con,reply,status)


def review(reply_id, outcome):
    if outcome not in ('interested','later','declined','handled'):
        raise ValueError('Choose a reply outcome.')
    with store.connect() as con:
        schema(con)
        con.execute('BEGIN IMMEDIATE')
        row = con.execute('SELECT * FROM crm_email_replies WHERE id=? AND campaign=?',(reply_id,campaign_id())).fetchone()
        if not row:
            raise LookupError('Email reply not found.')
        if row['status']==outcome:
            return
        if con.execute("""SELECT 1 FROM crm_email_replies WHERE campaign=? AND email=?
                    AND (received_at,id)>(?,?)""", (campaign_id(),row['email'],row['received_at'],row['id'])).fetchone():
            raise ValueError('A newer reply has arrived. Refresh this conversation.')
        if outcome in ('later','interested') and con.execute('SELECT 1 FROM crm_email_stops WHERE email=?',(row['email'],)).fetchone():
            raise ValueError('This address has declined or opted out.')
        con.execute('UPDATE crm_email_replies SET status=? WHERE id=?',(outcome,reply_id))
        if outcome == 'declined':
            con.execute('INSERT OR REPLACE INTO crm_email_stops VALUES(?,?)',(row['email'],outcome))
        if outcome != 'handled':
            reflect_reply(con,row,outcome)


def sync(now=None):
    import crm_instantly as provider
    if not provider.configured():
        return False
    now = now or datetime.now(UTC)
    campaign = campaign_id()
    with store.connect() as con:
        schema(con)
        con.execute('BEGIN IMMEDIATE')
        state = con.execute('SELECT * FROM crm_email_sync WHERE campaign=?',(campaign,)).fetchone()
        if state and state['next_check'] and parse(state['next_check']) > now:
            return False
        con.execute('INSERT OR IGNORE INTO crm_email_sync(campaign) VALUES(?)',(campaign,))
        lease = iso(now + timedelta(minutes=POLL_MINUTES))
        con.execute('UPDATE crm_email_sync SET next_check=? WHERE campaign=?', (lease, campaign))
    # Include an overlap on each pass. Provider message IDs make replay harmless.
    recent = now - timedelta(days=2)
    overlap = parse(state['last_sync']) - timedelta(minutes=10) if state and state['last_sync'] else recent
    since = max(overlap, recent)
    try:
        for page in provider.iter_campaign_pages(since,now):
            with store.connect() as con:
                ingest(con,campaign,page)
        for page in provider.iter_stop_pages():
            with store.connect() as con:
                ingest(con,campaign,page)
        inventory = provider.delivery_summary()
        today = now.astimezone(LOCAL).date()
        day_start = datetime.combine(today,time.min,LOCAL)
        inventory['counts_day'] = today.isoformat()
        inventory['counts'] = provider.delivery_counts(day_start,now)
    except provider.InstantlyError as exc:
        with store.connect() as con:
            retry = max(POLL_MINUTES*60,int(getattr(exc,'retry_after',0) or 0))
            con.execute('UPDATE crm_email_sync SET note=?,next_check=? WHERE campaign=? AND next_check=?',
                        (str(exc)[:250], iso(now + timedelta(seconds=retry)), campaign, lease))
        return False
    with store.connect() as con:
        checkpoint = con.execute('UPDATE crm_email_sync SET last_sync=?,inventory=?,note=NULL WHERE campaign=? AND next_check=?',
                                 (iso(now), json.dumps(inventory), campaign, lease))
        if not checkpoint.rowcount:
            return False
        if since > overlap:
            con.execute('INSERT OR IGNORE INTO crm_email_catchup VALUES(?,?,?)', (campaign, iso(overlap), iso(since)))
        con.execute('INSERT OR IGNORE INTO crm_email_history VALUES(?,?,?)',
                    (campaign,iso(since),iso(parse(inventory['created_at'])) if inventory.get('created_at') else iso(now-timedelta(days=45))))
        history = con.execute('SELECT * FROM crm_email_history WHERE campaign=?',(campaign,)).fetchone()
        gap = con.execute("""SELECT target, until_at FROM crm_email_catchup WHERE campaign=?
                             ORDER BY until_at DESC LIMIT 1""", (campaign,)).fetchone()
    # Give each polling pass one bounded catch-up window after fresh mail. A
    # prolonged outage must not force today's callers to wait for the whole gap.
    end = parse(gap['until_at'] if gap else history['oldest'])
    target = parse(gap['target'] if gap else history['target'])
    start = max(target, end - timedelta(days=2))
    if start < end:
        try:
            for page in provider.iter_campaign_pages(start, end):
                with store.connect() as con:
                    ingest(con, campaign, page)
        except provider.InstantlyError:
            return True
        with store.connect() as con:
            if gap and start <= target:
                con.execute('DELETE FROM crm_email_catchup WHERE campaign=? AND target=? AND until_at=?',
                            (campaign, gap['target'], gap['until_at']))
            elif gap:
                con.execute('UPDATE crm_email_catchup SET until_at=? WHERE campaign=? AND target=? AND until_at=?',
                            (iso(start), campaign, gap['target'], gap['until_at']))
            else:
                con.execute('UPDATE crm_email_history SET oldest=? WHERE campaign=? AND oldest=?',
                            (iso(start), campaign, history['oldest']))
    return True


def snapshot(operator=False, now=None):
    import crm_email_sequence as seq
    import crm_instantly as provider
    now = now or datetime.now(UTC)
    campaign = campaign_id()
    with store.connect() as con:
        schema(con)
        plan = dict(con.execute('SELECT daily_limit,followup_count FROM crm_email_plan').fetchone())
        state = con.execute('SELECT * FROM crm_email_sync WHERE campaign=?',(campaign,)).fetchone()
        connected = provider.configured()
        last_sync = state['last_sync'] if state and connected else None
        note = state['note'] if state and connected else ''
        stale = last_sync and now-parse(last_sync)>timedelta(minutes=45)
        status = 'not_connected' if not connected else ('sync_error' if note or stale else 'connected' if last_sync else 'awaiting_sync')
        inv = json.loads(state['inventory']) if state and state['inventory'] and connected else {}
        boxes = inv.get('mailboxes') or []
        import crm_email_dispatch as dispatch
        result = dict(plan,provider='Instantly', dispatch=dispatch.overview(con, operator=operator),staging_enabled=bool(operator and staging_available()),operator=operator,connection_status=status,last_sync_at=last_sync,
            sync_note=note or ('Sync overdue.' if stale else ''),provider_daily_limit=inv.get('daily_limit'), campaign_status=inv.get('status'),
            cadence_days=list(seq.FOLLOWUP_DAYS[:plan['followup_count']]),batch_time='05:00', batch_timezone='America/Vancouver',
            mailbox_count=len(boxes) if inv.get('complete') else None,
            active_mailboxes=sum(box.get('status')==1 for box in boxes) if inv.get('complete') else None,
            warming_mailboxes=sum(box.get('warmup_status')==1 for box in boxes) if inv.get('complete') else None,
            mailboxes=boxes if operator else [],new_sent=None,followups_sent=None,unknown_sent=None,
            followups_due=None,available_new=None,reserved_followups=None,drafts=[],warm_replies=[],review_replies=[])
        if last_sync:
            day = now.astimezone(LOCAL).date()
            start = iso(datetime.combine(day,time.min,LOCAL))
            end = iso(datetime.combine(day+timedelta(days=1),time.min,LOCAL))
            counts = Counter({r[0]:r[1] for r in con.execute('SELECT kind,count(*) FROM crm_email_events WHERE campaign=? AND occurred_at>=? AND occurred_at<? GROUP BY kind',(campaign,start,end))})
            result.update(new_sent=counts['initial'],followups_sent=counts['followup'],unknown_sent=counts['sent_unknown'])
            totals = inv.get('counts') if inv.get('counts_day')==day.isoformat() else None
            observed = result['new_sent']+result['followups_sent']+result['unknown_sent']
            if totals and totals['total'] >= observed and totals['initial']>=result['new_sent'] and totals['followup']>=result['followups_sent']:
                result.update(new_sent=totals['initial'],followups_sent=totals['followup'],unknown_sent=0)
            rows = con.execute("""SELECT e.email,max(e.occurred_at) AS last_sent,max(e.step) AS step,
                sum(e.kind='sent_unknown') AS unknown FROM crm_email_events e WHERE e.campaign=?
                AND e.kind IN ('initial','followup','sent_unknown')
                AND NOT EXISTS(SELECT 1 FROM crm_email_events i WHERE i.email=e.email AND i.campaign=e.campaign
                    AND i.kind IN ('reply','auto_reply','bounce','unsubscribe'))
                AND NOT EXISTS(SELECT 1 FROM crm_email_stops s WHERE s.email=e.email)
                AND NOT EXISTS(SELECT 1 FROM crm_email_moves m WHERE m.campaign=e.campaign AND m.email=e.email
                    AND m.state='withdrawn') GROUP BY e.email""",(campaign,))
            due, reserved, uncertain = 0, 0, False
            for row in rows:
                if row['step'] is None or row['unknown']:
                    uncertain=True
                    continue
                reserved += max(0, plan['followup_count'] - row['step'])
                next_day = seq.next_followup_date(parse(row['last_sent']).astimezone(LOCAL).date(),row['step'],plan['followup_count'])
                if next_day and next_day <= day:
                    due += 1
            remote_limit = inv.get('daily_limit')
            cap = min(plan['daily_limit'],max(0,remote_limit)) if type(remote_limit) is int else plan['daily_limit']
            if inv.get('stop_on_reply') is not True:
                uncertain = True
                result['sync_note'] = (result['sync_note']+' Enable and verify Stop on reply in Instantly before running the campaign.').strip()
            if (type(remote_limit) is not int or not inv.get('complete')
                    or any(type(m.get('daily_limit')) is not int for m in boxes)):
                uncertain = True
            if inv.get('stop_on_auto_reply') is False:
                uncertain = True
            if inv.get('complete') and boxes and all(type(m.get('daily_limit')) is int for m in boxes):
                cap = min(cap,sum(max(0,m['daily_limit']) for m in boxes if m.get('status')==1))
            if inv.get('complete') and not boxes:
                cap = 0
            if inv.get('status') != 1:
                cap = 0
            history = con.execute('SELECT oldest,target FROM crm_email_history WHERE campaign=?',(campaign,)).fetchone()
            gaps = con.execute('SELECT 1 FROM crm_email_catchup WHERE campaign=? LIMIT 1', (campaign,)).fetchone()
            if gaps or (history and history['oldest'] > history['target']):
                result['sync_note'] = (result['sync_note']+' Earlier campaign history is syncing.').strip()
                uncertain = True
            if not uncertain and status=='connected':
                left = max(0, cap - sum(result[k] for k in ('new_sent','followups_sent','unknown_sent')) - due)
                if type(inv.get('daily_max_leads')) is int:
                    left = min(left, max(0, inv['daily_max_leads'] - result['new_sent']))
                result.update(followups_due=due, reserved_followups=reserved, available_new=left)
        if operator:
            result['staging_note'] = '' if staging_available() else 'Credit-based verification is off until enabled with a connected Instantly list and sender mailing address.'
            result['staging_counts'] = {r[0]:r[1] for r in con.execute(
                'SELECT state,count(*) FROM crm_email_staging WHERE list_id=? GROUP BY state',(staging_id(),))}
            drafts = current_drafts(con, plan['followup_count'])
            result['draft_count'] = len(drafts)
            result['drafts'] = [{key: value for key, value in draft.items() if key != 'steps'}
                                for draft in drafts[:25]]
            import crm_email_intake
            crm_email_intake.schema(con)
            rows = con.execute("""SELECT r.*,i.subject AS original_subject,i.body AS original_body,
                a.id AS research_id, a.planned_date AS research_date,
                COALESCE(l.stage NOT IN ('Email research','Archived') AND l.is_test=0,0) AS profile_visible FROM crm_email_replies r
                LEFT JOIN crm_leads l ON l.id=r.lead_id
                LEFT JOIN crm_email_research_leads a ON a.email=r.email
                LEFT JOIN crm_email_intro i ON i.campaign=r.campaign AND i.email=r.email AND EXISTS(
                    SELECT 1 FROM crm_email_events e WHERE e.email=i.email AND e.campaign=i.campaign
                    AND e.kind='initial' AND e.occurred_at=i.occurred_at) WHERE r.campaign=? AND NOT EXISTS(
                SELECT 1 FROM crm_email_replies n WHERE n.email=r.email AND n.campaign=r.campaign AND
                (n.received_at>r.received_at OR (n.received_at=r.received_at AND n.id>r.id)))
                AND r.status IN ('interested','review','later') AND NOT EXISTS(SELECT 1 FROM crm_email_stops s WHERE s.email=r.email)
                ORDER BY received_at DESC""",(campaign,))
            for row in rows:
                reply = dict(row)
                reply['profile_visible'] = bool(row['profile_visible'])
                result['warm_replies' if row['status']=='interested' else 'review_replies'].append(reply)
    return result
