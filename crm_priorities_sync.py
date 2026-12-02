"""Deliver the CRM's small daily plan to the owner's existing Notes app."""
import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

import requests
import crm_store as store
from zoneinfo import ZoneInfo
LOCAL = ZoneInfo('America/Vancouver')

NOTES_BASE = 'https://bmdw-estimator.onrender.com/notes/'


def _now(value=None):
    value = value or datetime.now(timezone.utc)
    if value.tzinfo is None:
        raise ValueError('Use a time with a time zone.')
    return value.astimezone(timezone.utc)


def schema(con):
    con.execute('''CREATE TABLE IF NOT EXISTS crm_priorities_sync (
        id INTEGER PRIMARY KEY CHECK(id=1),
        last_attempt_at TEXT, last_success_at TEXT, last_success_day TEXT,
        last_error TEXT NOT NULL DEFAULT '', result TEXT NOT NULL DEFAULT '{}',
        lease_id TEXT, lease_until TEXT, retry_at TEXT)''')
    con.execute('INSERT OR IGNORE INTO crm_priorities_sync(id) VALUES(1)')


def status(now=None, settings=None):
    from crm_priorities import config
    now = _now(now)
    settings = settings or config()['settings']
    local = now.astimezone(LOCAL)
    hour, minute = map(int, settings['push_time'].split(':'))
    due = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    with store.connect() as con:
        schema(con)
        row = dict(con.execute('SELECT * FROM crm_priorities_sync WHERE id=1').fetchone())
    busy = bool(row['lease_until'] and row['lease_until'] > now.isoformat())
    synced_today = row['last_success_day'] == local.date().isoformat()
    if synced_today:
        due += timedelta(days=1)
    elif due <= local:
        due = local + timedelta(minutes=1)
    next_run = due.isoformat() if settings['enabled'] else None
    if row['last_error'] and row['retry_at'] and settings['enabled']:
        next_run = row['retry_at']
    return dict(state='syncing' if busy else 'paused' if not settings['enabled'] else 'error' if row['last_error'] else 'synced' if row['last_success_at'] else 'waiting',
                last_success_at=row['last_success_at'], last_attempt_at=row['last_attempt_at'],
                error=row['last_error'] or None, next_run_at=next_run,
                result=json.loads(row['result']))


class _CSRF(HTMLParser):
    token = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'meta' and attrs.get('name') == 'csrf':
            self.token = attrs.get('content')


def deliver(payload, session_factory=requests.Session):
    """Use Notes' existing session and CSRF protection; no new credentials."""
    with session_factory() as session:
        page = session.get(NOTES_BASE, timeout=(5, 20), allow_redirects=False)
        if page.status_code != 200:
            raise RuntimeError('Mickey’s Notes is unavailable or requires sign-in.')
        parser = _CSRF()
        parser.feed(page.text)
        if not parser.token:
            raise RuntimeError('Mickey’s Notes did not provide its save token.')
        response = session.put(NOTES_BASE + 'api/integrations/bmt-priorities',
                               json=payload, headers={'X-CSRF-Token': parser.token},
                               timeout=(5, 30), allow_redirects=False)
        if response.status_code != 200:
            raise RuntimeError('Mickey’s Notes could not save the priorities. It will retry.')
        result = response.json()
        if not isinstance(result, dict) or result.get('ok') is not True or result.get('plan_date') != payload['plan_date']:
            raise RuntimeError('Mickey’s Notes did not confirm the saved plan.')
        # Keep only non-sensitive delivery counts, not the owner's task content.
        counts = {key: result.get(key, 0) for key in ('added', 'updated', 'skipped')}
        if any(type(value) is not int or value < 0 for value in counts.values()):
            raise RuntimeError('Mickey’s Notes returned an invalid delivery confirmation.')
        return counts


def run_due(now=None, *, force=False, sender=None):
    """One daily delivery, a bounded retry after failure, and a crash-safe lease."""
    import crm_priorities
    now = _now(now)
    cfg = crm_priorities.config()['settings']
    local = now.astimezone(LOCAL)
    day = local.date().isoformat()
    hour, minute = map(int, cfg['push_time'].split(':'))
    due = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if not force and not cfg['enabled']:
        return status(now, cfg)
    lease = secrets.token_hex(16)
    with store.connect() as con:
        con.execute('BEGIN IMMEDIATE')
        schema(con)
        row = con.execute('SELECT * FROM crm_priorities_sync WHERE id=1').fetchone()
        if (row['lease_until'] and row['lease_until'] > now.isoformat()
                or not force and local < due and not row['last_error']
                or not force and row['last_success_day'] == day and not row['last_error']
                or not force and row['retry_at'] and row['retry_at'] > now.isoformat()):
            acquired = False
        else:
            con.execute('''UPDATE crm_priorities_sync SET lease_id=?,lease_until=?,last_attempt_at=? WHERE id=1''',
                        (lease, (now + timedelta(minutes=3)).isoformat(), now.isoformat()))
            acquired = True
    if not acquired:
        return status(now, cfg)
    try:
        payload = crm_priorities.plan(now)
        result = (sender or deliver)(payload)
        with store.connect() as con:
            schema(con)
            con.execute('''UPDATE crm_priorities_sync SET last_success_at=?,last_success_day=?,last_error='',
                result=?,lease_id=NULL,lease_until=NULL,retry_at=NULL WHERE id=1 AND lease_id=?''',
                        (now.isoformat(), day, json.dumps(result), lease))
    except Exception:
        logging.exception('BMT priorities delivery failed')
        with store.connect() as con:
            schema(con)
            con.execute('''UPDATE crm_priorities_sync SET last_error=?,lease_id=NULL,lease_until=NULL,retry_at=?
                WHERE id=1 AND lease_id=?''',
                        ('Could not confirm the sync with Mickey’s Notes. ' +
                         ('An automatic retry is scheduled.' if cfg['enabled'] else 'Use Sync now to retry.'),
                         (now + timedelta(minutes=15)).isoformat(), lease))
    return status(now, cfg)
