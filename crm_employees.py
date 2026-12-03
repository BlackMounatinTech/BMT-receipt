"""Recruiting records kept separate from sales leads and sending integrations."""
import hashlib
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

import crm_store as store

ROLES = ('setter', 'closer')
STAGES = ('Sourced', 'Contacted', 'Replied', 'Screening', 'Interview booked', 'Trial', 'Hired', 'Not proceeding')
CHANNELS = ('Instagram', 'Facebook', 'Skool', 'LinkedIn', 'Job board', 'Referral', 'Other')
KINDS = ('outreach', 'reply', 'note')
LIMITS = {
    'name': 200, 'role': 20, 'stage': 40, 'channel': 40, 'profile_url': 2000,
    'email': 250, 'phone': 100, 'location': 250, 'experience': 4000,
    'availability': 2000, 'compensation': 2000, 'next_step': 2000, 'notes': 12000,
}
LEGACY_SETTER_TEMPLATE = "Hey {first_name}, I'm Michael with Black Mountain Technologies. We're looking for an appointment setter to help us connect with contractors about our advertising services. Are you open to a quick conversation about your outbound experience, availability and what you're looking for? We can discuss the responsibilities and compensation together."
DEFAULT_TEMPLATES = {
    'setter': "Hey {first_name}, I’m Michael, owner of Black Mountain Technologies and Black Mountain Dirt Works. We’re looking for a Canada-based cold caller to book meetings with U.S. contractors about our advertising services.\n\nWe provide lead lists, our CRM, scripts and training. The paid trial is three days, six hours/day at $30 CAD/hour ($540 for 18 hours), targeting 250 calls/day. Pay is for hours worked. You’ll need your own phone/computer and reliable internet; we’ll confirm the BMT calling setup before the trial.\n\nOpen to a quick 10-minute chat one evening? I’m available 5–8 p.m. Vancouver time.",
    'closer': "Hey {first_name}, I'm Michael with Black Mountain Technologies. We're looking for a sales closer for our contractor advertising service. Are you open to a quick conversation about your sales-call experience, availability and what you're looking for? We can discuss the role, expectations and compensation together.",
}

_SELECT = '''SELECT c.*,
    (SELECT MAX(a.occurred_at) FROM crm_employee_activities a WHERE a.candidate_id=c.id) AS last_activity_at,
    COALESCE((SELECT a.text FROM crm_employee_activities a WHERE a.candidate_id=c.id
        AND a.kind IN ('outreach','reply') ORDER BY a.occurred_at DESC,a.id DESC LIMIT 1),'') AS latest_message
    FROM crm_employee_candidates c'''


def _schema(con):
    con.executescript('''
        CREATE TABLE IF NOT EXISTS crm_employee_candidates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('setter','closer')),
            stage TEXT NOT NULL CHECK(stage IN ('Sourced','Contacted','Replied','Screening','Interview booked','Trial','Hired','Not proceeding')),
            channel TEXT NOT NULL DEFAULT 'Other', profile_url TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '', location TEXT NOT NULL DEFAULT '',
            experience TEXT NOT NULL DEFAULT '', availability TEXT NOT NULL DEFAULT '',
            compensation TEXT NOT NULL DEFAULT '', next_step TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
            revision INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS crm_employee_activities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            candidate_id INTEGER NOT NULL REFERENCES crm_employee_candidates(id),
            kind TEXT NOT NULL CHECK(kind IN ('outreach','reply','note')), text TEXT NOT NULL,
            channel TEXT NOT NULL, occurred_at TEXT NOT NULL, created_at TEXT NOT NULL,
            idempotency_key TEXT, request_fingerprint TEXT,
            UNIQUE(candidate_id,idempotency_key)
        );
        CREATE INDEX IF NOT EXISTS crm_employee_activity_history
            ON crm_employee_activities(candidate_id,occurred_at DESC,id DESC);
        CREATE TABLE IF NOT EXISTS crm_employee_templates (
            role TEXT PRIMARY KEY CHECK(role IN ('setter','closer')),
            text TEXT NOT NULL, updated_at TEXT NOT NULL
        );
    ''')
    for role, text in DEFAULT_TEMPLATES.items():
        con.execute('INSERT OR IGNORE INTO crm_employee_templates(role,text,updated_at) VALUES(?,?,?)',
                    (role, text, store.now()))
    # Replace only our untouched stock draft with Michael's approved trial offer.
    con.execute("UPDATE crm_employee_templates SET text=?,updated_at=? WHERE role='setter' AND text=?",
                (DEFAULT_TEMPLATES['setter'],store.now(),LEGACY_SETTER_TEMPLATE))
    con.commit()


