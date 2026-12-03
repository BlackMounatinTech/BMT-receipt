"""Canada-based setter screening, owner-led discovery and paid trial records.

Recruiting uses employee tables only. Provider calls create real, separately tracked
10-minute discovery meetings; no sales leads, invented bookings or payroll sends.
"""
import hashlib
import json
import math
import os
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import crm_booking as booking
import crm_employees as employees
import crm_store as store

SETTINGS = dict(currency='CAD', hourly=30, trialDays=3, hoursPerDay=6,
                callsPerDay=250, eveningStart=17, eveningEnd=20,
                timeZone='Etc/GMT+7', channels=['Instagram','Skool'],
                initialDmTarget=20, discoveryMinutes=10,
                plannedHours=18, trialDialTarget=750, trialBudget=540,
                payRule='Pay $30 CAD for every recorded hour worked; the dial target is not a condition of pay.')
DECISIONS = ('pending','invite_trial','decline','follow_up')
SCREEN_KEYS = ('based_in_canada','location','setter_experience','availability','trial_terms_accepted')
BOOL_KEYS = ('based_in_canada','trial_terms_accepted')


def _schema(con):
    con.executescript('''
        CREATE TABLE IF NOT EXISTS crm_setter_recruiting_config (
            id INTEGER PRIMARY KEY CHECK(id=1), settings TEXT NOT NULL,
            process_state TEXT NOT NULL DEFAULT 'setup', revision INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS crm_setter_workflows (
            candidate_id INTEGER PRIMARY KEY REFERENCES crm_employee_candidates(id),
            screening TEXT NOT NULL DEFAULT '{}', discovery TEXT NOT NULL DEFAULT '{}',
            trial TEXT NOT NULL DEFAULT '{}', revision INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS crm_setter_discovery_jobs (
            id TEXT PRIMARY KEY, candidate_id INTEGER NOT NULL REFERENCES crm_employee_candidates(id),
            payload TEXT NOT NULL, state TEXT NOT NULL, busy INTEGER NOT NULL DEFAULT 0,
            zoom_id TEXT, zoom_url TEXT, event_id TEXT, event_url TEXT, error TEXT,
            uncertain INTEGER NOT NULL DEFAULT 0,
            idempotency_key TEXT NOT NULL, request_fingerprint TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            UNIQUE(candidate_id,idempotency_key)
        );
    ''')
    stamp=store.now()
    con.execute('INSERT OR IGNORE INTO crm_setter_recruiting_config(id,settings,created_at,updated_at) VALUES(1,?,?,?)',
                (json.dumps(SETTINGS),stamp,stamp))
    con.commit()


def _text(value,label,limit=4000,required=False):
    if not isinstance(value,str) or '\x00' in value or len(value)>limit:
        raise ValueError(f'Keep {label} under {limit:,} characters.')
    value=value.strip()
    if required and not value:raise ValueError('Add '+label+'.')
    return value


def _payload(payload):
    if not isinstance(payload,dict):raise ValueError('Provide the recruiting worksheet.')
    if type(payload.get('revision')) is not int or payload['revision']<0:
        raise ValueError('Refresh the recruiting worksheet before saving.')
    return payload


def _candidate(candidate_id):
    candidate=employees.get(candidate_id)
    if not candidate:raise LookupError('Candidate not found.')
    if candidate['role']!='setter':raise ValueError('This workflow is for setter candidates.')
    return candidate


def _url(value,label='source URL'):
    value=_text(value,label,2000)
    if value:
        try:
            parsed=urlsplit(value)
            if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password or re.search(r'\s',value):raise ValueError()
            parsed.port
        except ValueError:raise ValueError('Use an http:// or https:// '+label+'.') from None
    return value


def _settings(con):
    row=con.execute('SELECT * FROM crm_setter_recruiting_config WHERE id=1').fetchone()
    return {**json.loads(row['settings']),'revision':row['revision'],'processState':row['process_state']}


