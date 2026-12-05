"""Appointment times, confirmation emails and a persistent reminder queue."""
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from urllib.parse import urlparse
import crm_store as store

ZONES = {'Eastern':'America/New_York','Central':'America/Chicago','Mountain':'America/Denver',
         'Pacific (US)':'America/Los_Angeles','Arizona':'America/Phoenix'}

def start_time(day, clock, zone):
    if not day or not clock:
        raise ValueError('Add a date and time for the appointment.')
    local = None
    for fmt in ['%Y-%m-%d %H:%M','%Y-%m-%d %I:%M %p','%Y-%m-%d %I %p']:
        try:
            local = datetime.strptime(day+' '+clock.strip().upper(), fmt)
            break
        except ValueError:
            pass
    if local is None:
        raise ValueError('Enter a valid appointment time.')
    if zone != 'Vancouver' and zone not in ZONES:
        raise ValueError('Choose the customer’s time zone.')
    tz = timezone(timedelta(hours=-7)) if zone == 'Vancouver' else ZoneInfo(ZONES[zone])
    aware = local.replace(tzinfo=tz)
    utc = aware.astimezone(timezone.utc)
    if utc.astimezone(tz).replace(tzinfo=None) != local:
        raise ValueError('That time falls in a daylight-saving clock change. Choose another time.')
    return utc.isoformat(timespec='seconds')

def valid_zoom(url):
    if url:
        parsed = urlparse(url)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or any(c.isspace() for c in url):
            raise ValueError('Use the full Zoom link, starting with https://.')

def preview(lead, kind='confirmation'):
    if lead['status'] != 'Call booked' or not lead['call_start_utc']:
        raise ValueError('Save the appointment date, time and customer time zone first.')
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',lead['email']):
        raise ValueError('Add the customer’s email before sending.')
    if not lead['zoom_url']:
        raise ValueError('Add the Zoom link before sending.')
    valid_zoom(lead['zoom_url'])
    zone = lead['call_zone']
    tz = timezone(timedelta(hours=-7)) if zone == 'Vancouver' else ZoneInfo(ZONES[zone])
    when = datetime.fromisoformat(lead['call_start_utc']).astimezone(tz)
    stamp = when.strftime('%A, %B %-d, %Y at %-I:%M %p') + ' (' + zone + ' time)'
    reminder = kind == 'reminder'
    subject = ('Reminder: ' if reminder else '') + 'Your Zoom call with Black Mountain Technologies'
    body = (f"Hey {lead['contact'] or 'there'},\n\n" +
            f"Our Zoom call is booked for {stamp}.\n\n" +
            "Click this link at the time of the meeting to be taken to our Zoom call:\n" +
            f"{lead['zoom_url']}\n\n" +
            'In the meeting, we’re gonna go over how we can generate more qualified leads for your company using targeted advertising. '
            'With our contracting company alone, we’ve generated nearly a million dollars in quoted jobs in just the last year using solely targeted advertising.\n\n'
            'Looking forward to seeing you at the meeting.\n\nMichael\nBlack Mountain Technologies\nhttps://blackmountaintech.ca')
    return dict(to=lead['email'],subject=subject,body=body)

def messages_table(con):
    con.execute('''CREATE TABLE IF NOT EXISTS crm_appointment_messages (
        lead_id INTEGER NOT NULL, booking_version INTEGER NOT NULL, kind TEXT NOT NULL,
        state TEXT NOT NULL, error TEXT, updated_at TEXT NOT NULL,
        PRIMARY KEY(lead_id,booking_version,kind))''')

