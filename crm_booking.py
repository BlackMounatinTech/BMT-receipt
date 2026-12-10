"""Durable phone and Zoom appointments, calendar invitations and confirmations."""
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
import requests
import crm_store as store
from crm_appointments import start_time


class ProviderError(ValueError):
    def __init__(self, message, uncertain=False):
        super().__init__(message)
        self.uncertain = uncertain


def hosts():
    try:
        default = [{'id':'michael','name':'Michael','email':'michael@blackmountaintechnologies.ca',
                    'zoom_user':'michael@blackmountaintechnologies.ca','calendar_id':'michael@blackmountaintechnologies.ca'}]
        configured = json.loads(os.environ.get('BMT_BOOKING_HOSTS',json.dumps(default)))
        if not isinstance(configured,list): raise ValueError()
        result = []
        for h in configured:
            if not all(isinstance(h.get(k),str) and h[k].strip() for k in ('id','name','email','calendar_id')):
                raise ValueError()
            result.append({**{k:h[k].strip() for k in ('id','name','email','calendar_id')},
                           'zoom_user':str(h.get('zoom_user') or h['email']).strip()})
        if len({h['id'] for h in result}) != len(result): raise ValueError()
        return result
    except (ValueError,TypeError,AttributeError):
        return []


def connection_status():
    from tools.email_sender import is_configured, _smtp_user
    zoom = all(os.environ.get(k) for k in ('ZOOM_ACCOUNT_ID','ZOOM_CLIENT_ID','ZOOM_CLIENT_SECRET'))
    google = all(os.environ.get(k) for k in ('GOOGLE_CALENDAR_CLIENT_ID','GOOGLE_CALENDAR_CLIENT_SECRET','GOOGLE_CALENDAR_REFRESH_TOKEN'))
    email = is_configured()
    configured_hosts = hosts()
    return dict(zoom=zoom,google=google,email=email,sender=_smtp_user(),hosts=configured_hosts,
                ready=bool(google and email and configured_hosts),zoom_ready=bool(zoom and google and email and configured_hosts))


def schema(con):
    con.execute('''CREATE TABLE IF NOT EXISTS crm_booking_jobs (
      id TEXT PRIMARY KEY, lead_id INTEGER NOT NULL REFERENCES crm_leads(id),
      payload TEXT NOT NULL, state TEXT NOT NULL, busy INTEGER NOT NULL DEFAULT 0,
      zoom_id TEXT, zoom_url TEXT, event_id TEXT, event_url TEXT, error TEXT,
      updated_at TEXT NOT NULL)''')


def get_job(job_id):
    with store.connect() as con:
        schema(con)
        row = con.execute('SELECT * FROM crm_booking_jobs WHERE id=?',(job_id,)).fetchone()
        if not row: raise ValueError('Booking not found.')
        return dict(row)


def save_job(job_id, **fields):
    with store.connect() as con:
        schema(con)
        con.execute('UPDATE crm_booking_jobs SET '+','.join(k+'=?' for k in fields)+',updated_at=? WHERE id=?',
                    (*fields.values(),store.now(),job_id))


def public_job(job, con=None):
    if con is None:
        with store.connect() as shared:
            return public_job(job,shared)
    details = json.loads(job['payload'])
    lead=con.execute('SELECT booking_version FROM crm_leads WHERE id=?',(job['lead_id'],)).fetchone()
    calendar_recoverable = ((details.get('booking_mode') == 'phone' or bool(job['zoom_id'])) and job['state'] in ('creating_calendar','calendar_created')
                            and datetime.fromisoformat(job['updated_at']) <= datetime.now(timezone.utc)-timedelta(minutes=5))
    return {**{k:job[k] for k in ('id','lead_id','state','zoom_url','event_id','event_url','error','busy')},
            'can_resume_calendar':calendar_recoverable,
            'start':details['start'],'host':details['host']['name'],'date':details.get('date'),'time':details.get('time'),
            'zone':details.get('zone'),'booking_mode':details.get('booking_mode','zoom'),'phone':details.get('phone',''),
            'booking_version':lead['booking_version'] if lead else None,
            'confirmation_review_required':job['state']=='confirmation_failed',
            'can_review_confirmation':job['state']=='confirmation_failed' or (job['state']=='sending_confirmation' and datetime.fromisoformat(job['updated_at'])<=datetime.now(timezone.utc)-timedelta(minutes=5))}


def request_json(method, url, *, mutation=False, **kwargs):
    try:
        response = requests.request(method,url,timeout=25,**kwargs)
    except requests.RequestException:
        raise ProviderError('Provider connection interrupted. '+('Check the provider before trying again.' if mutation else 'Try again.'),uncertain=mutation)
    if response.status_code >= 400:
        raise ProviderError('Provider rejected the request. Check account permissions and connection settings.',
                            uncertain=mutation and response.status_code >= 500)
    try:
        return response.json()
    except ValueError:
        raise ProviderError('Provider returned an unreadable response. Check the provider before trying again.',uncertain=mutation)


