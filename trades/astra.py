"""Append-only report ledger. Worker-authenticated native inbound sync. No sends."""
import json, re, datetime as dt, calendar
from urllib.parse import urlsplit
from flask import request,abort,jsonify,session,send_from_directory
from . import bp,authorized,root
from .store import db,now,excluded
from .prospect_rules import cleaning_business
from .cycles import setup,state,PHASES

def key(s):
    return s.strip().lower().split('?utm_')[0].rstrip('/').removeprefix('https://').removeprefix('www.')

def valid_url(url,platform):
    try:
        u=urlsplit(url)
        return u.scheme=='https' and u.hostname in [platform.lower()+'.com','www.'+platform.lower()+'.com','m.'+platform.lower()+'.com'] and bool(u.path.strip('/'))
    except ValueError:return False

def screen(r,today):
    if cleaning_business(r):return 'Cleaning business excluded'
    month=today.month-6
    year=today.year-int(month<=0)
    month=month if month>0 else month+12
    cutoff=dt.date(year,month,min(today.day,calendar.monthrange(year,month)[1]))
    if r.get('platform') not in ('Instagram','Facebook'):return 'Research · confirm social identity' if r.get('assessment')=='research' else 'Unverified social identity'
    if not all(valid_url(r.get(k,''),r['platform']) for k in ('profile','source','launch_url')):return 'Missing social evidence'
    if r.get('country') not in ('Canada','USA','Australia') or not r.get('location'):return 'Geography unclear'
    if re.search(r'campbell river|court[e]?nay|courtney|comox|cumberland',r['location'],re.I):return 'Regional review required'
    if not all(r.get(k) for k in ('owner','trade','pain','launch_evidence','name')):return 'Incomplete buyer evidence'
    try:
        launch=dt.date.fromisoformat(r['launch'])
        pain=dt.date.fromisoformat(r['pain_date'])
    except (KeyError,ValueError):return 'Dates missing'
    if not today-dt.timedelta(days=90)<=pain<=today:return 'Problem outside 90 days'
    if not cutoff<=launch<=today:return 'Launch or active prelaunch evidence outside six months'
    if r.get('reason')=='Excluded or previous contact':return 'Excluded or previous contact'
    if r.get('assessment')!='candidate':return 'Model hold'
    return ''

def ledger(c):
    setup(c)
    c.executescript("""
    CREATE TABLE IF NOT EXISTS astra_runs(id TEXT PRIMARY KEY, created TEXT, cycle INTEGER, meta TEXT);
    CREATE TABLE IF NOT EXISTS astra_rows(run TEXT,n INTEGER,profile TEXT,lead TEXT,finding TEXT,reason TEXT, PRIMARY KEY(run,n));
    CREATE INDEX IF NOT EXISTS astra_profiles ON astra_rows(profile);
    CREATE TABLE IF NOT EXISTS astra_events(run TEXT,n INTEGER,stamp TEXT,decision TEXT,note TEXT,proof TEXT,lead TEXT,evidence TEXT);
    CREATE INDEX IF NOT EXISTS astra_history ON astra_events(run,n);
    CREATE UNIQUE INDEX IF NOT EXISTS astra_proofs ON astra_events(proof) WHERE proof!='';
    """)

def check(x):
    if not x:abort(400)

def clean(row):
    check(isinstance(row,dict) and len(row)<=45 and all(len(k)<64 and isinstance(v,str) and len(v)<=6000 for k,v in row.items()))
    return {k:v.strip() for k,v in row.items()}