def _ensure(con,candidate_id):
    con.execute('INSERT OR IGNORE INTO crm_setter_workflows(candidate_id,updated_at) VALUES(?,?)',(candidate_id,store.now()))


def _qualified(screening):
    answers=screening.get('answers',{})
    evidence=screening.get('source_evidence',{})
    missing=[]
    if answers.get('based_in_canada') is not True:missing.append('Canada-based residency confirmed by the candidate')
    for key,label in [('location','Canadian location'),('setter_experience','Setter experience'),('availability','Availability')]:
        if not answers.get(key):missing.append(label)
    if answers.get('trial_terms_accepted') is not True:missing.append('Acceptance of the paid CAD trial terms')
    if not evidence.get('text'):missing.append('Recorded source evidence')
    return not missing,missing


def _job_public(row):
    if not row:return None
    job=dict(row);details=json.loads(job['payload'])
    return dict(id=job['id'],state=job['state'],busy=bool(job['busy']),start=details['start'],end=details['end'],
                email=details['email'],zoomUrl=job['zoom_url'] or '',eventUrl=job['event_url'] or '',
                error=job['error'] or '',reviewRequired=bool(job['uncertain']),updated_at=job['updated_at'])


def _trial_public(trial):
    days=trial.get('days',[])
    hours=sum(Decimal(str(day['hours'])) for day in days)
    earned=(hours*Decimal('30')).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
    return dict(days=days,totals=dict(hours=float(hours),dials=sum(day['dials'] for day in days),
        earnedPay=float(earned),currency='CAD',plannedHours=18,dialTarget=750,budget=540,
        providerVerifiedDials=sum(day['provider_verified_dials'] or 0 for day in days),
        crmLoggedDials=sum(day['crm_logged_dials'] or 0 for day in days),
        selfReportedDials=sum(day['self_reported_dials'] for day in days),
        meetingsBooked=sum(day['meetings_booked'] for day in days)))


def _load(con,candidate_id):
    row=con.execute('SELECT * FROM crm_setter_workflows WHERE candidate_id=?',(candidate_id,)).fetchone()
    screening=json.loads(row['screening']);answers={key:None if key in BOOL_KEYS else '' for key in SCREEN_KEYS}
    answers.update(screening.get('answers',{}))
    screening={**screening,'answers':answers,'source_evidence':screening.get('source_evidence',{'text':'','url':''})}
    qualified,missing=_qualified(screening);screening.update(qualified=qualified,missing=missing)
    discovery=json.loads(row['discovery'])
    job=con.execute('SELECT * FROM crm_setter_discovery_jobs WHERE candidate_id=? ORDER BY created_at DESC,rowid DESC LIMIT 1',(candidate_id,)).fetchone()
    discovery=dict(scheduledAt=discovery.get('scheduledAt'),zoomUrl=discovery.get('zoomUrl',''),
                   answers=discovery.get('answers',{}),decision=discovery.get('decision','pending'),booking=_job_public(job))
    candidate=con.execute('SELECT stage,revision FROM crm_employee_candidates WHERE id=?',(candidate_id,)).fetchone()
    return dict(candidate_id=candidate_id,revision=row['revision'],screening=screening,discovery=discovery,
                trial=_trial_public(json.loads(row['trial'])),candidate_stage=candidate['stage'],
                candidate_revision=candidate['revision'],updated_at=row['updated_at'])


def _write_ready(con,candidate_id,revision):
    row=con.execute('SELECT * FROM crm_setter_workflows WHERE candidate_id=?',(candidate_id,)).fetchone()
    if row['revision']!=revision:raise store.Conflict('This recruiting worksheet changed. Refresh before saving.')
    if con.execute('SELECT 1 FROM crm_setter_discovery_jobs WHERE candidate_id=? AND busy=1',(candidate_id,)).fetchone():
        raise store.Conflict('The discovery booking is still being saved. Wait, then refresh.')
    return row