class Providers:
    def __init__(self):
        self.google_token = None

    def google_headers(self):
        if not self.google_token:
            result = request_json('POST','https://oauth2.googleapis.com/token',data={
                'grant_type':'refresh_token','client_id':os.environ.get('GOOGLE_CALENDAR_CLIENT_ID'),
                'client_secret':os.environ.get('GOOGLE_CALENDAR_CLIENT_SECRET'),
                'refresh_token':os.environ.get('GOOGLE_CALENDAR_REFRESH_TOKEN')})
            self.google_token = result['access_token']
        return {'Authorization':'Bearer '+self.google_token}

    def free(self, details):
        calendar_id = details['host']['calendar_id']
        result = request_json('POST','https://www.googleapis.com/calendar/v3/freeBusy',
            headers=self.google_headers(),json={'timeMin':details['start'],'timeMax':details['end'],
                                              'items':[{'id':calendar_id}]})
        calendar = result.get('calendars',{}).get(calendar_id,{})
        if 'busy' not in calendar or calendar.get('errors'):
            raise ProviderError('Cannot read the closer’s calendar. Check calendar access.')
        if calendar['busy']:
            raise ValueError('The closer is busy at that time. Choose a different slot.')

    def zoom(self, details):
        token = request_json('POST','https://zoom.us/oauth/token',
            auth=(os.environ.get('ZOOM_CLIENT_ID'),os.environ.get('ZOOM_CLIENT_SECRET')),
            data={'grant_type':'account_credentials','account_id':os.environ.get('ZOOM_ACCOUNT_ID')})
        result = request_json('POST','https://api.zoom.us/v2/users/'+quote(details['host']['zoom_user'],safe='')+'/meetings',
            mutation=True,headers={'Authorization':'Bearer '+token['access_token']},json={
                'topic':'Black Mountain Technologies call — '+details['company'],'type':2,
                'start_time':details['start'],'duration':details.get('duration',30),'timezone':'UTC',
                'settings':{'waiting_room':True,'join_before_host':False,'use_pmi':False}})
        if not result.get('id') or not result.get('join_url'):
            raise ProviderError('Zoom did not return meeting details. Check Zoom before retrying.',uncertain=True)
        return str(result['id']), result['join_url']

    @staticmethod
    def event_contact(details, zoom_url):
        if details.get('booking_mode') == 'phone':
            location = 'Phone call to '+details['phone']
            instruction = f"{details['host']['name']} will call {details['contact']} at {details['phone']}."
        else:
            location = zoom_url
            instruction = 'Join Zoom: '+zoom_url
        return {'location':location,
                'description':details['description']+'\n\n'+instruction+'\n\nTo reschedule, reply to the invitation.'}

    def calendar(self, details, job_id, zoom_url):
        event_id = 'bmt'+job_id  # Google event IDs accept base32hex characters.
        url = 'https://www.googleapis.com/calendar/v3/calendars/'+quote(details['host']['calendar_id'],safe='')+'/events'
        # Recover an insert whose response was lost without creating a duplicate invitation.
        try:
            response = requests.get(url+'/'+event_id,headers=self.google_headers(),timeout=25)
        except requests.RequestException:
            raise ProviderError('Calendar connection interrupted. Try again.')
        if response.status_code == 200:
            event = response.json()
            if event.get('status')=='cancelled':
                raise ValueError('This calendar invitation was canceled. Review the booking before continuing.')
        elif response.status_code == 404:
            if datetime.fromisoformat(details['start'])<=datetime.now(timezone.utc):
                raise ValueError('This appointment time has passed. Review the booking before creating an invitation.')
            # The host may have become busy since Zoom was created. Existing
            # deterministic events are recovered above without conflicting with themselves.
            self.free(details)
            mode = details.get('booking_mode')
            title = {'phone':'phone call','zoom':'Zoom meeting'}.get(mode, 'call')
            event = request_json('POST',url,mutation=True,headers=self.google_headers(),params={
                'sendUpdates':'none' if details.get('silent_invite') else 'all', **({'conferenceDataVersion':1} if mode else {})},json={
                'id':event_id,'summary':f"Black Mountain Technologies {title} — {details['company']}",
                **({'conferenceData':None} if mode else {}),
                **self.event_contact(details,zoom_url),'start':{'dateTime':details['start']},'end':{'dateTime':details['end']},
                'attendees':[{'email':details['email']},{'email':details['host']['email']}],
                'guestsCanModify':False,'reminders':{'useDefault':True}})
        else:
            raise ProviderError('Cannot access the closer’s calendar. Check the Google connection.')
        return event_id,event.get('htmlLink','')


    def move_calendar_event(self, details, event_id, zoom_url):
        """Move the original invitation; an interrupted PATCH can be recovered by GET."""
        base = 'https://www.googleapis.com/calendar/v3/calendars/'+quote(details['host']['calendar_id'],safe='')+'/events'
        url = base+'/'+quote(event_id,safe='')
        headers = self.google_headers()
        event = request_json('GET',url,headers=headers)
        if event.get('status') == 'cancelled':
            raise ValueError('The original invitation was canceled. Check the calendar.')
        def instant(value):
            return datetime.fromisoformat(value.replace('Z','+00:00'))
        contact_fields = self.event_contact(details,zoom_url)
        same_time = all(event.get(key,{}).get('dateTime') and instant(event[key]['dateTime']) == instant(details[key]) for key in ('start','end'))
        if same_time and all(event.get(key)==value for key,value in contact_fields.items()):
            return
        # The original event may overlap its new time. Ignore only that event.
        params = {'timeMin':details['start'],'timeMax':details['end'],'singleEvents':'true'}
        while not same_time:
            events = request_json('GET',base,headers=headers,params=params)
            if any(item['id'] != event_id and item.get('status') != 'cancelled'
                   and item.get('transparency') != 'transparent' for item in events['items']):
                raise ValueError('The closer is busy at that time. Choose a different slot.')
            if not events.get('nextPageToken'):
                break
            params['pageToken'] = events['nextPageToken']
        request_json('PATCH',url,mutation=True,headers={**headers,**({'If-Match':event['etag']} if event.get('etag') else {})},
                     params={'sendUpdates':'all'},json={**contact_fields,**{key:{'dateTime':details[key]} for key in ('start','end')}})

    def correct_attendee(self, details, event_id, old_email, email):
        if not event_id: raise ValueError('The calendar invitation is missing. Review the booking first.')
        url='https://www.googleapis.com/calendar/v3/calendars/'+quote(details['host']['calendar_id'],safe='')+'/events/'+quote(event_id,safe='')
        event=request_json('GET',url,headers=self.google_headers())
        if event.get('status')=='cancelled': raise ValueError('This calendar invitation was canceled.')
        attendees=event.get('attendees',[])
        if any(a.get('email','').lower()==email.lower() for a in attendees) and not any(a.get('email','').lower()==old_email.lower() for a in attendees if old_email.lower()!=email.lower()):
            return
        updated=[a for a in attendees if a.get('email','').lower() not in (old_email.lower(),email.lower()) or a.get('organizer')]
        if not any(a.get('email','').lower()==email.lower() for a in updated): updated.append({'email':email})
        request_json('PATCH',url,mutation=True,headers=self.google_headers(),params={'sendUpdates':'all'},
                     json={'attendees':updated},)