def native_check(c,d):
    """Add only verified inbound deltas and the associated report atomically."""
    from . import matches
    if not matches('worker',request.headers.get('X-Trades-Key')):abort(403)
    fb=d['op']=='facebook_check'
    platform={'facebook_check':'Facebook','instagram_check':'Instagram','x_check':'X','youtube_check':'YouTube'}[d['op']]
    public=platform in ('X','YouTube')
    pattern=r'https://www\.facebook\.com/messages/(?:e2ee/)?t/[0-9]+/' if fb else r'https://www\.instagram\.com/direct/t/[0-9]+/'
    if platform=='YouTube':pattern=r'https://www\.youtube\.com/watch\?v=[\w-]{11}&lc=[\w-]+(?:\.[\w-]+)?'
    if platform=='X':pattern=r'https://x\.com/MackrellMickey/status/[0-9]+'
    check(d['meta']['kind']=='Check' and d['meta']['platform']==platform)
    check(not any(d.get(k) for k in ('night','crm_snapshot','token')))
    check(d['rows'] and len(d['rows'])<=2000)
    for r in d['rows']:
        lead=r['lead']
        check(c.execute("select 1 from leads where id=? and platform=?",(lead,platform)).fetchone())
        check(not excluded(c,lead))
        incoming=r.pop('new',[])
        check(isinstance(incoming,list) and not r.get('inbound'))
        r['inbound']=''
        if r.get('coverage')!='opened':
            check(not incoming)
            continue
        check(re.fullmatch(pattern,r['thread']))
        if public:
            check(c.execute("select 1 from messages where lead=? and side='out' and url=?",(lead,r['thread'])).fetchone())
        if fb:
            check(not c.execute("select 1 from messages where lead!=? and rtrim(url,'/') in (?,?)",(lead,*['https://www.facebook.com/messages/'+path+r['thread'].split('/')[-2] for path in ('t/','e2ee/t/')])).fetchone())
        if not public:check(c.execute("select 1 from messages where lead=? and rtrim(url,'/')=?",(lead,r['thread'][:-1])).fetchone())
        last=c.execute("select id from messages where lead=? order by rowid desc limit 1",(lead,)).fetchone()
        if not last or last[0]!=r['last_id']:abort(409)
        ids=[]
        for msg in incoming:
            mid=msg['id']
            check(re.fullmatch('[a-f0-9]{24}',mid) and isinstance(msg['body'],str) and 0<len(msg['body'])<=10000)
            if c.execute('select 1 from messages where id=?',(mid,)).fetchone():abort(409)
            url=r['thread']
            if public:
                url=msg['url']
                if platform=='YouTube':
                    check(re.fullmatch(pattern,url) and url.startswith(r['thread'].split('&lc=')[0]+'&lc='+r['thread'].split('&lc=')[1].split('.')[0]+'.'))
                else:
                    handle=c.execute('select profile from leads where id=?',(lead,)).fetchone()[0].rstrip('/')
                    check(re.fullmatch(r'https://x\.com/[a-zA-Z0-9_]{1,15}/status/[0-9]+',url) and url.lower().startswith(handle.lower()+'/status/'))
                if c.execute('select 1 from messages where url=?',(url,)).fetchone():abort(409)
            c.execute('insert into messages values(?,?,?,?,?,?,?,?,?)',(mid,lead,'in',msg['body'],r['observed'],'Received',url,last[0],platform+' native Check · observation time · '+mid))
            ids.append(mid)
            if public:last=(mid,)
        r['inbound']=' '.join(ids)
    create(c,d,native=True)

def create(c,d,native=False):
    meta=clean(d['meta'])
    rid=d['id']
    check(re.fullmatch('[a-zA-Z0-9_-]{6,80}',rid))
    kind=meta['kind']
    check(kind in ('Qualification','Check','Follow-up'))
    check(all(meta.get(k) for k in ['method','model','prompt','started','finished']))
    a,b=[dt.datetime.fromisoformat(meta[k]) for k in ('started','finished')]
    check(a.tzinfo and b.tzinfo and 0<(b-a).total_seconds()<=172800 and b<=dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=2))
    today=b.astimezone(dt.timezone(dt.timedelta(hours=-7))).date()
    meta['minutes']=str(round((b-a).total_seconds()/60,3))
    check(float(meta['minutes'])>0)
    check(isinstance(d['rows'],list) and len(d['rows'])<=2000)
    if c.execute('select 1 from astra_runs where id=?',(rid,)).fetchone():abort(409)
    s=state(c)
    meta.pop('night_start',None)
    snapshot=d.get('crm_snapshot') is True
    if snapshot:
        check(kind=='Check' and not d.get('night') and not d.get('token'))
        meta.update(method='CRM snapshot · private inboxes unchecked',scope='Hosted CRM only. No platform coverage.')
        meta['snapshot']='yes'
    elif d.get('night'):
        from .night import current
        if kind!='Qualification' or current(c)['token']!=d['night'] or s['token']:abort(409)
        meta['night_start']=current(c)['started']
    elif d.get('token'):
        if s['token']!=d['token'] or PHASES[s['phase']]!={'Qualification':'Outreach'}.get(kind,kind):abort(409)
    elif s['token'] and not native:abort(409)
    c.execute('insert into astra_runs values(?,?,?,?)',(rid,now(),s['cycle'] if s['token'] and not snapshot and not native else None,json.dumps(meta)))
    known={key(l['profile'] or '') for l in c.execute('select profile from leads')}
    names={l[0].strip().casefold() for l in c.execute('select name from leads') if l[0]}
    seen=set()
    for n,item in enumerate(d['rows'],1):
        r=clean(item)
        check(not set(r).intersection({'Name','Status','Review','Hold','Lead','Row','_row','Session'}))
        p=key(r.get('profile',''))
        lead=r.get('lead','')
        reason=''
        if kind=='Qualification':
            check(not lead)
            reason=screen(r,today)
            if (p and p in known) or r.get('name','').casefold() in names:reason='Existing CRM identity'
            if p and (p in seen or c.execute("select 1 from astra_rows where profile=? and reason=''",(p,)).fetchone()):reason='Repeated profile'
            seen.add(p)
        else:
            l=c.execute("select * from leads where id=? and (platform!='YouTube' or ?)",(lead,native)).fetchone()
            check(l and not excluded(c,lead) and lead not in seen)
            seen.add(lead)
            r.update(name=l['name'],platform=l['platform'],profile=l['profile'] or '')
            p=key(r['profile'])
            if kind=='Check':
                if snapshot:
                    r['coverage']='CRM only'
                    latest=c.execute('select id from messages where lead=? order by rowid desc limit 1',(lead,)).fetchone()
                    if not latest or r.get('last_id')!=latest[0]:abort(409)
                if r.get('coverage')!='opened':reason='Unverified coverage'
                ids=r.get('inbound','').split()
                if len(ids)!=len(set(ids)):abort(400)
                for mid in ids:
                    check(c.execute("select 1 from messages where lead=? and id=? and side='in'",(lead,mid)).fetchone())
                if not ids and not reason:reason='No new messages'
            elif r.get('eligibility')!='review':reason=r.get('eligibility') or 'Hold'
        c.execute('insert into astra_rows values(?,?,?,?,?,?)',(rid,n,p,lead,json.dumps(r),reason))