def _employee_stage(con,candidate_id,stage,note,next_step=None):
    candidate=con.execute('SELECT stage,channel,next_step FROM crm_employee_candidates WHERE id=?',(candidate_id,)).fetchone()
    stamp=store.now()
    if candidate['stage']!=stage or (next_step is not None and candidate['next_step']!=next_step):
        con.execute('UPDATE crm_employee_candidates SET stage=?,next_step=?,revision=revision+1,updated_at=? WHERE id=?',(stage,next_step if next_step is not None else candidate['next_step'],stamp,candidate_id))
    con.execute("INSERT INTO crm_employee_activities(candidate_id,kind,text,channel,occurred_at,created_at) VALUES(?,'note',?,?,?,?)",
                (candidate_id,note,candidate['channel'],stamp,stamp))


def candidate_workflow(candidate_id):
    _candidate(candidate_id)
    with store.connect() as con:
        _schema(con);_ensure(con,candidate_id)
        return _load(con,candidate_id)


def snapshot():
    candidates=employees.snapshot()['candidates']
    with store.connect() as con:
        _schema(con)
        workflows=[]
        for candidate in candidates:
            if candidate['role']=='setter':
                _ensure(con,candidate['id']);workflows.append(_load(con,candidate['id']))
        return dict(settings=_settings(con),workflows=workflows,connections=connection_status())


def save_screening(candidate_id,payload):
    _candidate(candidate_id);payload=_payload(payload)
    provided=payload.get('answers',{})
    if not isinstance(provided,dict) or any(key not in SCREEN_KEYS for key in provided):raise ValueError('Use the screening worksheet fields.')
    values={}
    for key,value in provided.items():
        if key in BOOL_KEYS:
            if value is not None and type(value) is not bool:raise ValueError('Use Yes, No or Not confirmed for screening confirmations.')
            values[key]=value
        else:values[key]=_text(value,key.replace('_',' '),4000)
    evidence=payload.get('source_evidence')
    if evidence is not None:
        if not isinstance(evidence,dict):raise ValueError('Record the source evidence.')
        evidence=dict(text=_text(evidence.get('text',''),'source evidence',8000),url=_url(evidence.get('url','')))
    with store.connect() as con:
        _schema(con);_ensure(con,candidate_id);con.commit();con.execute('BEGIN IMMEDIATE')
        row=_write_ready(con,candidate_id,payload['revision']);screening=json.loads(row['screening'])
        answers=screening.get('answers',{});answers.update(values);screening['answers']=answers
        if evidence is not None:screening['source_evidence']=evidence
        screening['recorded_at']=store.now()
        con.execute('UPDATE crm_setter_workflows SET screening=?,revision=revision+1,updated_at=? WHERE candidate_id=?',
                    (json.dumps(screening),store.now(),candidate_id))
        return _load(con,candidate_id)


def save_discovery(candidate_id,payload):
    _candidate(candidate_id);payload=_payload(payload)
    answers=payload.get('answers',{})
    if not isinstance(answers,dict) or len(answers)>25:raise ValueError('Use the discovery worksheet answers.')
    clean={}
    for key,value in answers.items():
        if not isinstance(key,str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,59}',key):raise ValueError('Use a valid discovery question key.')
        clean[key]=_text(value,'discovery answer',4000)
    if sum(len(value) for value in clean.values())>30000:raise ValueError('Keep the discovery worksheet under 30,000 characters.')
    decision=payload.get('decision','pending')
    if decision not in DECISIONS:raise ValueError('Choose a discovery decision.')
    with store.connect() as con:
        _schema(con);_ensure(con,candidate_id);con.commit();con.execute('BEGIN IMMEDIATE')
        row=_write_ready(con,candidate_id,payload['revision']);screen=json.loads(row['screening'])
        if decision=='invite_trial' and not _qualified(screen)[0]:raise ValueError('Confirm Canada-based fit and the paid trial terms before inviting a trial.')
        discovery=json.loads(row['discovery']);previous=discovery.get('decision','pending')
        discovery.setdefault('answers',{}).update(clean);discovery['decision']=decision
        con.execute('UPDATE crm_setter_workflows SET discovery=?,revision=revision+1,updated_at=? WHERE candidate_id=?',
                    (json.dumps(discovery),store.now(),candidate_id))
        if decision!=previous and decision in ('invite_trial','decline'):
            stage='Trial' if decision=='invite_trial' else 'Not proceeding'
            _employee_stage(con,candidate_id,stage,'Owner discovery decision: '+('invite to the paid three-day trial.' if decision=='invite_trial' else 'not proceeding.'),
                'Agree the three paid trial dates and confirm calling equipment and CRM readiness. Pay is $30 CAD per hour worked; the dial target is not a condition of pay.' if decision=='invite_trial' else 'Not proceeding with recruiting; no further outreach.')
        return _load(con,candidate_id)