def reschedule_schema(con):
    con.execute('''CREATE TABLE IF NOT EXISTS crm_booking_reschedules (
        lead_id INTEGER PRIMARY KEY, job_id TEXT NOT NULL, revision INTEGER NOT NULL,
        target TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending', busy INTEGER NOT NULL DEFAULT 0,
        zoom_done INTEGER NOT NULL DEFAULT 0, calendar_done INTEGER NOT NULL DEFAULT 0,
        error TEXT, updated_at TEXT NOT NULL)''')


def ensure_schedule_ready(con, lead_id):
    reschedule_schema(con)
    if con.execute("SELECT 1 FROM crm_booking_reschedules WHERE lead_id=? AND state!='complete'",(lead_id,)).fetchone():
        raise ValueError('Finish saving the pending meeting reschedule before sending or changing its confirmation.')


def reschedule_connected(lead_id, revision, fields):
    """Sync new bookings with Calendar and retain historical Zoom edit behavior."""
    from crm_appointments import messages_table
    with store.connect() as con:
        schema(con); correction_schema(con); reschedule_schema(con); messages_table(con)
        con.execute('BEGIN IMMEDIATE')
        lead = con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone()
        if not lead or lead['revision'] != revision:
            raise store.Conflict('This lead changed in another session. Refresh the list before saving again.')
        job = con.execute("SELECT * FROM crm_booking_jobs WHERE lead_id=? AND state!='abandoned' ORDER BY updated_at DESC LIMIT 1",(lead_id,)).fetchone()
        pending = con.execute("SELECT * FROM crm_booking_reschedules WHERE lead_id=? AND state!='complete'",(lead_id,)).fetchone()
        changed = fields.get('status') == 'Call booked' and (lead['status']!='Call booked' or any(
            (fields.get(key) if fields.get(key) is not None else lead[key]) != lead[key]
            for key in ('call_date','call_time','call_zone','booking_phone')))
        if not job or not changed:
            if pending:
                raise ValueError('Finish saving the pending meeting reschedule before editing this lead.')
            return False
        if job['state'] != 'complete' or job['busy']:
            raise ValueError('Finish or review the existing booking before editing its appointment.')
        returned_meeting = (lead['status'] in ('Follow-up','Contacted') and
                            lead['meeting_followup_reason'] in ('reschedule_pending','no_show'))
        if lead['status'] != 'Call booked' and not returned_meeting:
            raise ValueError('Open the existing booked appointment before rescheduling.')
        phone_call = lead['booking_mode'] == 'phone'
        sync_calendar = phone_call or bool(lead['booking_ad_preview'])
        hold_state = 'phone_calendar' if phone_call else 'zoom_calendar'
        if pending and not sync_calendar:
            # The retired provider workflow may have rejected an update before
            # changing either provider. Never silently discard actual progress or
            # a connection interruption whose result is unknown.
            known_rejection = pending['error'] == 'Provider rejected the meeting update. Check account permissions and connection settings.'
            if pending['busy'] or pending['zoom_done'] or pending['calendar_done'] or not known_rejection:
                raise ValueError('A provider update is unfinished or uncertain. Review it before changing this appointment.')
        if con.execute("SELECT 1 FROM crm_appointment_messages WHERE lead_id=? AND state='sending'",(lead_id,)).fetchone():
            raise ValueError('An email send is unresolved. Review Sent mail before rescheduling.')
        start = start_time(fields.get('call_date') or lead['call_date'],fields.get('call_time') or lead['call_time'],fields.get('call_zone') or lead['call_zone'])
        instant = datetime.fromisoformat(start)
        if instant <= datetime.now(timezone.utc):
            raise ValueError('Choose a future appointment time.')
        details = json.loads(job['payload'])
        duration = int((datetime.fromisoformat(details['end'])-datetime.fromisoformat(details['start'])).total_seconds()/60)
        if not 1 <= duration <= 480:
            raise ValueError('Review the existing meeting duration before rescheduling.')
        details.update(start=start,end=(instant+timedelta(minutes=duration)).isoformat(timespec='seconds'),
            date=fields.get('call_date') or lead['call_date'],time=fields.get('call_time') or lead['call_time'],
            zone=fields.get('call_zone') or lead['call_zone'])
        if not sync_calendar:
            _finish_reschedule(con,lead,job,details,fields)
            return True
        if not job['event_id']:
            raise ValueError('The original calendar invitation is missing. Review the booking.')
        if phone_call:
            details['phone'] = callback_number(fields['booking_phone'] if fields.get('booking_phone') is not None else lead['booking_phone'])
        details['contact'] = fields.get('contact') or lead['contact']
        # Reserve the new slot and validate all edits before any provider mutation.
        if pending:
            target = json.loads(pending['target'])
            if pending['state'] != hold_state or pending['job_id'] != job['id']:
                raise ValueError('Review the pending calendar change before editing this appointment.')
            if (target['start'],target['phone']) != (start,details['phone']):
                callback = ' with callback '+target['phone'] if phone_call else ''
                raise ValueError(f"Finish the pending change first. Save {target['date']} at {target['time']} {target['zone']}{callback}.")
            if pending['busy'] and datetime.fromisoformat(pending['updated_at']) > datetime.now(timezone.utc)-timedelta(minutes=5):
                raise ValueError('This reschedule is already being saved.')
        con.execute('SAVEPOINT validate_phone_reschedule')
        store.update_lead(lead_id,revision,**fields,_con=con,_connected_reschedule=job['id'])
        con.execute('ROLLBACK TO validate_phone_reschedule')
        con.execute('RELEASE validate_phone_reschedule')
        con.execute("""INSERT OR REPLACE INTO crm_booking_reschedules
            (lead_id,job_id,revision,target,state,busy,updated_at) VALUES(?,?,?,?,?,1,?)""",
            (lead_id,job['id'],revision,json.dumps(details),hold_state,store.now()))
    try:
        Providers().move_calendar_event(details,job['event_id'],job['zoom_url'])
    except Exception as exc:
        # Keep the hold across unknown outcomes. A repeated GET verifies the PATCH
        # before another invitation update is attempted.
        ambiguous = not isinstance(exc, ValueError) or (isinstance(exc, ProviderError) and exc.uncertain)
        keep = ambiguous or (isinstance(exc,ProviderError) and pending is not None and bool(pending['error']))
        with store.connect() as con:
            if keep:
                con.execute("UPDATE crm_booking_reschedules SET busy=0,error=?,updated_at=? WHERE lead_id=?",
                            ('Calendar sync needs verification. Save the same time again.',store.now(),lead_id))
            else:
                con.execute("DELETE FROM crm_booking_reschedules WHERE lead_id=? AND state=?",(lead_id,hold_state))
        if keep:
            raise ProviderError('Calendar sync was interrupted. Save the same appointment details again to complete it.',uncertain=True) from exc
        raise
    with store.connect() as con:
        con.execute('BEGIN IMMEDIATE')
        current = con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone()
        # The booking hold blocks ordinary edits; preserve unrelated updates such as marking the lead seen.
        for key in fields.keys() & current.keys():
            if fields[key] == lead[key]:
                fields[key] = current[key]
        _finish_reschedule(con,current,job,details,fields)
    return True