def _payload(payload):
    if not isinstance(payload, dict):
        raise ValueError('Provide a recruiting record.')
    return payload


def _text(value, label, limit, required=False):
    if not isinstance(value, str) or '\x00' in value or len(value) > limit:
        raise ValueError(f'Keep {label} under {limit:,} characters.')
    value = value.strip()
    if required and not value:
        raise ValueError(f'Add {label}.')
    return value


def _choice(value, choices, label):
    value = _text(value, label, 100, required=True)
    if value not in choices:
        raise ValueError(f'Choose a valid {label}.')
    return value


def _id(value):
    if type(value) is not int or value < 1:
        raise ValueError('Choose a valid candidate.')
    return value


def _revision(payload):
    value = payload.get('revision')
    if type(value) is not int or value < 0:
        raise ValueError('Refresh the candidate before saving.')
    return value


def _fields(payload, previous=None):
    base = {key: '' for key in LIMITS}
    base['channel'] = 'Other'
    if previous:
        base.update({key: previous[key] for key in LIMITS})
    base.update({key: payload[key] for key in LIMITS if key in payload})
    values = {key: _text(value, key.replace('_', ' '), LIMITS[key], key in ('name','role','stage'))
              for key, value in base.items()}
    values['role'] = _choice(values['role'], ROLES, 'role')
    values['stage'] = _choice(values['stage'], STAGES, 'stage')
    values['channel'] = _choice(values['channel'], CHANNELS, 'channel')
    if values['profile_url']:
        try:
            parsed = urlsplit(values['profile_url'])
            if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password or re.search(r'[\s\x00-\x1f\x7f]', values['profile_url']):
                raise ValueError()
            parsed.port
        except ValueError:
            raise ValueError('Use a profile URL beginning with http:// or https://.') from None
    if values['email'] and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', values['email']):
        raise ValueError('Add a valid email address or leave it blank.')
    return values


def _load(con, candidate_id, details=True):
    row = con.execute(_SELECT + ' WHERE c.id=?', (candidate_id,)).fetchone()
    if not row:
        return None
    candidate = dict(row)
    if details:
        candidate['activities'] = [dict(item) for item in con.execute('''
            SELECT id,candidate_id,kind,text,channel,occurred_at,created_at
            FROM crm_employee_activities WHERE candidate_id=? ORDER BY occurred_at DESC,id DESC''', (candidate_id,))]
    return candidate


def _templates(con):
    return {row['role']: row['text'] for row in con.execute('SELECT role,text FROM crm_employee_templates ORDER BY role')}


def _note(con, candidate_id, text, channel, stamp):
    con.execute('''INSERT INTO crm_employee_activities(candidate_id,kind,text,channel,occurred_at,created_at)
        VALUES(?,'note',?,?,?,?)''', (candidate_id, text, channel, stamp, stamp))


def snapshot():
    with store.connect() as con:
        _schema(con)
        rows = con.execute(_SELECT + ' ORDER BY c.updated_at DESC,c.id DESC').fetchall()
        return dict(candidates=[dict(row) for row in rows], templates=_templates(con))


def get(candidate_id):
    candidate_id = _id(candidate_id)
    with store.connect() as con:
        _schema(con)
        return _load(con, candidate_id)


def create(payload):
    values = _fields(_payload(payload))
    with store.connect() as con:
        _schema(con)
        con.execute('BEGIN IMMEDIATE')
        stamp = store.now()
        fields = list(LIMITS)
        candidate_id = con.execute('INSERT INTO crm_employee_candidates(' + ','.join(fields) + ',created_at,updated_at) VALUES(' + ','.join('?' for _ in range(len(fields)+2)) + ')',
                                   [values[key] for key in fields]+[stamp, stamp]).lastrowid
        _note(con, candidate_id, 'Candidate added for '+values['role']+' recruiting. Stage: '+values['stage']+'.', values['channel'], stamp)
        return _load(con, candidate_id)