def _count(value,label,nullable=False):
    if nullable and (value is None or value==''):return None
    if type(value) is not int or value<0 or value>100000:raise ValueError('Use a nonnegative whole number for '+label+'.')
    return value


def save_trial(candidate_id,payload):
    _candidate(candidate_id);payload=_payload(payload)
    days=payload.get('days')
    if not isinstance(days,list) or len(days)>3:raise ValueError('Record up to three trial days.')
    cleaned=[];indexes=set();dates=set()
    for entry in days:
        if not isinstance(entry,dict) or type(entry.get('day')) is not int or entry['day'] not in (1,2,3) or entry['day'] in indexes:raise ValueError('Use each trial day from 1 to 3 once.')
        indexes.add(entry['day'])
        try:
            if type(entry.get('hours',0)) is bool:raise InvalidOperation()
            hours=Decimal(str(entry.get('hours',0)))
            if not hours.is_finite() or hours<0 or hours>6:raise InvalidOperation()
        except (InvalidOperation,ValueError):raise ValueError('Record between 0 and 6 hours worked per day.') from None
        reported=_count(entry.get('self_reported_dials',entry.get('dials',0)),'self-reported dials')
        crm=_count(entry.get('crm_logged_dials'),'CRM-logged dials',nullable=True)
        verified=_count(entry.get('provider_verified_dials'),'provider-verified dials',nullable=True)
        proof=_text(entry.get('verification_evidence',''),'dial verification evidence',4000)
        if verified is not None and not proof:raise ValueError('Add source evidence for provider-verified dial counts.')
        meetings=_count(entry.get('meetings_booked',0),'booked meetings')
        day=entry.get('date','')
        if not isinstance(day,str):raise ValueError('Use a valid trial work date.')
        if day:
            try:day=date.fromisoformat(day).isoformat()
            except ValueError:raise ValueError('Use a valid trial work date.') from None
            if day in dates:raise ValueError('Use a separate work date for each trial day.')
            dates.add(day)
        if (hours>0 or reported or crm or verified or meetings) and not day:raise ValueError('Add the work date before recording hours or calls.')
        dials=verified if verified is not None else crm if crm is not None else reported
        source='provider_verified' if verified is not None else 'crm_logged' if crm is not None else 'self_reported'
        cleaned.append(dict(day=entry['day'],date=day,hours=float(hours),self_reported_dials=reported,
                            crm_logged_dials=crm,provider_verified_dials=verified,verification_evidence=proof,
                            dials=dials,dial_source=source,meetings_booked=meetings,notes=_text(entry.get('notes',''),'trial notes',4000)))
    cleaned.sort(key=lambda day:day['day'])
    with store.connect() as con:
        _schema(con);_ensure(con,candidate_id);con.commit();con.execute('BEGIN IMMEDIATE')
        row=_write_ready(con,candidate_id,payload['revision'])
        if json.loads(row['discovery']).get('decision')!='invite_trial':raise ValueError('Record the owner decision to invite a trial first.')
        con.execute('UPDATE crm_setter_workflows SET trial=?,revision=revision+1,updated_at=? WHERE candidate_id=?',
                    (json.dumps(dict(days=cleaned)),store.now(),candidate_id))
        return _load(con,candidate_id)


