"""Small persistent warm-lead store, separate from legacy profile and booking data."""
import os
import sqlite3
import hashlib
from urllib.parse import urlparse
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

STATUSES = ['New', 'Contacted', 'Call booked', 'Follow-up', 'Won', 'Lost']
_LEADS_WITH_NOTE = '''SELECT l.*, n.id AS latest_note_id,n.text AS latest_note_text,
    n.author AS latest_note_author,n.created_at AS latest_note_created_at
    FROM crm_leads l LEFT JOIN crm_notes n ON n.id=(
        SELECT id FROM crm_notes WHERE lead_id=l.id ORDER BY id DESC LIMIT 1)'''


class Conflict(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


@contextmanager
def connect():
    root = Path(os.environ.get('BMT_DATA_DIR', '/var/data' if os.environ.get('RENDER') else Path(__file__).parent / 'data'))
    if os.environ.get('RENDER') and not os.path.ismount(root):
        raise RuntimeError('The CRM requires the existing persistent disk at BMT_DATA_DIR.')
    root.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(root / 'bmt_crm.sqlite3', timeout=20)
    # WAL lets readers and the booking/background writers share the CRM without
    # a pending commit blocking other readers for the old 20-second timeout.
    if con.execute('PRAGMA journal_mode').fetchone()[0].lower() != 'wal':
        con.execute('PRAGMA journal_mode=WAL')
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    con.executescript('''
        CREATE TABLE IF NOT EXISTS crm_leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company TEXT NOT NULL, contact TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '', email TEXT NOT NULL DEFAULT '',
            need TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'New',
            follow_up TEXT, call_date TEXT, call_time TEXT, call_zone TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            seen_at TEXT, seen_by TEXT, revision INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS crm_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL REFERENCES crm_leads(id),
            author TEXT NOT NULL, text TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS crm_notes_latest ON crm_notes(lead_id,id DESC);
    ''')
    columns = {r['name'] for r in con.execute('PRAGMA table_info(crm_leads)')}
    for name, definition in {
        'booking_mode': "TEXT NOT NULL DEFAULT 'zoom'", 'booking_phone': "TEXT NOT NULL DEFAULT ''",
        'booking_ad_preview': 'INTEGER NOT NULL DEFAULT 0',
        'booking_host_name': "TEXT NOT NULL DEFAULT 'Michael'", 'booking_project': "TEXT NOT NULL DEFAULT ''",
        'booking_area': "TEXT NOT NULL DEFAULT ''", 'booking_photo_id': 'TEXT',
        'zoom_url': "TEXT NOT NULL DEFAULT ''", 'booking_version': 'INTEGER NOT NULL DEFAULT 0',
        'call_start_utc': 'TEXT', 'confirmation_sent_at': 'TEXT', 'confirmed_at': 'TEXT',
        'reminder_sent_at': 'TEXT', 'booked_at': 'TEXT',
        'stage': "TEXT NOT NULL DEFAULT 'Prospect'", 'instagram': "TEXT NOT NULL DEFAULT ''",
        'location': "TEXT NOT NULL DEFAULT ''", 'contact_method': "TEXT NOT NULL DEFAULT ''",
        'contact_account': "TEXT NOT NULL DEFAULT ''", 'last_contacted_at': 'TEXT',
        'lead_timezone': "TEXT NOT NULL DEFAULT ''",
        'timezone_research_location': "TEXT NOT NULL DEFAULT ''",
        'business_hours': "TEXT NOT NULL DEFAULT '{}'",
        'website': "TEXT NOT NULL DEFAULT ''",
        'is_test': 'INTEGER NOT NULL DEFAULT 0',
        'prospect_tier': 'INTEGER NOT NULL DEFAULT 2',
        'meeting_followup_reason': "TEXT NOT NULL DEFAULT ''",
        'follow_up_completed_at': 'TEXT',
    }.items():
        if name not in columns:
            try:
                con.execute(f'ALTER TABLE crm_leads ADD COLUMN {name} {definition}')
            except sqlite3.OperationalError:
                if name not in {r['name'] for r in con.execute('PRAGMA table_info(crm_leads)')}:
                    raise
    if 'is_test' not in columns:
        # Identify only the two known fixtures; preserve their onboarding/booking data.
        con.execute("""UPDATE crm_leads SET is_test=1 WHERE
            (company='TEST — CRM Booking Email — Michael' AND lower(email)='michael@blackmountaintechnologies.ca') OR
            (company='TEST — Demo Concrete Contractor' AND lower(email)='demo@example.com')""")
    con.execute('''CREATE TABLE IF NOT EXISTS crm_outreach_events (
        event_key TEXT PRIMARY KEY, lead_id INTEGER NOT NULL REFERENCES crm_leads(id),
        method TEXT NOT NULL, account TEXT NOT NULL, sent_at TEXT NOT NULL, message TEXT NOT NULL
    )''')
    con.commit()
    try:
        with con:
            yield con
    finally:
        con.close()


def _lead_details(row):
    from crm_company_timezone import resolve
    lead=dict(row)
    lead['company_timezone']=resolve(lead)
    note={key:lead.pop('latest_note_'+key) for key in ('id','text','author','created_at')}
    lead['latest_note']=note if note['id'] is not None else None
    if lead['status']=='Won' and not lead['call_start_utc']:
        recovered=appointment_start(lead)
        if recovered:lead.update(call_start_utc=recovered,appointment_time_recovered=True)
    return lead


def list_leads(view=None):
    filters={
        'prospects': " AND (l.stage='Prospect' OR l.status IN ('Won','Lost')) AND l.status!='Call booked'",
        'customers': " AND l.status='Won'",
        'calendar': " AND l.status='Call booked' AND l.call_start_utc IS NOT NULL",
    }
    if view is not None and view not in filters:raise ValueError('Choose a CRM section.')
    with connect() as con:
        return [_lead_details(r) for r in con.execute(_LEADS_WITH_NOTE+" WHERE l.stage NOT IN ('Archived','Email research')"+filters.get(view,'')+" ORDER BY l.created_at DESC,l.id DESC")]



def get_lead(lead_id):
    with connect() as con:
        row=con.execute(_LEADS_WITH_NOTE+' WHERE l.id=?',(lead_id,)).fetchone()
        return _lead_details(row) if row else None


def instagram_url(value):
    value = (value or '').strip()
    if not value:
        return ''
    parsed = urlparse(value)
    parts = parsed.path.strip('/').split('/')
    if parsed.scheme != 'https' or parsed.netloc.lower() not in ('instagram.com', 'www.instagram.com') or len(parts) != 1 or not parts[0] or not all(c.isascii() and (c.isalnum() or c in '._') for c in parts[0]):
        raise ValueError('Use the Instagram profile link, starting with https://www.instagram.com/.')
    return 'https://www.instagram.com/' + parts[0].lower() + '/'


def contact_timestamp(value):
    """Accept an evidenced calendar date or an explicit timezone-aware timestamp."""
    if not value:
        return None
    if not isinstance(value, str):
        raise ValueError('Enter a valid contact date.')
    try:
        if len(value) == 10:
            from datetime import date
            return date.fromisoformat(value).isoformat()
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if stamp.tzinfo is None:
            raise ValueError('Include the contact time zone.')
        return stamp.astimezone(timezone.utc).isoformat(timespec='seconds')
    except (ValueError, TypeError):
        raise ValueError('Enter a valid contact date or a timestamp with its time zone.')


def valid_prospect_tier(value):
    if type(value) is not int or value not in (1, 2):
        raise ValueError('Choose Tier 1 or Tier 2 for this prospect.')
    return value


def add_lead(company, contact='', phone='', email='', need='', follow_up=None, *,
             instagram='', location='', stage='Prospect', contact_method='', contact_account='', last_contacted_at=None, is_test=False,
             prospect_tier=2):
    if type(is_test) is not bool:
        raise ValueError('Check the test-record flag.')
    is_test = is_test or company.strip().startswith('TEST — ')
    if not company.strip():
        raise ValueError('Enter the company name.')
    instagram = instagram_url(instagram)
    if not phone.strip() and not email.strip() and not instagram:
        raise ValueError('Add a phone number, email or Instagram profile.')
    if stage not in ('Outreach', 'Prospect', 'Cold'):
        raise ValueError('Choose Outreach or Active prospect.')
    last_contacted_at = contact_timestamp(last_contacted_at)
    prospect_tier = valid_prospect_tier(prospect_tier)
    stamp = now()
    with connect() as con:
        cursor = con.execute('''INSERT INTO crm_leads
            (company,contact,phone,email,need,follow_up,created_at,updated_at,instagram,location,stage,contact_method,contact_account,last_contacted_at,is_test,prospect_tier)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (company.strip(), contact.strip(), phone.strip(), email.strip(), need.strip(), follow_up, stamp, stamp,
             instagram,location.strip(),stage,contact_method.strip(),contact_account.strip(),last_contacted_at,int(is_test),prospect_tier))
        if stage == 'Cold':
            from crm_calling import ensure_manual_membership
            ensure_manual_membership(con, cursor.lastrowid)
        return cursor.lastrowid


def mark_seen(lead_id, author):
    with connect() as con:
        stamp = now()
        con.execute('''UPDATE crm_leads SET seen_at=?,seen_by=?,updated_at=?,revision=revision+1
                       WHERE id=? AND seen_at IS NULL''', (stamp, author, stamp, lead_id))


def notes_for(lead_id):
    with connect() as con:
        return [dict(r) for r in con.execute('SELECT * FROM crm_notes WHERE lead_id=? ORDER BY id DESC', (lead_id,))]


def appointment_start(lead):
    """Read a known appointment instant, including recoverable legacy records."""
    value=lead.get('call_start_utc')
    if value:
        try:
            instant=datetime.fromisoformat(value.replace('Z','+00:00'))
            if instant.tzinfo is not None:
                return instant.astimezone(timezone.utc).isoformat(timespec='seconds')
        except (ValueError,TypeError,AttributeError):
            pass
    if all(lead.get(k) for k in ('call_date','call_time','call_zone')):
        from crm_appointments import start_time
        try:return start_time(lead['call_date'],lead['call_time'],lead['call_zone'])
        except (ValueError,TypeError,AttributeError):pass
    return None


def update_lead(lead_id, revision, *, company, contact, phone, email, need, status,
                follow_up=None, call_date=None, call_time=None, call_zone=None, note='', author='Closer', zoom_url=None, booking_phone=None,
                instagram=None, location=None, stage=None, contact_method=None, contact_account=None, last_contacted_at=None,
                prospect_tier=None, _con=None, _connected_reschedule=None, _meeting_followup=False, _followup_complete=False):
    if not company.strip():
        raise ValueError('Company name is required.')
    if status not in STATUSES:
        raise ValueError('Choose a valid status.')
    if _con is None:
        with connect() as con:
            con.execute('BEGIN IMMEDIATE')
            return update_lead(lead_id, revision, company=company, contact=contact, phone=phone,
                email=email, need=need, status=status, follow_up=follow_up, call_date=call_date,
                call_time=call_time, call_zone=call_zone, note=note, author=author, zoom_url=zoom_url, booking_phone=booking_phone,
                instagram=instagram, location=location, stage=stage, contact_method=contact_method,
                contact_account=contact_account, last_contacted_at=last_contacted_at,
                prospect_tier=prospect_tier, _con=con, _connected_reschedule=_connected_reschedule,
                _meeting_followup=_meeting_followup, _followup_complete=_followup_complete)
    con = _con
    previous = con.execute('SELECT * FROM crm_leads WHERE id=?', (lead_id,)).fetchone()
    if not previous or previous['revision'] != revision:
        raise Conflict('This lead changed in another session. Refresh the list before saving again.')
    prospect_tier = previous['prospect_tier'] if prospect_tier is None else valid_prospect_tier(prospect_tier)
    # Generic edits must retain an existing appointment and its delivery history.
    # Closing a sale changes pipeline state, not the appointment that happened.
    if status != 'Call booked' and previous['call_start_utc']:
        call_date, call_time, call_zone = (previous[k] for k in ('call_date','call_time','call_zone'))
        zoom_url = previous['zoom_url']
    else:
        call_date = previous['call_date'] if call_date is None else call_date
        call_time = previous['call_time'] if call_time is None else call_time
        call_zone = previous['call_zone'] if call_zone is None else call_zone
        if not call_date and not call_time:
            # Appointment-only controls must not invent a company time zone.
            call_zone = previous['call_zone']
    if status == 'Call booked' and not call_date:
        raise ValueError('Add the date for the booked call.')
    from crm_booking import schema as booking_schema, correction_schema, reschedule_schema
    booking_schema(con); correction_schema(con); reschedule_schema(con)
    pending = con.execute("SELECT job_id FROM crm_booking_reschedules WHERE lead_id=? AND state!='complete'", (lead_id,)).fetchone()
    if pending and _connected_reschedule != pending['job_id']:
        raise ValueError('Finish saving the pending meeting reschedule before editing this lead.')
    if con.execute("SELECT 1 FROM crm_booking_corrections WHERE lead_id=? AND state!='complete'",(lead_id,)).fetchone():
        raise ValueError('Finish the pending booking email correction before editing this lead.')
    booking = con.execute("SELECT * FROM crm_booking_jobs WHERE lead_id=? AND state!='abandoned' ORDER BY updated_at DESC LIMIT 1",(lead_id,)).fetchone()
    if booking:
        if booking['state'] != 'complete' or (booking['busy'] and _connected_reschedule != booking['id']):
            raise ValueError('Finish or review the booking in Calling before editing this lead.')
        schedule_changed = any(previous[k] != v for k,v in [('call_date',call_date),('call_time',call_time),('call_zone',call_zone)]) or (booking_phone is not None and booking_phone != previous['booking_phone'])
        returning = _meeting_followup and previous['status']=='Call booked' and status=='Follow-up'
        rebooking = (_connected_reschedule==booking['id'] and previous['status'] in ('Follow-up','Contacted')
                     and previous['meeting_followup_reason'] in ('reschedule_pending','no_show') and status=='Call booked')
        completing = (_followup_complete and previous['stage']=='Prospect' and previous['status']=='Follow-up'
                      and previous['meeting_followup_reason'] in ('reschedule_pending','no_show') and status=='Contacted')
        if (status != previous['status'] and status not in ('Won','Lost') and not returning and not rebooking and not completing) or email.strip()!=previous['email'] or (zoom_url is not None and zoom_url.strip()!=previous['zoom_url']):
            raise ValueError('Use Edit email / resend confirmation to correct the recipient. Keep the connected meeting link and booking status unchanged.')
        if schedule_changed and _connected_reschedule != booking['id']:
            raise ValueError('Save the appointment in the CRM Calendar to update its date and time.')
    instagram = previous['instagram'] if instagram is None else instagram_url(instagram)
    stage = previous['stage'] if stage is None else stage
    if status in ('Call booked', 'Won'):
        stage = 'Prospect'
    if stage not in ('Outreach', 'Prospect', 'Cold'):
        raise ValueError('Choose Outreach or Active prospect.')
    if not phone.strip() and not email.strip() and not instagram:
        raise ValueError('Add a phone number, email or Instagram profile.')
    zoom_url = previous['zoom_url'] if zoom_url is None else zoom_url.strip()
    from crm_appointments import start_time, valid_zoom
    valid_zoom(zoom_url)
    booking_mode = previous['booking_mode']
    callback = previous['booking_phone']
    if status == 'Call booked' and previous['status'] != 'Call booked' and not booking and not zoom_url:
        booking_mode = 'phone'
    if status == 'Call booked' and booking_mode == 'phone':
        from crm_booking import callback_number
        callback = callback_number(booking_phone if booking_phone is not None else callback or phone, allow_local=not bool(booking))
    con.execute('UPDATE crm_leads SET booking_mode=?,booking_phone=? WHERE id=?',(booking_mode,callback,lead_id))
    start = start_time(call_date, call_time, call_zone) if status == 'Call booked' and call_time else previous['call_start_utc']
    if start and status == 'Call booked':
        instant = datetime.fromisoformat(start)
        from datetime import timedelta
        from crm_booking import check_reserved_slots
        check_reserved_slots(con, {'start':start,'end':(instant+timedelta(minutes=30)).isoformat(timespec='seconds')}, lead_id)
        if previous['status']!='Call booked' and previous['meeting_followup_reason'] and instant<=datetime.now(timezone.utc):
            raise ValueError('Choose a future date and time to rebook this prospect.')
        for other in con.execute("SELECT call_start_utc FROM crm_leads WHERE id != ? AND status='Call booked' AND call_start_utc IS NOT NULL",(lead_id,)):
            if abs((datetime.fromisoformat(other['call_start_utc'])-instant).total_seconds()) < 1800:
                raise ValueError('Another appointment already occupies that 30-minute slot. Choose a different time.')
    booking_changed = status == 'Call booked' and (any(previous[k] != v for k, v in [
        ('call_date',call_date),('call_time',call_time),('call_zone',call_zone),('zoom_url',zoom_url),('email',email.strip()),('booking_phone',callback)
    ]) or previous['status'] != 'Call booked')
    result = con.execute('''UPDATE crm_leads SET company=?,contact=?,phone=?,email=?,need=?,status=?,
        follow_up=?,call_date=?,call_time=?,call_zone=?,updated_at=?,revision=revision+1
        WHERE id=? AND revision=?''',
        (company.strip(),contact.strip(),phone.strip(),email.strip(),need.strip(),status,
         follow_up,call_date,call_time,call_zone,now(),lead_id,revision))
    if result.rowcount != 1:
        raise Conflict('This lead changed in another session. Refresh the list before saving again.')
    con.execute('UPDATE crm_leads SET zoom_url=?,call_start_utc=? WHERE id=?', (zoom_url,start,lead_id))
    con.execute('UPDATE crm_leads SET prospect_tier=? WHERE id=?',(prospect_tier,lead_id))
    if status=='Call booked':
        con.execute("UPDATE crm_leads SET meeting_followup_reason='' WHERE id=?",(lead_id,))
    con.execute('UPDATE crm_leads SET instagram=?,location=?,stage=?,contact_method=?,contact_account=? WHERE id=?',
                (instagram,previous['location'] if location is None else location.strip(),stage,
                 previous['contact_method'] if contact_method is None else contact_method.strip(),
                 previous['contact_account'] if contact_account is None else contact_account.strip(),lead_id))
    if stage == 'Cold':
        from crm_calling import ensure_manual_membership
        ensure_manual_membership(con, lead_id)
    if last_contacted_at is not None:
        con.execute('UPDATE crm_leads SET last_contacted_at=? WHERE id=?',
                    (contact_timestamp(last_contacted_at), lead_id))
    if booking_changed:
        con.execute('''UPDATE crm_leads SET booking_version=booking_version+1,
            confirmation_sent_at=NULL,confirmed_at=NULL,reminder_sent_at=NULL,booked_at=COALESCE(booked_at,?) WHERE id=?''', (now() if start else None,lead_id))
    if status == 'Call booked' and start:
        from crm_stats import record_booking
        record_booking(con, lead_id, previous['booked_at'] or now())
    if note.strip():
        con.execute('INSERT INTO crm_notes (lead_id,author,text,created_at) VALUES (?,?,?,?)',
                    (lead_id,author,note.strip(),now()))


def complete_followup(lead_id, revision):
    """Clear an active prospect's next-step reminder without inventing contact history."""
    if type(revision) is not int:
        raise ValueError('Refresh this prospect before completing the follow-up.')
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone()
        if not row:raise LookupError('Prospect not found.')
        lead=dict(row)
        if lead['revision']!=revision:raise Conflict('This prospect changed. Refresh before completing the follow-up.')
        if lead['stage']!='Prospect' or lead['is_test'] or lead['status'] in ('Won','Lost','Call booked'):
            raise ValueError('Choose an active prospect with no booked meeting to complete its follow-up.')
        status='Contacted' if lead['status']=='Follow-up' else lead['status']
        update_lead(lead_id,revision,company=lead['company'],contact=lead['contact'],phone=lead['phone'],
            email=lead['email'],need=lead['need'],status=status,follow_up=None,
            _con=con,_followup_complete=True)
        con.execute('UPDATE crm_leads SET follow_up_completed_at=? WHERE id=?',(now(),lead_id))
        return _lead_details(con.execute(_LEADS_WITH_NOTE+' WHERE l.id=?',(lead_id,)).fetchone())


def meeting_followup(lead_id, revision, reason, prospect_tier, follow_up=None):
    """Return a booked lead to the warm pipeline without deleting its meeting history."""
    from datetime import date
    if type(revision) is not int:
        raise ValueError('Refresh this meeting before moving it.')
    if reason not in ('reschedule_pending', 'no_show'):
        raise ValueError('Choose Reschedule requested or No-show.')
    prospect_tier = valid_prospect_tier(prospect_tier)
    if follow_up not in (None,''):
        if not isinstance(follow_up,str):
            raise ValueError('Enter a valid follow-up date.')
        follow_up = date.fromisoformat(follow_up).isoformat()
    from crm_booking import schema, ensure_schedule_ready, correction_schema
    from crm_appointments import messages_table
    with connect() as con:
        schema(con);correction_schema(con);messages_table(con)
        con.execute('BEGIN IMMEDIATE')
        lead=con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone()
        if not lead or lead['revision']!=revision:
            raise Conflict('This meeting changed. Refresh it before moving it.')
        if lead['status']!='Call booked':
            raise ValueError('This lead is no longer in Booked. Refresh the list.')
        ensure_schedule_ready(con,lead_id)
        if con.execute("SELECT 1 FROM crm_appointment_messages WHERE lead_id=? AND state='sending'",(lead_id,)).fetchone():
            raise ValueError('A meeting email is still sending. Wait for it to finish before moving this lead.')
        label='Reschedule requested; awaiting a new time' if reason=='reschedule_pending' else 'No-show; follow-up needed'
        note=f'Moved from Booked to Active prospects — Tier {prospect_tier}. {label}. Previous meeting: {lead["call_date"]} {lead["call_time"]} {lead["call_zone"]}. Previous appointment details retained.'
        if follow_up:note+=' Follow up on '+follow_up+'.'
        update_lead(lead_id,revision,company=lead['company'],contact=lead['contact'],phone=lead['phone'],
            email=lead['email'],need=lead['need'],status='Follow-up',stage='Prospect',
            follow_up=follow_up or None,prospect_tier=prospect_tier,note=note,author='Michael',
            _con=con,_meeting_followup=True)
        con.execute('UPDATE crm_leads SET meeting_followup_reason=? WHERE id=?',(reason,lead_id))
        return dict(con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone())


def counts(leads, today):
    active = [r for r in leads if r['status'] not in ('Won','Lost') and r.get('stage', 'Prospect') not in ('Outreach','Email research')]
    return {
        'new': sum(not r['seen_at'] for r in active),
        'due': sum(r['status']!='Call booked' and (r['status']=='Follow-up' or bool(r['follow_up'])) for r in active),
        'booked': sum(r['status'] == 'Call booked' for r in active),
    }


def import_instagram_contacts(records):
    """Record confirmed sends only. Retry-safe and does not send any messages."""
    if not isinstance(records, list) or not 1 <= len(records) <= 100:
        raise ValueError('Import between 1 and 100 confirmed sends.')
    clean = []
    for record in records:
        if not isinstance(record, dict):
            raise ValueError('Invalid contact record.')
        fields = ['company', 'instagram', 'sender', 'confirmed_utc', 'message', 'location', 'focus']
        if any(not isinstance(record.get(k, ''), str) or len(record.get(k, '')) > 10000 for k in fields):
            raise ValueError('Invalid contact details.')
        if record.get('status') != 'sent' or not all(record.get(k, '').strip() for k in fields[:5]):
            raise ValueError('Only confirmed sends with company, profile, sender, date and message can be imported.')
        url = instagram_url(record['instagram'])
        stamp = datetime.fromisoformat(record['confirmed_utc'].replace('Z', '+00:00'))
        if stamp.tzinfo is None:
            raise ValueError('Contact time must include the time zone.')
        sent_at = stamp.astimezone(timezone.utc).isoformat()
        key = hashlib.sha256((url+'\n'+sent_at+'\n'+record['message']).encode()).hexdigest()
        clean.append((record,url,sent_at,key))
    imported = skipped = created = 0
    ids = []
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        for record,url,sent_at,key in clean:
            event = con.execute('SELECT lead_id FROM crm_outreach_events WHERE event_key=?',(key,)).fetchone()
            if event:
                skipped += 1
                ids.append(event['lead_id'])
                continue
            existing = con.execute('SELECT * FROM crm_leads WHERE instagram=?',(url,)).fetchone()
            if existing:
                lead_id = existing['id']
            else:
                cursor = con.execute('''INSERT INTO crm_leads
                    (company,instagram,location,need,status,stage,contact_method,contact_account,
                     last_contacted_at,created_at,updated_at)
                    VALUES (?,?,?,?,'Contacted','Outreach','Instagram DM',?,?,?,?)''',
                    (record['company'].strip(),url,record.get('location',''),
                     'Outreach focus: '+record.get('focus','Website and social media'),
                     record['sender'],sent_at,now(),now()))
                lead_id = cursor.lastrowid
                created += 1
            con.execute('INSERT INTO crm_outreach_events VALUES (?,?,?,?,?,?)',
                        (key,lead_id,'Instagram DM',record['sender'],sent_at,record['message']))
            note = 'Instagram DM sent from @'+record['sender']+'\n'+sent_at+'\n'+url+'\n\n'+record['message']
            if record.get('automatic_reply'):
                note += '\n\nAutomatic office-hours reply received. No buying interest confirmed.'
            con.execute('INSERT INTO crm_notes (lead_id,author,text,created_at) VALUES (?,?,?,?)',
                        (lead_id,'Michael',note,sent_at))
            if not existing or not existing['last_contacted_at'] or sent_at > existing['last_contacted_at']:
                con.execute('UPDATE crm_leads SET last_contacted_at=?,contact_method=?,contact_account=?,updated_at=?,revision=revision+1 WHERE id=?',
                            (sent_at,'Instagram DM',record['sender'],now(),lead_id))
            ids.append(lead_id)
            imported += 1
    return dict(imported=imported,created=created,skipped=skipped,lead_ids=ids)