def _finish_reschedule(con,lead,job,details,fields):
    lead_id = lead['id']
    store.update_lead(lead_id,lead['revision'],**fields,_con=con,_connected_reschedule=job['id'])
    con.execute('UPDATE crm_booking_jobs SET payload=?,updated_at=? WHERE id=?',(json.dumps(details),store.now(),job['id']))
    con.execute("UPDATE crm_booking_reschedules SET state='complete',busy=0,error=NULL,updated_at=? WHERE lead_id=?",(store.now(),lead_id))
    result = 'Calendar invitation updated' if details.get('booking_mode') else 'Same Zoom link retained'
    con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',
        (lead_id,fields.get('author','Michael'),'CRM appointment rescheduled from '+str(lead['call_date'])+' '+str(lead['call_time'])+' '+str(lead['call_zone'])+
         ' to '+details['date']+' '+details['time']+' '+details['zone']+'. '+result+'; updated confirmation ready to send.',store.now()))


def check_reserved_slots(con, details, lead_id=None):
    reschedule_schema(con)
    pending = con.execute("SELECT lead_id,target FROM crm_booking_reschedules WHERE state IN ('phone_calendar','zoom_calendar')")
    for row in pending:
        other = json.loads(row['target'])
        same_host = not details.get('host') or other['host']['id'] == details['host']['id']
        if row['lead_id'] != lead_id and same_host and other['start'] < details['end'] and other['end'] > details['start']:
            raise ValueError('Another appointment is being moved into that slot. Choose a different time.')