def eligible_action(msg,meta):
    if not msg or not msg['status'] or re.search(r'^(manual reply|sending|needs review|queued|cancelled|waiting|draft|held|pending|failed|unconfirmed)',msg['status'],re.I):return False
    try:return dt.datetime.fromisoformat(msg['stamp'].replace('Z','+00:00'))>=dt.datetime.fromisoformat(meta['started'])
    except (TypeError,ValueError,AttributeError):return False

def review(c,d):
    rid,n=d['id'],d['n']
    row=c.execute('select * from astra_rows where run=? and n=?',(rid,n)).fetchone()
    check(row)
    prior=c.execute('select * from astra_events where run=? and n=? order by rowid',(rid,n)).fetchall()
    if len(prior)!=d['version'] or (prior and prior[-1]['proof']):abort(409)
    decision=d['decision']
    check(decision in ['Verified','Rejected','Held','Recorded'])
    note=d['note'].strip()
    check(0<len(note)<=1200)
    proof=''
    lead=row['lead']
    if lead:check(not excluded(c,lead))
    evidence={}
    if decision=='Verified':
        if not lead:check(not cleaning_business(json.loads(row['finding'])))
        check(d.get('audit') is True)
        if row['reason'] not in ('','Model hold'):
            check(not lead and row['reason'] not in ('Repeated profile','Existing CRM identity','Excluded or previous contact','Regional review required'))
            evidence=clean(d.get('evidence'))
            check(evidence.get('platform') in ('Instagram','Facebook'))
            if row['profile']:check(key(evidence['profile'])==row['profile'])
            check(not screen(dict(evidence,assessment='candidate'),dt.datetime.now(dt.timezone(dt.timedelta(hours=-7))).date()))
            if c.execute("select 1 from astra_rows r join astra_events e on e.run=r.run and e.n=r.n where r.profile=? and e.decision in ('Verified','Recorded') and (r.run!=? or r.n!=?)",(key(evidence['profile']),rid,n)).fetchone():abort(409)
            c.execute('update astra_rows set profile=? where run=? and n=?',(key(evidence['profile']),rid,n))
            row=c.execute('select * from astra_rows where run=? and n=?',(rid,n)).fetchone()
        if row['reason']=='Model hold':
            check(json.loads(row['finding']).get('reason')!='Excluded or previous contact')
        if not lead:
            if any(key(x[0] or '')==row['profile'] for x in c.execute('select profile from leads')):abort(409)
    if decision=='Recorded':
        check(prior and prior[-1]['decision']=='Verified')
        proof=d['proof']
        msg=c.execute("""select m.*,l.profile,l.platform from messages m join leads l on m.lead=l.id
        where m.id=? and m.side='out' and l.platform!='YouTube'""",(proof,)).fetchone()
        check(eligible_action(msg,json.loads(c.execute('select meta from astra_runs where id=?',(rid,)).fetchone()[0])))
        check(msg and not excluded(c,msg['lead']) and msg['status'] not in ('Sending','Needs review','Queued','Cancelled','Waiting for Mac','Draft'))
        check(msg['lead']==lead if lead else key(msg['profile'] or '')==row['profile'])
        check(d.get('audit') is True and msg['body']==d['body'])
        if c.execute('select 1 from astra_events where proof=?',(proof,)).fetchone():abort(409)
        lead=msg['lead']
    c.execute('insert into astra_events values(?,?,?,?,?,?,?,?)',(rid,n,now(),decision,note,proof,lead,json.dumps(evidence)))