def update(candidate_id, payload):
    candidate_id = _id(candidate_id)
    payload = _payload(payload)
    revision = _revision(payload)
    with store.connect() as con:
        _schema(con)
        con.execute('BEGIN IMMEDIATE')
        previous = _load(con, candidate_id, details=False)
        if not previous:
            raise LookupError('Candidate not found.')
        if previous['revision'] != revision:
            raise store.Conflict('This candidate changed elsewhere. Refresh before saving.')
        values = _fields(payload, previous)
        changed = [key for key in LIMITS if values[key] != previous[key]]
        if not changed:
            return _load(con, candidate_id)
        stamp = store.now()
        result = con.execute('UPDATE crm_employee_candidates SET ' + ','.join(key+'=?' for key in changed) + ',updated_at=?,revision=revision+1 WHERE id=? AND revision=?',
                             [values[key] for key in changed]+[stamp, candidate_id, revision])
        if result.rowcount != 1:
            raise store.Conflict('This candidate changed elsewhere. Refresh before saving.')
        changes = []
        if 'stage' in changed:
            changes.append('Stage changed: '+previous['stage']+' → '+values['stage']+'.')
        if 'role' in changed:
            changes.append('Role changed: '+previous['role']+' → '+values['role']+'.')
        if 'notes' in changed:
            changes.append('Profile notes updated:\n'+values['notes'] if values['notes'] else 'Profile notes cleared.')
        if 'next_step' in changed:
            changes.append('Next step updated: '+values['next_step'] if values['next_step'] else 'Next step cleared.')
        if not changes:
            changes.append('Candidate profile updated.')
        _note(con, candidate_id, '\n'.join(changes), values['channel'], stamp)
        return _load(con, candidate_id)


def _occurred_at(value):
    if value is None or value == '':
        return None
    value = _text(value, 'activity timestamp', 80, required=True)
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError()
        return parsed.astimezone(timezone.utc).isoformat(timespec='seconds')
    except (ValueError, OverflowError):
        raise ValueError('Use an ISO activity timestamp with its time zone.') from None


def add_activity(candidate_id, payload):
    candidate_id = _id(candidate_id)
    payload = _payload(payload)
    revision = _revision(payload)
    kind = _choice(payload.get('kind'), KINDS, 'activity kind')
    text = _text(payload.get('text'), 'activity text', 12000, required=True)
    occurred_at = _occurred_at(payload.get('occurred_at'))
    supplied_channel = _choice(payload['channel'], CHANNELS, 'channel') if 'channel' in payload else None
    key = _text(payload.get('idempotency_key', ''), 'idempotency key', 200) or None
    fingerprint = hashlib.sha256(json.dumps(dict(kind=kind, text=text, channel=supplied_channel, occurred_at=occurred_at), sort_keys=True).encode()).hexdigest()
    with store.connect() as con:
        _schema(con)
        con.execute('BEGIN IMMEDIATE')
        previous = _load(con, candidate_id, details=False)
        if not previous:
            raise LookupError('Candidate not found.')
        if key:
            duplicate = con.execute('SELECT request_fingerprint FROM crm_employee_activities WHERE candidate_id=? AND idempotency_key=?', (candidate_id, key)).fetchone()
            if duplicate:
                if duplicate['request_fingerprint'] != fingerprint:
                    raise store.Conflict('This activity key was already used for a different record. Refresh before saving.')
                return _load(con, candidate_id)
        if previous['revision'] != revision:
            raise store.Conflict('This candidate changed elsewhere. Refresh before recording activity.')
        stamp = store.now()
        channel = supplied_channel or previous['channel']
        con.execute('''INSERT INTO crm_employee_activities(candidate_id,kind,text,channel,occurred_at,created_at,idempotency_key,request_fingerprint)
            VALUES(?,?,?,?,?,?,?,?)''', (candidate_id, kind, text, channel, occurred_at or stamp, stamp, key, fingerprint))
        stage = previous['stage']
        if kind == 'outreach' and stage == 'Sourced':
            stage = 'Contacted'
        elif kind == 'reply' and stage in ('Sourced','Contacted'):
            stage = 'Replied'
        con.execute('UPDATE crm_employee_candidates SET stage=?,updated_at=?,revision=revision+1 WHERE id=? AND revision=?',
                    (stage, stamp, candidate_id, revision))
        return _load(con, candidate_id)


def save_template(role, payload):
    role = _choice(role, ROLES, 'role')
    payload = _payload(payload)
    text = _text(payload.get('text'), 'template text', 12000, required=True)
    with store.connect() as con:
        _schema(con)
        con.execute('BEGIN IMMEDIATE')
        con.execute('UPDATE crm_employee_templates SET text=?,updated_at=? WHERE role=?', (text, store.now(), role))
        return _templates(con)
