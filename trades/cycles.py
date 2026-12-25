"""Operator-controlled cycles. Browser actions never run on the server."""
import json, secrets
from flask import request,abort,jsonify,session
from . import bp,authorized
from .store import db,now,excluded
PHASES=('Outreach','Check','Follow-up')
FIELDS=('what','why','improve','next','audit')

def setup(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS cycle_state(id INTEGER PRIMARY KEY, cycle INTEGER DEFAULT 0,
        phase INTEGER DEFAULT 0, token TEXT, start TEXT, cursor INTEGER);
    INSERT OR IGNORE INTO cycle_state(id) VALUES(1);
    CREATE TABLE IF NOT EXISTS cycle_log(id INTEGER PRIMARY KEY, cycle INTEGER, phase TEXT,
        started TEXT, finished TEXT, result TEXT, details TEXT, events TEXT);
    CREATE TABLE IF NOT EXISTS cycle_leads(report INTEGER, lead TEXT, PRIMARY KEY(lead, report));
    """)

def state(c):
    return dict(c.execute('select * from cycle_state where id=1').fetchone())

def start(c,number,phase):
    c.execute("""update cycle_state set token=?,cycle=?,phase=?,start=?,
        cursor=(select coalesce(max(rowid),0) from messages) where id=1""",
        (secrets.token_hex(16),number,phase,now()))

def events(c,s):
    if not s['token']:return []
    a=[dict(m) for m in c.execute("""select m.id,m.lead,m.side,l.name,m.status from messages m
        join leads l on m.lead=l.id where m.rowid>? and l.platform!='YouTube' and m.side!='note'
        and not exists(select 1 from settings where k='excluded:'||l.id)""",(s['cursor'],))]
    a.extend(dict(m) for m in c.execute("""select lead,'call' side,l.name,stage status from strategy_calls
        join leads l on lead=l.id where updated>=? and platform!='YouTube'
        and not exists(select 1 from settings where k='excluded:'||l.id)""",(s['start'],)))
    return a

def history(c,lead,before):
    q='select * from cycle_log where id<?'
    args=[before]
    if lead:
        q+=' and id in (select report from cycle_leads where lead=?)'
        args.append(lead)
    result=[]
    for row in c.execute(q+' order by id desc limit 30',args):
        r=dict(row)
        r['events']=[e for e in json.loads(r['events']) if (not lead or e['lead']==lead) and not excluded(c,e['lead'])]
        r['details']=json.loads(r['details'])
        result.append(r)
    return result

@bp.post('/cycles')
def cycles():
    if not authorized():abort(401)
    if not session.get('csrf') or request.headers.get('X-CSRF-Token')!=session['csrf']:abort(403)
    d=request.get_json()
    op=d.get('op')
    if op not in ('go','status','finish','hold','stop'):abort(400)
    with db() as c:
        setup(c)
        c.execute('begin immediate' if op!='status' else 'begin')
        s=state(c)
        if op=='go' and not s['token']:
            if c.execute("select 1 from sqlite_master where name='astra_night'").fetchone() and c.execute('select token from astra_night').fetchone()[0]:
                return jsonify('Turn Night off before starting a manual cycle.'),409
            start(c,s['cycle']+1,0)
        elif op in ('finish','hold','stop') and s['token']:
            if op!='stop' and d.get('token')!=s['token']:return jsonify('Stage changed. Refresh first.'),409
            report=d.get('report') or {}
            if op=='stop':report={'why':'Stopped by operator. Reconcile any pending browser action.'}
            elif not all(isinstance(report.get(k),str) and 0<len(report[k].strip())<=1200 for k in FIELDS):
                return jsonify('Fill all five report fields.'),400
            a=events(c,s)
            if op=='finish':
                if d.get('verified') is not True or d.get('events')!=a:return jsonify('Review current CRM changes and confirm the audit.'),409
                if any(e['status'] in ('Sending','Needs review') or (s['phase']==1 and e['side']=='out' and e['status']=='Sent') for e in a):
                    return jsonify('Unexpected or unresolved send. Hold this stage and reconcile.'),409
            result={'stop':'Stopped','hold':'Held','finish':'Operator verified'}[op]
            key=c.execute('insert into cycle_log values(NULL,?,?,?,?,?,?,?)',
                (s['cycle'],PHASES[s['phase']],s['start'],now(),result,json.dumps({k:report.get(k,'') for k in FIELDS}),json.dumps(a))).lastrowid
            c.executemany('insert into cycle_leads values(?,?)',[(key,l) for l in set(e['lead'] for e in a)])
            if op=='finish':start(c,s['cycle']+int(s['phase']==2),(s['phase']+1)%3)
            else:c.execute('update cycle_state set token=NULL,start=NULL')
        elif op in ('finish','hold'):return jsonify('No active cycle'),409
        s=state(c)
        return jsonify(running=bool(s['token']),stage=PHASES[s['phase']],cycle=s['cycle'],token=s['token'],
            started=s['start'],events=events(c,s),reports=history(c,d.get('lead'),d.get('before') or 2**62))