def connection_status():
    google=all(os.environ.get(key) for key in ('GOOGLE_CALENDAR_CLIENT_ID','GOOGLE_CALENDAR_CLIENT_SECRET','GOOGLE_CALENDAR_REFRESH_TOKEN'))
    zoom=all(os.environ.get(key) for key in ('ZOOM_ACCOUNT_ID','ZOOM_CLIENT_ID','ZOOM_CLIENT_SECRET'))
    return dict(google=google,zoom=zoom,ready=bool(google and zoom and booking.hosts()))


class RecruitingProviders(booking.Providers):
    def busy(self,start,end,host):
        result=booking.request_json('POST','https://www.googleapis.com/calendar/v3/freeBusy',headers=self.google_headers(),
                                    json=dict(timeMin=start,timeMax=end,items=[{'id':host['calendar_id']}]))
        calendar=result.get('calendars',{}).get(host['calendar_id'],{})
        if not isinstance(calendar.get('busy'),list) or calendar.get('errors'):
            raise booking.ProviderError('Cannot verify the discovery calendar. Check Google Calendar access.')
        return [(item['start'],item['end']) for item in calendar['busy']]


def _host():
    hosts=booking.hosts()
    if not hosts:raise ValueError('Configure the discovery call host before booking.')
    return next((host for host in hosts if host['id']=='michael'),hosts[0])


def _instant(value):
    value=_text(value,'booking timestamp',80,required=True)
    try:
        stamp=datetime.fromisoformat(value.replace('Z','+00:00'))
        if stamp.tzinfo is None or stamp.utcoffset() is None:raise ValueError()
        return stamp.astimezone(timezone.utc)
    except (ValueError,OverflowError):raise ValueError('Use a booking timestamp with its time zone.') from None


def _reserves(job):
    return job['state']!='abandoned' and (job['busy'] or job['zoom_id'] or job['event_id'] or job['state'] in ('pending','checking','creating_zoom','creating_calendar','review','complete'))


def _local_busy(con,host_id,exclude_job=None):
    busy=[]
    for lead in con.execute("SELECT call_start_utc FROM crm_leads WHERE status='Call booked' AND call_start_utc IS NOT NULL"):
        try:start=_instant(lead['call_start_utc']);busy.append((start,start+timedelta(minutes=30)))
        except ValueError:pass
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='crm_booking_jobs'").fetchone():
        for job in con.execute("SELECT payload FROM crm_booking_jobs WHERE state NOT IN ('abandoned','complete')"):
            try:
                details=json.loads(job['payload'])
                if details['host']['id']==host_id:busy.append((_instant(details['start']),_instant(details['end'])))
            except (ValueError,KeyError,TypeError):pass
    for job in con.execute('SELECT * FROM crm_setter_discovery_jobs'):
        if job['id']==exclude_job or not _reserves(job):continue
        details=json.loads(job['payload'])
        if details['host']['id']==host_id:busy.append((_instant(details['start']),_instant(details['end'])))
    return busy


def _overlaps(start,end,busy):return any(start<b and end>a for a,b in busy)


def available_slots(day,provider=None,now=None):
    employees.snapshot()
    try:day=date.fromisoformat(day)
    except (ValueError,TypeError):raise ValueError('Choose a valid discovery date.') from None
    host=_host();zone=ZoneInfo(SETTINGS['timeZone']);now=now or datetime.now(timezone.utc)
    begin=datetime.combine(day,datetime.min.time(),tzinfo=zone).replace(hour=17)
    end=begin.replace(hour=20)
    if provider is None:
        if not connection_status()['google']:raise ValueError('Google Calendar is not connected; no slots have been verified.')
        provider=RecruitingProviders()
    remote=provider.busy(begin.astimezone(timezone.utc).isoformat(),end.astimezone(timezone.utc).isoformat(),host)
    try:remote=[(_instant(a),_instant(b)) for a,b in remote]
    except (ValueError,TypeError):raise booking.ProviderError('Calendar availability was unreadable; no slots have been verified.') from None
    with store.connect() as con:
        _schema(con);busy=_local_busy(con,host['id'])+remote
    slots=[]
    for index in range(18):
        start=begin+timedelta(minutes=10*index);finish=start+timedelta(minutes=10)
        if start<=now or _overlaps(start,finish,busy):continue
        slots.append(dict(start=start.astimezone(timezone.utc).isoformat(),end=finish.astimezone(timezone.utc).isoformat(),localTime=start.strftime('%H:%M')))
    return dict(date=day.isoformat(),timeZone=SETTINGS['timeZone'],slots=slots)