def read(c,rid):
    run=c.execute('select * from astra_runs where id=?',(rid,)).fetchone()
    if not run:abort(404)
    items=[]
    kind=json.loads(run['meta'])['kind']
    for row in c.execute('select * from astra_rows where run=? order by n',(rid,)):
        events=[dict(x) for x in c.execute('select * from astra_events where run=? and n=? order by rowid',(rid,row['n']))]
        for event in events:event['evidence']=json.loads(event['evidence'])
        lead=events[-1]['lead'] if events else row['lead']
        if lead and excluded(c,lead):continue
        finding=json.loads(row['finding'])
        status=events[-1]['decision'] if events else ('Held' if row['reason'] else 'Pending')
        options=[]
        if status=='Verified':
            start=json.loads(run['meta'])['started']
            for x in c.execute("""select m.*,l.profile from messages m join leads l on l.id=m.lead
                where m.side='out' and (m.lead=? or ?='') and l.platform!='YouTube'""",(lead,lead)):
                if not lead and key(x['profile'] or '')!=row['profile']:continue
                if excluded(c,x['lead']) or not eligible_action(x,json.loads(run['meta'])):continue
                try:
                    if dt.datetime.fromisoformat(x['stamp'].replace('Z','+00:00'))<dt.datetime.fromisoformat(start):continue
                except (ValueError,TypeError):continue
                if x['status'] in ('Queued','Draft','Cancelled','Needs review','Sending','Waiting for Mac'):continue
                options.append(dict(id=x['id'],stamp=x['stamp'],body=x['body']))
        if status=='Recorded':
            m=c.execute('select body,stamp,status from messages where id=?',(events[-1]['proof'],)).fetchone()
            if m:events[-1]['message']=dict(m)
        if any(e['evidence'] for e in events):
            finding['reviewed_evidence']=json.dumps(next(e['evidence'] for e in reversed(events) if e['evidence']),ensure_ascii=False)
        if kind=='Check':
            finding['messages']='\n'.join(c.execute('select body from messages where id=?',(i,)).fetchone()[0] for i in finding.get('inbound','').split())
        items.append(dict(n=row['n'],finding=finding,events=events,status=status,reason=row['reason'],lead=lead,options=options))
    return dict(id=rid,created=run['created'],cycle=run['cycle'],meta=json.loads(run['meta']),rows=items)

@bp.get('/reports.js')
def report_script():
    if not authorized():abort(401)
    return send_from_directory(root,'reports.js')

@bp.post('/reports')
def reports():
    if not authorized():abort(401)
    if not session.get('csrf') or request.headers.get('X-CSRF-Token')!=session['csrf']:abort(403)
    d=request.get_json()
    try:
        with db() as c:
            ledger(c)
            c.execute('begin immediate' if d['op'] in ('create','review','instagram_check','facebook_check','x_check','youtube_check') else 'begin')
            if d['op']=='list':
                runs=[]
                for x in c.execute('select * from astra_runs order by rowid desc'):
                    stats=dict(c.execute("""select status,count(*) from (select coalesce(
                    (select decision from astra_events e where e.run=r.run and e.n=r.n order by rowid desc limit 1),
                    case when reason='' then 'Pending' else 'Held' end) status from astra_rows r where run=?) group by status""",(x['id'],)))
                    runs.append(dict(id=x['id'],meta=json.loads(x['meta']),stats=stats,cycle=x['cycle']))
                return jsonify(runs)
            if d['op'] in ('instagram_check','facebook_check','x_check','youtube_check'):native_check(c,d)
            elif d['op']=='create':create(c,d)
            elif d['op']=='review':review(c,d)
            elif d['op']!='read':abort(400)
            return jsonify(read(c,d['id']))
    except (KeyError,TypeError,ValueError,AttributeError):abort(400)
