"""Enroll verified outreach leads during the Vancouver morning batch, when enabled."""
import json
import os
from datetime import datetime, timedelta, time
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

import crm_email_outreach as outreach
import crm_email_sequence as sequence
import crm_instantly as instantly
import crm_instantly_enrollment as staging
import crm_store as store


BATCH = 100                       # /leads/list returns up to 100 records per page.
CHECK_MINUTES = 5
JOB_FIELDS = ('moved_lead_emails', 'skipped_duplicate_emails',
              'skipped_in_other_campaigns_emails', 'skipped_blocklisted_emails')


def enabled():
    return (os.getenv('INSTANTLY_AUTO_ENROLL', '').strip().casefold() == 'true'
            and instantly.configured() and bool(outreach.staging_id())
            and outreach.staging_id() != outreach.campaign_id()
            and bool(os.getenv('BMT_OUTREACH_POSTAL_ADDRESS', '').strip()))


def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS crm_email_dispatch_runs (
        campaign TEXT NOT NULL, list_id TEXT NOT NULL, next_check TEXT, last_run TEXT, note TEXT,
        PRIMARY KEY(campaign,list_id))""")
    con.execute("""CREATE TABLE IF NOT EXISTS crm_email_moves (
        list_id TEXT NOT NULL, email TEXT NOT NULL, campaign TEXT NOT NULL, provider_id TEXT,
        state TEXT NOT NULL, job_id TEXT, checked_at TEXT NOT NULL,
        PRIMARY KEY(list_id,email), UNIQUE(campaign,email))""")
    con.execute("""CREATE TABLE IF NOT EXISTS crm_email_allowance (
        campaign TEXT PRIMARY KEY, checked_at TEXT NOT NULL, summary TEXT NOT NULL)""")


def overview(con, *, operator=False):
    schema(con)
    scope = outreach.campaign_id(), outreach.staging_id()
    run = con.execute('SELECT last_run,note FROM crm_email_dispatch_runs WHERE campaign=? AND list_id=?', scope).fetchone()
    counts = dict(con.execute('SELECT state,count(*) FROM crm_email_moves WHERE campaign=? AND list_id=? GROUP BY state', scope))
    allowance = con.execute('SELECT summary FROM crm_email_allowance WHERE campaign=?', scope[:1]).fetchone()
    return dict(enabled=enabled(), verification_enabled=outreach.staging_available(),
                last_run_at=run['last_run'] if run else None, note=(run['note'] or '') if run else '',
                counts=counts, workspace=json.loads(allowance[0]) if allowance and operator else None)


def _validate_campaign(campaign, campaign_id, plan, now):
    if campaign.get('id') != campaign_id or campaign.get('status') != 1:
        raise instantly.InstantlyError('Waiting for the designated Instantly campaign to be active.')
    if (campaign.get('stop_on_reply') is not True or campaign.get('stop_on_auto_reply') is not True
            or campaign.get('prioritize_new_leads') is True or campaign.get('allow_risky_contacts') is True
            or campaign.get('disable_bounce_protect') is True):
        raise instantly.InstantlyError('Use reply and auto-reply stops, follow-ups first, and bounce protection in Instantly.')
    if type(campaign.get('daily_limit')) is not int or not 1 <= campaign['daily_limit'] <= plan['daily_limit']:
        raise instantly.InstantlyError('Set the Instantly campaign cap between one and the CRM daily limit.')
    sequences = campaign.get('sequences') or []
    steps = sequences[0].get('steps') or [] if len(sequences) == 1 else []
    count = plan['followup_count']
    if len(steps) != count + 1:
        raise instantly.InstantlyError('Match the Instantly sequence length to the CRM follow-up count.')
    for index, step in enumerate(steps):
        variable = '{{bmt_followup_%d}}' % index if index else '{{bmt_intro}}'
        variants = [v for v in step.get('variants', []) if not v.get('v_disabled')]
        if not variants or step.get('type') != 'email':
            raise instantly.InstantlyError('Each campaign step needs an enabled email variant.')
        for variant in variants:
            visible = instantly._PlainText()
            visible.feed(variant.get('body') or '')
            subject = (variant.get('subject') or '').strip()
            if (''.join(visible.text).strip() != variable
                    or (not index and subject != '{{bmt_subject}}')
                    or (index and subject not in ('', 'Re: {{bmt_subject}}'))):
                raise instantly.InstantlyError('Match the personalized subject and body fields to the CRM sequence.')
        if index < count and (step.get('delay_unit', 'days') != 'days' or step.get('delay') != sequence.FOLLOWUP_DAYS[index]):
            raise instantly.InstantlyError('Match the Instantly wait between steps to the CRM calendar-day delays.')

    configuration = campaign.get('campaign_schedule') or {}
    schedules = configuration.get('schedules') or []
    if len(schedules) != 1:
        raise instantly.InstantlyError('Use one morning schedule for this campaign.')
    schedule = schedules[0]
    local = now.astimezone(outreach.LOCAL)
    day = local.date().isoformat()
    try:
        zone = ZoneInfo(schedule['timezone'])
        start = time.fromisoformat(schedule['timing']['from'])
        end = time.fromisoformat(schedule['timing']['to'])
    except (KeyError, TypeError, ValueError, ZoneInfoNotFoundError):
        raise instantly.InstantlyError('Check the timezone and hours on the campaign schedule.') from None
    times_match = local.utcoffset() == now.astimezone(zone).utcoffset()
    daily = all(schedule.get('days', {}).get(str(index)) is True for index in range(7))
    if start != time(5) or end <= start or not daily or not times_match:
        raise instantly.InstantlyError('Set the campaign to start daily at 5 a.m. Vancouver time.')
    if (configuration.get('start_date') and day < configuration['start_date']
            or configuration.get('end_date') and day > configuration['end_date']):
        raise instantly.InstantlyError('The current date is outside the campaign schedule.')
    return start <= local.time() < end


def _lookup(key, scope_filter, emails):
    result = instantly._read('/leads/list', dict(scope_filter, contacts=emails, limit=BATCH), key)
    rows = result.get('items')
    if not isinstance(rows, list) or result.get('next_starting_after'):
        raise instantly.InstantlyError('Instantly returned an incomplete recipient lookup.')
    scope_key, scope_id = next(iter(scope_filter.items()))
    by_email = {}
    for row in rows:
        email = (row.get('email') or '').casefold() if isinstance(row, dict) else ''
        if email not in emails or row.get(scope_key) != scope_id or email in by_email:
            raise instantly.InstantlyError('Instantly returned an ambiguous recipient lookup.')
        by_email[email] = row
    return by_email


def _reconcile(con, key, scope, stamp):
    campaign, list_id = scope
    job = con.execute("""SELECT job_id,state FROM crm_email_moves WHERE campaign=? AND list_id=?
                         AND state IN ('submitted','withdraw_submitted')
                         ORDER BY checked_at LIMIT 1""", scope).fetchone()
    if job:
        job_id, original_state = job
        withdrawal = original_state == 'withdraw_submitted'
        info = instantly._read('/background-jobs/' + quote(job_id, safe=''),
                               {'data_fields': ','.join(JOB_FIELDS)}, key)
        if info.get('id') != job_id or info.get('type') != 'move-leads':
            raise instantly.InstantlyError('Instantly returned an unexpected move job.')
        data = info.get('data') or {}
        moved = {e.casefold() for e in data.get(JOB_FIELDS[0], [])}
        skipped = {e.casefold() for field in JOB_FIELDS[1:] for e in data.get(field, [])}
        finished = info.get('status') in ('success', 'failed', 'cancelled')
        emails = con.execute('SELECT email FROM crm_email_moves WHERE campaign=? AND list_id=? AND job_id=?',
                             (*scope, job_id)).fetchall()
        for (email,) in emails:
            state = original_state
            if finished and withdrawal:
                state = 'withdrawn' if email in moved else 'withdraw_uncertain'
            elif finished:
                state = 'enrolled' if email in moved else 'skipped' if email in skipped else 'uncertain'
            con.execute('UPDATE crm_email_moves SET state=?,checked_at=? WHERE campaign=? AND list_id=? AND email=?',
                        (state, stamp, campaign, list_id, email))
        con.commit()
    # A network failure can lose the result after Instantly accepted the move.
    # Only a positive lookup of the same lead clears the reservation.
    for withdrawal in (False, True):
        states = ('withdraw_claim', 'withdraw_uncertain') if withdrawal else ('claim', 'uncertain')
        rows = con.execute("""SELECT email,provider_id FROM crm_email_moves WHERE campaign=? AND list_id=?
                              AND state IN (?,?) ORDER BY checked_at LIMIT ?""", (*scope, *states, BATCH)).fetchall()
        if rows:
            target = {'list_id': list_id} if withdrawal else {'campaign': campaign}
            recipients = _lookup(key, target, [r['email'] for r in rows])
            for row in rows:
                hit = recipients.get(row['email'])
                if hit and hit.get('id') == row['provider_id']:
                    state = 'withdrawn' if withdrawal else 'enrolled'
                else:
                    state = 'withdraw_uncertain' if withdrawal else 'uncertain'
                con.execute('UPDATE crm_email_moves SET state=?,checked_at=? WHERE list_id=? AND campaign=? AND email=?',
                            (state, stamp, list_id, campaign, row['email']))
            con.commit()


def _claim_verified(key, scope, now, count, capacity):
    campaign, list_id = scope
    stamp = outreach.iso(now)
    day = now.astimezone(outreach.LOCAL).date().isoformat()
    with store.connect() as con:
        rows = con.execute("""SELECT s.email,d.lead_id FROM crm_email_staging s
            JOIN crm_email_drafts d ON d.email=s.email LEFT JOIN crm_email_moves m ON m.email=s.email AND
            (m.list_id=s.list_id OR m.campaign=?) WHERE s.list_id=? AND s.state='accepted' AND
            COALESCE(json_extract(s.payload,'$.planned_date'),'')<=? AND
            (m.email IS NULL OR (m.state='verifying' AND m.list_id=s.list_id AND m.campaign=?))
            ORDER BY COALESCE(m.checked_at,''),COALESCE(json_extract(s.payload,'$.planned_date'),''),s.rowid LIMIT ?""",
            (campaign, list_id, day, campaign, BATCH)).fetchall()
    if not rows or capacity <= 0:
        return []
    remote = _lookup(key, {'list_id': list_id}, [r['email'] for r in rows])
    with store.connect() as con:
        con.execute('BEGIN IMMEDIATE')
        if con.execute('SELECT followup_count FROM crm_email_plan WHERE id=1').fetchone()[0] != count:
            return []
        drafts = sequence.prepare_candidates(con, only_ids=[r['lead_id'] for r in rows], limit=len(rows),
                                             followup_count=count, excluded_emails=outreach.exclusions(con))
        drafts = {d['email']: d for d in drafts}
        claims = []
        for row in rows:
            if len(claims) == capacity:
                break
            email = row['email']
            lead = remote.get(email)
            draft = drafts.get(email)
            state = 'verifying'
            if not draft:
                state = 'suppressed'
            elif draft.get('planned_date') and draft['planned_date'] > day:
                continue
            elif lead and (lead.get('status') != 1 or lead.get('email_reply_count') or lead.get('lt_interest_status') is not None
                           or lead.get('timestamp_last_contact') or lead.get('campaign') or (lead.get('verification_status') or 0) < 0):
                state = 'skipped'
            elif lead and lead.get('verification_status') == 1 and lead.get('id'):
                state = 'claim' if staging.matches(lead, draft) else 'copy_changed'
            ident = lead.get('id') if lead else None
            claim = con.execute("""INSERT INTO crm_email_moves(list_id,email,campaign,provider_id,state,checked_at)
                VALUES(?,?,?,?,?,?) ON CONFLICT(list_id,email) DO UPDATE SET provider_id=excluded.provider_id,
                state=excluded.state,checked_at=excluded.checked_at WHERE crm_email_moves.state='verifying'
                AND crm_email_moves.campaign=excluded.campaign""", (list_id, email, campaign, ident, state, stamp))
            if claim.rowcount and state == 'claim':
                claims.append((email, ident))
        return claims


def _move(key, list_id, campaign, claims, *, withdraw=False):
    payload = dict(list_id=list_id, to_campaign_id=campaign, ids=[r[1] for r in claims],
                   copy_leads=False, check_duplicates=True, check_duplicates_in_campaigns=True,
                   skip_leads_in_verification=True, skip_invalid_emails=True, reset_interest_status=False)
    if withdraw:
        payload = dict(campaign=campaign, to_list_id=list_id, ids=[r[1] for r in claims],
                       copy_leads=False, check_duplicates=True, skip_leads_in_verification=False,
                       skip_invalid_emails=False, reset_interest_status=False)
    try:
        response = requests.post(instantly.API + '/leads/move', headers={'Authorization': 'Bearer ' + key},
                                 json=payload, timeout=(5, 25), allow_redirects=False)
        job = response.json() if response.status_code == 200 else {}
    except (requests.RequestException, ValueError):
        job = {}
    if not isinstance(job, dict) or not job.get('id') or job.get('type') != 'move-leads':
        raise instantly.InstantlyError('Move result unconfirmed. The next pass will check the destination.')
    return job['id']


def _withdraw_disqualified(key, scope, stamp):
    """Pull a previously enrolled company out if the CRM records a call, DM, or status that ends cold outreach."""
    campaign, list_id = scope
    with store.connect() as con:
        active = con.execute("""SELECT m.email,m.provider_id,d.lead_id FROM crm_email_moves m
            JOIN crm_email_drafts d ON d.email=m.email WHERE m.campaign=? AND m.list_id=? AND m.state='enrolled'
            AND NOT EXISTS(SELECT 1 FROM crm_email_events e WHERE e.campaign=m.campaign AND e.email=m.email
                           AND e.kind IN ('reply','auto_reply','unsubscribe','bounce'))""", scope).fetchall()
        if not active:
            return
        stops = {r[0] for r in con.execute('SELECT email FROM crm_email_stops')}
        eligible = sequence.eligible_contacts(con, [row['lead_id'] for row in active], stops)
        withdrawn = [row for row in active if eligible.get(row['lead_id']) != row['email']][:BATCH]
    if not withdrawn:
        return
    remote = _lookup(key, {'campaign': campaign}, [row['email'] for row in withdrawn])
    claims = []
    with store.connect() as con:
        con.execute('BEGIN IMMEDIATE')
        for row in withdrawn:
            target = remote.get(row['email'])
            matches = target and target.get('id') == row['provider_id']
            state = 'withdraw_claim' if matches else 'withdraw_uncertain'
            updated = con.execute("""UPDATE crm_email_moves SET state=?,checked_at=?,job_id=NULL
                WHERE campaign=? AND list_id=? AND email=? AND state='enrolled'""",
                (state, stamp, *scope, row['email']))
            if updated.rowcount and matches:
                claims.append((row['email'], row['provider_id']))
    if claims:
        job_id = _move(key, list_id, campaign, claims, withdraw=True)
        with store.connect() as con:
            con.executemany("""UPDATE crm_email_moves SET state='withdraw_submitted',job_id=?,checked_at=?
                WHERE campaign=? AND list_id=? AND email=? AND state='withdraw_claim'""",
                [(job_id, stamp, *scope, email) for email, _ in claims])


def _capacity(con, campaign, snapshot, allowance):
    # Confirmed transfers can still be waiting for their first send. A network
    # timeout also reserves its slot until reconciled, even after midnight.
    counts = dict(con.execute("""SELECT m.state,count(*) FROM crm_email_moves m WHERE m.campaign=?
        AND state IN ('claim','submitted','uncertain','enrolled') AND NOT EXISTS(
            SELECT 1 FROM crm_email_events e WHERE e.email=m.email AND e.campaign=m.campaign)
        AND NOT EXISTS(SELECT 1 FROM crm_email_stops s WHERE s.email=m.email) GROUP BY m.state""", (campaign,)))
    pending_first = sum(counts.values())
    unconfirmed = pending_first - counts.get('enrolled', 0)
    sequence_length = 1 + snapshot['followup_count']
    send_slots = (allowance['remaining_sends'] - snapshot['reserved_followups']) // sequence_length
    return max(0, min(snapshot['available_new'] - pending_first, allowance['contact_slots'] - unconfirmed,
                      send_slots - pending_first))


def _run(key, scope, now):
    campaign, list_id = scope
    stamp = outreach.iso(now)
    with store.connect() as con:
        _reconcile(con, key, scope, stamp)
    _withdraw_disqualified(key, scope, stamp)
    with store.connect() as con:
        pending = con.execute("""SELECT 1 FROM crm_email_moves WHERE campaign=? AND list_id=?
            AND state IN ('withdraw_claim','withdraw_submitted','withdraw_uncertain') LIMIT 1""", scope).fetchone()
    if pending:
        raise instantly.InstantlyError('Awaiting confirmation that an ineligible CRM contact was removed from the campaign.')
    snapshot = outreach.snapshot(now=now)
    if snapshot['connection_status'] != 'connected' or snapshot['available_new'] is None:
        raise instantly.InstantlyError('Waiting for complete, current campaign activity and sender limits.')
    settings = instantly._read('/campaigns/' + quote(campaign, safe=''), {}, key)
    in_window = _validate_campaign(settings, campaign, snapshot, now)
    allowance = instantly.workspace_allowance(now)
    with store.connect() as con:
        con.execute('INSERT OR REPLACE INTO crm_email_allowance VALUES(?,?,?)', (campaign, stamp, json.dumps(allowance)))
        capacity = _capacity(con, campaign, snapshot, allowance)
        pending_stage = con.execute("""SELECT count(*) FROM crm_email_staging s WHERE s.list_id=?
            AND s.state IN ('queued','pending','retry','in_flight','accepted') AND NOT EXISTS(
                SELECT 1 FROM crm_email_moves m WHERE m.email=s.email AND m.list_id=s.list_id
                AND m.state!='verifying')""", (list_id,)).fetchone()[0]
    # Research can be verified ahead of the next batch. Only the active window
    # can move a due, verified recipient into the campaign.
    day = now.astimezone(outreach.LOCAL)
    staging_day = day.date() if in_window or day.hour < 5 else day.date() + timedelta(days=1)
    to_stage = min(BATCH, capacity - pending_stage)
    if to_stage > 0 and outreach.staging_available():
        outreach.prepare_drafts(maximum=to_stage)
        outreach.stage_drafts(maximum=to_stage, through_date=staging_day.isoformat())
    if not in_window or capacity <= 0:
        return 0
    claims = _claim_verified(key, scope, now, snapshot['followup_count'], capacity)
    if claims:
        job_id = _move(key, list_id, campaign, claims)
        with store.connect() as con:
            con.executemany("""UPDATE crm_email_moves SET state='submitted',job_id=?,checked_at=?
                WHERE list_id=? AND email=? AND campaign=? AND state='claim'""",
                [(job_id, stamp, list_id, email, campaign) for email, _ in claims])
    return len(claims)


def run_once(now=None):
    """Never create, activate, resume, or change settings on a provider campaign."""
    if not enabled():
        return dict(status='disabled', note='', submitted=0)
    now = now or datetime.now(outreach.UTC)
    scope = outreach.campaign_id(), outreach.staging_id()
    with store.connect() as con:
        outreach.schema(con)
        schema(con)
        con.execute('BEGIN IMMEDIATE')
        con.execute('INSERT OR IGNORE INTO crm_email_dispatch_runs(campaign,list_id) VALUES(?,?)', scope)
        lease = con.execute("""UPDATE crm_email_dispatch_runs SET next_check=? WHERE campaign=? AND list_id=?
            AND (next_check IS NULL OR next_check<=?)""",
            (outreach.iso(now + timedelta(minutes=CHECK_MINUTES)), *scope, outreach.iso(now)))
        if not lease.rowcount:
            return dict(status='waiting', note='', submitted=0)
    note = ''
    submitted = 0
    try:
        submitted = _run(os.environ['INSTANTLY_API_KEY'].strip(), scope, now)
    except instantly.InstantlyError as exc:
        note = str(exc)
    with store.connect() as con:
        con.execute('UPDATE crm_email_dispatch_runs SET note=?,last_run=? WHERE campaign=? AND list_id=?',
                    (note, outreach.iso(now), *scope))
    return dict(status='waiting' if note else 'ready', note=note, submitted=submitted)