def _save_job(job_id,**fields):
    with store.connect() as con:
        _schema(con)
        con.execute('UPDATE crm_setter_discovery_jobs SET '+','.join(key+'=?' for key in fields)+',updated_at=? WHERE id=?',
                    [*fields.values(),store.now(),job_id])


def book_discovery(candidate_id,payload,provider=None,now=None):
    candidate=_candidate(candidate_id);payload=_payload(payload)
    if payload.get('time_agreed') is not True:raise ValueError('Record the candidate-agreed discovery time before booking.')
    email=_text(payload.get('email',candidate['email']),'candidate email',250,required=True)
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',email):raise ValueError('Add the candidate’s valid email before booking.')
    start=_instant(payload.get('start'));end=start+timedelta(minutes=10)
    local=start.astimezone(ZoneInfo(SETTINGS['timeZone']));now=now or datetime.now(timezone.utc)
    if start<=now:raise ValueError('Choose a future discovery time.')
    if local.hour<17 or local.hour>=20 or local.minute%10 or local.second or local.microsecond:raise ValueError('Choose a 10-minute evening slot between 17:00 and 20:00 Vancouver time.')
    key=_text(payload.get('idempotency_key'),'booking idempotency key',200,required=True)
    host=_host()
    fingerprint=hashlib.sha256(json.dumps(dict(start=start.isoformat(),email=email.lower(),host=host['id']),sort_keys=True).encode()).hexdigest()
    details=dict(company='Setter discovery — '+candidate['name'],contact=candidate['name'],email=email,
                 start=start.isoformat(),end=end.isoformat(),host=host,duration=10,
                 description='Ten-minute setter discovery with Black Mountain Technologies. Canada-based role screening.\nPaid trial: 3 days × 6 hours, $30 CAD/hour ($540 for 18 worked hours).\nDial target: 250/day, 750 total. Targets are not a condition of pay.')
    if provider is None:
        if not connection_status()['ready']:raise ValueError('Connect Google Calendar and Zoom before booking; no meeting has been created.')
        provider=RecruitingProviders()
    with store.connect() as con:
        _schema(con);_ensure(con,candidate_id);con.commit();con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT * FROM crm_setter_workflows WHERE candidate_id=?',(candidate_id,)).fetchone()
        existing=con.execute('SELECT * FROM crm_setter_discovery_jobs WHERE candidate_id=? AND idempotency_key=?',(candidate_id,key)).fetchone()
        if existing and existing['request_fingerprint']!=fingerprint:raise store.Conflict('This booking key belongs to a different time or email. Refresh before booking.')
        if existing and existing['state']=='complete':return _load(con,candidate_id)
        if row['revision']!=payload['revision']:raise store.Conflict('This recruiting worksheet changed. Refresh before booking.')
        if not _qualified(json.loads(row['screening']))[0]:raise ValueError('Confirm Canada-based fit, experience, availability and the paid trial terms before booking.')
        if candidate['stage'] in ('Hired','Not proceeding'):raise ValueError('Review this candidate’s current stage before booking.')
        if existing and (existing['busy'] or existing['uncertain']):raise store.Conflict('This booking needs provider review before retrying. No duplicate meeting was created.')
        other=con.execute('SELECT * FROM crm_setter_discovery_jobs WHERE candidate_id=? ORDER BY created_at DESC',(candidate_id,)).fetchall()
        if any(job['id']!=(existing['id'] if existing else None) and _reserves(job) for job in other):raise ValueError('A discovery meeting is already pending or booked. Review it before creating another.')
        job_id=existing['id'] if existing else uuid.uuid4().hex
        if _overlaps(start,end,_local_busy(con,host['id'],job_id)):raise ValueError('That slot is already reserved. Choose another time.')
        if existing:
            con.execute("UPDATE crm_setter_discovery_jobs SET busy=1,state='checking',error=NULL,updated_at=? WHERE id=?",(store.now(),job_id))
        else:
            stamp=store.now()
            con.execute("INSERT INTO crm_setter_discovery_jobs(id,candidate_id,payload,state,busy,idempotency_key,request_fingerprint,created_at,updated_at) VALUES(?,?,?,'checking',1,?,?,?,?)",
                        (job_id,candidate_id,json.dumps(details),key,fingerprint,stamp,stamp))
        con.execute('UPDATE crm_setter_workflows SET revision=revision+1,updated_at=? WHERE candidate_id=?',(store.now(),candidate_id))
        job=dict(con.execute('SELECT * FROM crm_setter_discovery_jobs WHERE id=?',(job_id,)).fetchone())
    phase='checking'
    try:
        if not job['zoom_id']:
            provider.free(details)
            phase='creating_zoom';_save_job(job_id,state=phase)
            zoom_id,zoom_url=provider.zoom(details)
            if not zoom_id or not zoom_url:raise booking.ProviderError('Zoom did not return a meeting. Check Zoom before retrying.',uncertain=True)
            zoom_url=_url(zoom_url,'Zoom URL')
            _save_job(job_id,zoom_id=str(zoom_id),zoom_url=zoom_url,state='zoom_created')
            job.update(zoom_id=str(zoom_id),zoom_url=zoom_url)
        phase='creating_calendar';_save_job(job_id,state=phase)
        event_id,event_url=provider.calendar(details,job_id,job['zoom_url'])
        if not event_id:raise booking.ProviderError('Calendar did not return the invitation. Review the provider before retrying.',uncertain=True)
        with store.connect() as con:
            _schema(con);con.execute('BEGIN IMMEDIATE')
            con.execute("UPDATE crm_setter_discovery_jobs SET event_id=?,event_url=?,state='complete',busy=0,error=NULL,uncertain=0,updated_at=? WHERE id=?",
                        (str(event_id),event_url or '',store.now(),job_id))
            row=con.execute('SELECT discovery FROM crm_setter_workflows WHERE candidate_id=?',(candidate_id,)).fetchone()
            discovery=json.loads(row['discovery']);discovery.update(scheduledAt=start.isoformat(),zoomUrl=job['zoom_url'])
            con.execute('UPDATE crm_setter_workflows SET discovery=?,revision=revision+1,updated_at=? WHERE candidate_id=?',
                        (json.dumps(discovery),store.now(),candidate_id))
            current=con.execute('SELECT stage FROM crm_employee_candidates WHERE id=?',(candidate_id,)).fetchone()
            if current['stage'] not in ('Trial','Hired','Not proceeding'):
                _employee_stage(con,candidate_id,'Interview booked','Discovery booked for '+local.strftime('%Y-%m-%d %H:%M')+' Vancouver. Zoom and Google Calendar invitation created.',
                    'Ten-minute discovery: '+local.strftime('%Y-%m-%d %H:%M')+' Vancouver. Join '+job['zoom_url'])
            return _load(con,candidate_id)
    except Exception as exc:
        uncertain=phase=='creating_zoom' and (not isinstance(exc,booking.ProviderError) or exc.uncertain)
        _save_job(job_id,state='review' if uncertain else 'failed',busy=0,uncertain=int(uncertain),
                  error='Provider outcome needs review before retrying.' if uncertain else 'Discovery booking could not be completed. Refresh and review the saved job before retrying.')
        raise booking.ProviderError('Provider outcome needs review before retrying. No duplicate booking was attempted.' if uncertain else 'Discovery booking could not be completed. Refresh to review its saved status.',uncertain=uncertain) from None