def send(lead_id, version, kind='confirmation', sender=None, retry=False, reviewed_sent_mail=False):
    # Claim once before contacting SMTP. An interrupted send is never automatically retried.
    with store.connect() as con:
        messages_table(con)
        con.execute('BEGIN IMMEDIATE')
        lead = con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone()
        if not lead or lead['booking_version'] != version:
            raise store.Conflict('This appointment changed. Reopen it before sending.')
        from crm_booking import ensure_schedule_ready
        ensure_schedule_ready(con,lead_id)
        if datetime.fromisoformat(lead['call_start_utc'] or '2000-01-01T00:00:00+00:00') <= datetime.now(timezone.utc):
            raise ValueError('Choose a future appointment time before sending.')
        from crm_booking import correction_schema
        correction_schema(con)
        pending=con.execute('SELECT calendar_done FROM crm_booking_corrections WHERE lead_id=? AND version=?',(lead_id,version)).fetchone()
        if pending and not pending['calendar_done']:
            raise ValueError('Finish updating the calendar invitation before sending this email.')
        message = preview(dict(lead),kind)
        existing = con.execute('SELECT state FROM crm_appointment_messages WHERE lead_id=? AND booking_version=? AND kind=?',(lead_id,version,kind)).fetchone()
        if existing and not (existing['state'] == 'failed' and retry and reviewed_sent_mail is True):
            raise ValueError('This email was already sent or attempted. Check Sent mail and confirm it was not delivered before retrying.')
        if existing:
            claim = con.execute("UPDATE crm_appointment_messages SET state='sending',error=NULL,updated_at=? WHERE lead_id=? AND booking_version=? AND kind=? AND state='failed'",(store.now(),lead_id,version,kind))
        else:
            claim = con.execute('INSERT OR IGNORE INTO crm_appointment_messages VALUES(?,?,?,\'sending\',NULL,?)',(lead_id,version,kind,store.now()))
        if claim.rowcount != 1:
            raise ValueError('This email is already being sent.')
    if sender is None:
        from tools.email_sender import send_email
        sender = send_email
    try:
        result = sender(message['to'],message['subject'],message['body'])
    except Exception:
        result = {'ok':False}
    with store.connect() as con:
        messages_table(con)
        con.execute('UPDATE crm_appointment_messages SET state=?,error=?,updated_at=? WHERE lead_id=? AND booking_version=? AND kind=?',
                    ('sent' if result.get('ok') else 'failed',None if result.get('ok') else 'Email delivery failed. Check the sender settings.',store.now(),lead_id,version,kind))
        if result.get('ok'):
            column = 'confirmation_sent_at' if kind == 'confirmation' else 'reminder_sent_at'
            con.execute(f'UPDATE crm_leads SET {column}=? WHERE id=? AND booking_version=?',(store.now(),lead_id,version))
            if kind=='confirmation':
                con.execute("UPDATE crm_booking_corrections SET state='complete',busy=0 WHERE lead_id=? AND version=? AND calendar_done=1",(lead_id,version))
    if not result.get('ok'):
        raise ValueError('Email delivery failed. Your appointment is saved. Check the sender settings before retrying.')
    return {'ok':True}


def review_delivery(lead_id, version, kind, delivered, proof, *, _con=None):
    """Record an operator's delivery check without sending another email."""
    if kind not in ('confirmation','reminder') or type(delivered) is not bool:
        raise ValueError('Choose the email and its verified delivery result.')
    if not isinstance(proof,str) or not 10 <= len(proof.strip()) <= 2000:
        raise ValueError('Describe what you checked in Sent mail (10–2,000 characters).')
    if _con is None:
        with store.connect() as con:
            messages_table(con);con.execute('BEGIN IMMEDIATE')
            return review_delivery(lead_id,version,kind,delivered,proof,_con=con)
    con=_con
    messages_table(con)
    lead=con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone()
    if not lead or lead['booking_version']!=version:
        raise store.Conflict('This appointment changed. Reopen it before reviewing delivery.')
    message=con.execute('SELECT * FROM crm_appointment_messages WHERE lead_id=? AND booking_version=? AND kind=?',(lead_id,version,kind)).fetchone()
    if not message or message['state'] not in ('failed','sending'):
        raise ValueError('Choose an unresolved email attempt.')
    if message['state']=='sending' and datetime.fromisoformat(message['updated_at'])>datetime.now(timezone.utc)-timedelta(minutes=5):
        raise ValueError('This email may still be sending. Wait five minutes before reviewing an interrupted attempt.')
    stamp=store.now();state='sent' if delivered else 'failed'
    con.execute('UPDATE crm_appointment_messages SET state=?,error=?,updated_at=? WHERE lead_id=? AND booking_version=? AND kind=?',
                (state,None if delivered else 'Operator checked Sent mail: not delivered.',stamp,lead_id,version,kind))
    column='confirmation_sent_at' if kind=='confirmation' else 'reminder_sent_at'
    con.execute(f'UPDATE crm_leads SET {column}=? WHERE id=? AND booking_version=?',
                (message['updated_at'] if delivered else None,lead_id,version))
    con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',
                (lead_id,'Michael',kind.capitalize()+' delivery reviewed: '+('delivered. ' if delivered else 'not delivered. ')+proof.strip(),stamp))
    if delivered and kind=='confirmation' and con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='crm_booking_corrections'").fetchone():
        con.execute("UPDATE crm_booking_corrections SET state='complete',busy=0 WHERE lead_id=? AND version=? AND calendar_done=1",(lead_id,version))
    return {'ok':True,'delivered':delivered}

def run_reminders(sender=None, now=None):
    now = now or datetime.now(timezone.utc)
    for lead in store.list_leads():
        if lead['status'] != 'Call booked' or not lead['call_start_utc'] or not lead['confirmation_sent_at'] or lead['reminder_sent_at']:
            continue
        start = datetime.fromisoformat(lead['call_start_utc'])
        due = start-timedelta(hours=24)
        # If booked inside 24 hours, the confirmation already contains the link.
        if due <= now < start and datetime.fromisoformat(lead['confirmation_sent_at']) <= due:
            try:
                send(lead['id'],lead['booking_version'],'reminder',sender)
            except (ValueError,store.Conflict):
                pass