def correction_schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS crm_booking_corrections (
        lead_id INTEGER PRIMARY KEY, version INTEGER NOT NULL, old_email TEXT NOT NULL,
        email TEXT NOT NULL, calendar_done INTEGER NOT NULL DEFAULT 0,
        state TEXT NOT NULL, busy INTEGER NOT NULL DEFAULT 0)""")


def correct_email(lead_id, version, email, providers=None, sender=None, *, reviewed_sent_mail=False):
    """Persist a recipient correction before synchronizing the existing invitation."""
    from crm_appointments import preview, send, messages_table
    email = email.strip() if isinstance(email,str) else ''
    if len(email)>250 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):
        raise ValueError('Enter a valid customer email.')
    with store.connect() as con:
        schema(con); correction_schema(con); messages_table(con)
        con.execute('BEGIN IMMEDIATE')
        lead=con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone()
        if not lead or lead['booking_version']!=version:
            raise store.Conflict('This appointment changed. Reopen it before correcting the email.')
        ensure_schedule_ready(con,lead_id)
        preview(dict(lead),con=con)
        if datetime.fromisoformat(lead['call_start_utc'])<=datetime.now(timezone.utc):
            raise ValueError('This appointment has passed. Book a future call before sending.')
        job=con.execute("SELECT * FROM crm_booking_jobs WHERE lead_id=? AND state!='abandoned' ORDER BY updated_at DESC LIMIT 1",(lead_id,)).fetchone()
        if job and (job['state']!='complete' or job['busy']):
            raise ValueError('Finish or review the original booking before correcting its email.')
        correction=con.execute('SELECT * FROM crm_booking_corrections WHERE lead_id=?',(lead_id,)).fetchone()
        if correction and correction['state']!='complete':
            if correction['busy']:
                raise ValueError('An email correction is already processing. If interrupted, check Calendar and Sent mail before recovery.')
            if correction['email']!=email or correction['version']!=version:
                raise ValueError('Finish the pending email correction before changing the address again.')
            calendar_done=correction['calendar_done'];old_email=correction['old_email']
            con.execute('UPDATE crm_booking_corrections SET busy=1 WHERE lead_id=?',(lead_id,))
        else:
            if con.execute("SELECT 1 FROM crm_appointment_messages WHERE lead_id=? AND state='sending'",(lead_id,)).fetchone():
                raise ValueError('An email send is unresolved. Check Sent mail before correcting the recipient.')
            old_email=lead['email'];version+=1;calendar_done=not bool(job)
            con.execute("INSERT OR REPLACE INTO crm_booking_corrections VALUES(?,?,?,?,?,'pending',1)",
                        (lead_id,version,old_email,email,int(calendar_done)))
            con.execute("""UPDATE crm_leads SET email=?,booking_version=?,confirmation_sent_at=NULL,
                confirmed_at=NULL,reminder_sent_at=NULL,revision=revision+1,updated_at=? WHERE id=?""",
                (email,version,store.now(),lead_id))
            con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',
                        (lead_id,'Michael','Booking email corrected from '+old_email+' to '+email,store.now()))
    try:
        if not calendar_done:
            provider=providers or Providers()
            provider.correct_attendee(json.loads(job['payload']),job['event_id'],old_email,email)
            with store.connect() as con:
                details=json.loads(job['payload']);details['email']=email
                con.execute('UPDATE crm_booking_jobs SET payload=?,updated_at=? WHERE id=?',(json.dumps(details),store.now(),job['id']))
                con.execute('UPDATE crm_booking_corrections SET calendar_done=1 WHERE lead_id=?',(lead_id,))
        # Existing message claims make retries safe after a lost HTTP response.
        with store.connect() as con:
            message=con.execute("SELECT state FROM crm_appointment_messages WHERE lead_id=? AND booking_version=? AND kind='confirmation'",(lead_id,version)).fetchone()
        if not message or message['state']!='sent':
            send(lead_id,version,sender=sender,retry=True,reviewed_sent_mail=reviewed_sent_mail)
        with store.connect() as con:
            con.execute("UPDATE crm_booking_corrections SET state='complete',busy=0 WHERE lead_id=?",(lead_id,))
        return dict(ok=True,version=version)
    except Exception:
        with store.connect() as con:
            con.execute('UPDATE crm_booking_corrections SET busy=0 WHERE lead_id=?',(lead_id,))
        raise


def callback_number(value, *, allow_local=False):
    if not isinstance(value, str) or len(value) > 45:
        raise ValueError('Add the customer’s callback number, including the area code.')
    number = value.strip()
    match = re.fullmatch(r'([+0-9(). -]+?)(?:[ ,]*(?:ext\.?|x|#) *[0-9]{1,8})?', number, flags=re.I)
    minimum = 7 if allow_local else 10
    if not match or not minimum <= len(re.sub(r'\D', '', match.group(1))) <= 15:
        raise ValueError('Add the customer’s callback number, including the area code.')
    return number


def create(lead_id, data):
    mode = data.get('booking_mode', 'phone')
    if mode not in ('phone', 'zoom'):
        raise ValueError('Choose Phone or Zoom for this appointment.')
    connections = connection_status()
    if not connections['ready']:
        raise ValueError('Connect Google Calendar and email, and add a call host before booking.')
    if mode == 'zoom' and not connections.get('zoom_ready'):
        raise ValueError('Connect Zoom before booking a Zoom meeting.')
    host = next((h for h in hosts() if h['id']==data.get('host_id')),None)
    if not host: raise ValueError('Choose a meeting host.')
    contact, email = data.get('contact','').strip(),data.get('email','').strip()
    if not contact or len(contact)>200 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) or len(email)>250:
        raise ValueError('Add the customer’s name and valid email.')
    note = data.get('note','')
    if not isinstance(note,str) or len(note)>10000: raise ValueError('Check the call notes.')
    meeting_notes = data.get('meeting_notes', '')
    if not isinstance(meeting_notes, str) or len(meeting_notes) > 10000:
        raise ValueError('Keep meeting notes under 10,000 characters.')
    with store.connect() as con:
        schema(con)
        con.execute('BEGIN IMMEDIATE')
        ensure_schedule_ready(con,lead_id)
        lead = con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone()
        if not lead or lead['revision'] != data.get('revision'):
            raise store.Conflict('This lead changed. Refresh before booking.')
        from crm_company_timezone import resolve, label_for
        company_timezone = resolve(dict(lead))
        zone = label_for(company_timezone)
        if not zone:
            raise ValueError('The company’s time zone is unknown. Use Gather Information to check its business location.')
        if data.get('zone') and data['zone'] != zone:
            raise store.Conflict('The company’s time zone has changed. Reopen the booking and check the local time.')
        start = start_time(data.get('date'), data.get('time'), zone)
        instant = datetime.fromisoformat(start)
        if instant <= datetime.now(timezone.utc): raise ValueError('Choose a future appointment time.')
        phone = callback_number(data.get('phone', lead['phone'])) if mode == 'phone' else ''
        strategy = {}
        for key in ('booking_project', 'booking_area'):
            value = data.get(key, '')
            if not isinstance(value, str) or len(value) > 200 or any(ord(c) < 32 for c in value.strip()):
                raise ValueError('Keep the project and service area to one short line each (200 characters).')
            strategy[key] = value.strip()
        if lead['status'] in ('Call booked','Won','Lost'):
            raise ValueError('This lead is already booked or closed. Open the lead to review it.')
        if 'booking_photo_id' in data:
            from crm_phone_email import customer_material
            photo_id = data['booking_photo_id']
            if not isinstance(photo_id, str) or (photo_id and not re.fullmatch(r'[a-f0-9]{32}', photo_id)):
                raise ValueError('Choose a project photo from this company.')
            service, area, photo = customer_material(con, {**dict(lead), **strategy, 'booking_photo_id': None})
            if photo_id and (photo is None or photo['id'] != photo_id):
                raise store.Conflict('The project photo changed. Check the photo again before sending.')
            if photo_id:
                strategy['booking_project'] = strategy['booking_project'] or service
            strategy['booking_area'] = strategy['booking_area'] or area
            strategy['booking_photo_id'] = photo_id
        if con.execute("SELECT 1 FROM crm_booking_jobs WHERE lead_id=? AND state NOT IN ('complete','abandoned')",(lead_id,)).fetchone():
            raise ValueError('This lead already has a booking in progress. Resume it instead.')
        for row in con.execute('SELECT payload,state,lead_id FROM crm_booking_jobs'):
            if row['state']=='abandoned': continue
            if row['state']=='complete' and con.execute('SELECT status FROM crm_leads WHERE id=?',(row['lead_id'],)).fetchone()[0]!='Call booked':
                continue
            other = json.loads(row['payload'])
            if other['host']['id']==host['id'] and abs((datetime.fromisoformat(other['start'])-instant).total_seconds())<1800:
                raise ValueError('That closer already has a CRM booking in this slot.')
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='crm_sales_onboarding_jobs'").fetchone():
            end=instant+timedelta(minutes=30)
            for row in con.execute("SELECT payload FROM crm_sales_onboarding_jobs WHERE state!='abandoned'"):
                other=json.loads(row['payload'])
                if other['host']['id']==host['id'] and datetime.fromisoformat(other['start'])<end and datetime.fromisoformat(other['end'])>instant:
                    raise ValueError('That closer already has an onboarding meeting in this slot.')
        for row in con.execute("SELECT call_start_utc FROM crm_leads WHERE status='Call booked' AND call_start_utc IS NOT NULL AND id NOT IN (SELECT lead_id FROM crm_booking_jobs WHERE state!='abandoned')"):
            if abs((datetime.fromisoformat(row['call_start_utc'])-instant).total_seconds())<1800:
                raise ValueError('An existing CRM appointment occupies that slot. Choose a different time.')
        details = dict(company=lead['company'],contact=contact,email=email,host=host,start=start,
            booking_mode=mode,phone=phone,company_timezone=company_timezone,**strategy,
            end=(instant+timedelta(minutes=30)).isoformat(timespec='seconds'),zone=zone,
            date=data['date'],time=data['time'],note=note,meeting_notes=meeting_notes.strip(),list_id=data.get('list_id'),
            description='A 30-minute call with Black Mountain Technologies to discuss advertising for your company.')
        check_reserved_slots(con,details,lead_id)
        job_id = uuid.uuid4().hex
        con.execute('INSERT INTO crm_booking_jobs(id,lead_id,payload,state,updated_at) VALUES(?,?,?,\'pending\',?)',
                    (job_id,lead_id,json.dumps(details),store.now()))
        if details.get('list_id'):
            from crm_calling import schema as calling_schema, record_event
            from crm_schedules import source_list
            calling_schema(con)
            details['list_id']=source_list(con,details['list_id'],lead_id)
            con.execute('UPDATE crm_booking_jobs SET payload=? WHERE id=?',(json.dumps(details),job_id))
            if not con.execute('SELECT 1 FROM crm_call_items WHERE list_id=? AND lead_id=?',(details['list_id'],lead_id)).fetchone():
                raise ValueError('This lead is not in the selected calling list.')
            record_event(con,f"booking:{details['list_id']}:{lead_id}:{lead['revision']}",lead_id,'Book meeting',store.now())
    return resume(job_id)


def resume(job_id, provider=None, sender=None, *, reviewed_sent_mail=False):
    with store.connect() as con:
        schema(con)
        con.execute('BEGIN IMMEDIATE')
        job = con.execute('SELECT * FROM crm_booking_jobs WHERE id=?',(job_id,)).fetchone()
        if not job: raise ValueError('Booking not found.')
        if job['state']=='complete': return public_job(dict(job),con)
        if job['state']=='abandoned': raise ValueError('This draft was abandoned. Start a new booking.')
        lead=con.execute('SELECT status FROM crm_leads WHERE id=?',(job['lead_id'],)).fetchone()
        if not lead or lead['status'] in ('Won','Lost'):
            raise ValueError('This company is closed. Review the existing meeting and delivery without reopening the sale.')
        phone_call = json.loads(job['payload']).get('booking_mode') == 'phone'
        recover_calendar = ((phone_call or job['zoom_id']) and job['state'] in ('creating_calendar','calendar_created')
                            and datetime.fromisoformat(job['updated_at']) <= datetime.now(timezone.utc)-timedelta(minutes=5))
        if (job['busy'] and not recover_calendar) or job['state']=='review':
            raise ValueError('This booking needs provider review before another attempt. Check Calendar and Sent mail.')
        if job['state']=='confirmation_failed' and reviewed_sent_mail is not True:
            return public_job({**dict(job),'error':'Check Sent mail and confirm this email was not delivered before retrying.'},con)
        con.execute('UPDATE crm_booking_jobs SET busy=1,error=NULL,updated_at=? WHERE id=?',(store.now(),job_id))
    job = dict(job)
    details = json.loads(job['payload'])
    provider = provider or Providers()
    try:
        if not phone_call and not job['zoom_id'] and datetime.fromisoformat(details['start'])<=datetime.now(timezone.utc):
            raise ValueError('This appointment time has passed. Choose a future time before creating a meeting.')
        if not phone_call and not job['zoom_id']:
            provider.free(details)
            # A process crash after this point must not automatically create another Zoom meeting.
            save_job(job_id,state='creating_zoom')
            meeting_id, zoom_url = provider.zoom(details)
            save_job(job_id,zoom_id=meeting_id,zoom_url=zoom_url,state='zoom_created')
            job.update(zoom_id=meeting_id,zoom_url=zoom_url)
        if not job['event_id']:
            save_job(job_id,state='creating_calendar')
            event_id,event_url = provider.calendar(details,job_id,job['zoom_url'])
            save_job(job_id,event_id=event_id,event_url=event_url,state='calendar_created')
        # Only now is this a booked appointment. Invitation sending failures remain visible.
        with store.connect() as con:
            lead = con.execute('SELECT * FROM crm_leads WHERE id=?',(job['lead_id'],)).fetchone()
            zoom_url = job['zoom_url'] or ''
            if lead['zoom_url'] != zoom_url or lead['status'] != 'Call booked' or lead['call_start_utc'] != details['start']:
                con.execute('''UPDATE crm_leads SET contact=?,email=?,status='Call booked',stage='Prospect',
                    call_date=?,call_time=?,call_zone=?,call_start_utc=?,zoom_url=?,booking_mode=?,booking_phone=?,booking_host_name=?,
                    booking_project=?,booking_area=?,booking_photo_id=?,booking_ad_preview=?,meeting_followup_reason='',
                    lead_timezone=CASE WHEN lead_timezone='' THEN ? ELSE lead_timezone END,
                    booking_version=booking_version+1,confirmation_sent_at=NULL,confirmed_at=NULL,
                    reminder_sent_at=NULL,booked_at=?,updated_at=?,revision=revision+1 WHERE id=?''',
                    (details['contact'],details['email'],details['date'],details['time'],details['zone'],details['start'],
                     zoom_url,details.get('booking_mode','zoom'),details.get('phone',''),details['host']['name'],
                     details.get('booking_project',''),details.get('booking_area',''),details.get('booking_photo_id'),
                     int('booking_mode' in details),details.get('company_timezone',''),
                     store.now(),store.now(),job['lead_id']))
                con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',
                    (job['lead_id'],'Michael',(f"Phone call booked. {details['host']['name']} will call {details['contact']} at {details['phone']}." if phone_call else 'Meeting booked with '+details['host']['name'])+
                     ('\n'+details['note'] if details['note'] else ''),store.now()))
                if details.get('meeting_notes'):
                    con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',
                                (job['lead_id'], 'Michael', 'Meeting notes\n'+details['meeting_notes'], store.now()))
            from crm_stats import record_booking
            record_booking(con, job['lead_id'], lead['booked_at'] or store.now())
            version = con.execute('SELECT booking_version FROM crm_leads WHERE id=?',(job['lead_id'],)).fetchone()[0]
            if details.get('list_id'):
                from crm_calling import schema as calling_schema
                calling_schema(con)
                con.execute("UPDATE crm_call_items SET outcome='Booked',called_at=? WHERE list_id=? AND lead_id=?",
                            (store.now(),details['list_id'],job['lead_id']))
        save_job(job_id,state='sending_confirmation')
        from crm_appointments import send
        with store.connect() as con:
            sent = con.execute('SELECT confirmation_sent_at FROM crm_leads WHERE id=?',(job['lead_id'],)).fetchone()[0]
        if not sent:
            send(job['lead_id'],version,sender=sender,retry=True,reviewed_sent_mail=reviewed_sent_mail)
        save_job(job_id,state='complete',busy=0,error=None)
    except Exception as exc:
        current = get_job(job_id)
        uncertain_zoom=current['state']=='creating_zoom' and not (isinstance(exc,ProviderError) and not exc.uncertain)
        state = 'review' if uncertain_zoom else 'failed'
        if current['state']=='creating_calendar' and (not isinstance(exc,ValueError) or (isinstance(exc,ProviderError) and exc.uncertain) or job['state']=='calendar_uncertain'):
            state='calendar_uncertain'
        if current['state']=='sending_confirmation': state='confirmation_failed'
        safe = str(exc) if isinstance(exc,(ValueError,store.Conflict)) else 'Booking interrupted. Check the provider connection.'
        save_job(job_id,state=state,busy=0,error=safe)
    return public_job(get_job(job_id))


def review_confirmation(job_id, payload):
    """Reconcile an email attempt after an explicit operator check; never send."""
    from crm_appointments import review_delivery, messages_table
    if not isinstance(payload,dict) or type(payload.get('version')) is not int:
        raise ValueError('Reopen the booking before reviewing its confirmation.')
    with store.connect() as con:
        schema(con);con.execute('BEGIN IMMEDIATE')
        job=con.execute('SELECT * FROM crm_booking_jobs WHERE id=?',(job_id,)).fetchone()
        if not job or job['state'] not in ('confirmation_failed','sending_confirmation') or not job['event_id'] or (not job['zoom_id'] and json.loads(job['payload']).get('booking_mode')!='phone'):
            raise ValueError('Choose a booking whose meeting exists and confirmation needs review.')
        if job['busy'] and datetime.fromisoformat(job['updated_at'])>datetime.now(timezone.utc)-timedelta(minutes=5):
            raise ValueError('This booking may still be processing. Wait five minutes before reviewing it.')
        messages_table(con)
        message=con.execute("SELECT 1 FROM crm_appointment_messages WHERE lead_id=? AND booking_version=? AND kind='confirmation'",(job['lead_id'],payload['version'])).fetchone()
        # A crash can occur after the job enters sending_confirmation but before
        # the durable email claim. With no claim, SMTP was never contacted.
        if not message and payload.get('delivered') is False:
            con.execute("INSERT INTO crm_appointment_messages VALUES(?,?,'confirmation','failed',NULL,?)",(job['lead_id'],payload['version'],job['updated_at']))
        result=review_delivery(job['lead_id'],payload['version'],'confirmation',payload.get('delivered'),payload.get('proof'),_con=con)
        con.execute('UPDATE crm_booking_jobs SET state=?,busy=0,error=?,updated_at=? WHERE id=?',
                    ('complete' if result['delivered'] else 'confirmation_failed',None if result['delivered'] else 'Sent mail reviewed: confirmation not delivered. Review before retrying.',store.now(),job_id))
    return public_job(get_job(job_id))


def abandon(job_id):
    """Only release a draft known not to have created any external artifacts."""
    with store.connect() as con:
        schema(con)
        changed=con.execute("UPDATE crm_booking_jobs SET state='abandoned',updated_at=? WHERE id=? AND state='failed' AND busy=0 AND zoom_id IS NULL AND event_id IS NULL",(store.now(),job_id))
        if changed.rowcount!=1:
            raise ValueError('This booking may already have a meeting. Review it before changing anything.')
