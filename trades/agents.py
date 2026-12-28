"""Agents tab. Agents on Michael's Mac read the CRM and leave drafts here. Nothing in this file sends or queues a message."""
from . import bp,root,authorized,matches
from .store import now,db,excluded
from flask import request,abort,session,jsonify,send_from_directory
import datetime,hashlib,json

AGENTS=('qualification','followup','outreach','systems')
EVERY=(30,60,120,240)
STALL=20*60   # a run with no news for this long is treated as dead
LIMITS=dict(name=120,url=400,title=160,why=1200,body=5000)

def setup(c):
    c.executescript("""create table if not exists agent_state(agent text primary key,enabled integer default 1,running text,finished text,ok integer,detail text default '',calls integer default 0,requested text);
    create table if not exists agent_items(id text primary key,agent text,lead text,after text,name text,url text,title text,why text,body text,facts text,status text,created text,decided text);
    create table if not exists agent_loop(id integer primary key,enabled integer default 0,changed text default '',every integer default 60,heartbeat text,cycle text,detail text default '');
    insert or ignore into agent_loop(id) values(1);""")
    for a in AGENTS:c.execute('insert or ignore into agent_state(agent) values(?)',(a,))
    c.commit()

def age(stamp):
    return (datetime.datetime.now(datetime.timezone.utc)-datetime.datetime.fromisoformat(stamp)).total_seconds() if stamp else float('inf')

def state(c,worker=False):
    loop=dict(c.execute('select * from agent_loop where id=1').fetchone())
    loop['enabled']=bool(loop['enabled']);loop['live']=age(loop['heartbeat'])<150
    agents=[dict(r,enabled=bool(r['enabled']),running=r['running'] if age(r['running'])<STALL else None)
        for r in sorted(c.execute('select * from agent_state'),key=lambda r:AGENTS.index(r['agent']) if r['agent'] in AGENTS else 99) if r['agent'] in AGENTS]
    out=dict(loop=loop,agents=agents)
    if worker:
        out['seen']=[r[0] for r in c.execute("select agent||'|'||lead||'|'||after from agent_items")]
        out['facts']={r['lead']:dict(json.loads(r['facts']),after=r['after']) for r in c.execute("select lead,after,facts from agent_items where agent='qualification' and lead!='' order by rowid")}
        out['items']={a:dict(c.execute('select status,count(*) from agent_items where agent=? group by status',(a,)).fetchall()) for a in AGENTS}
        return out
    # The newest message on the lead decides whether a draft still fits the conversation.
    latest={r['lead']:r['id'] for r in c.execute('select lead,id from messages order by rowid')}
    parents={r['lead']:r['id'] for r in c.execute("select lead,id from messages where side='in' order by rowid")}
    known={r[0] for r in c.execute('select id from leads')}
    items=[]
    for r in c.execute("select * from agent_items where status in ('New','Note','Dismissed') or (status='Used' and decided>=?) order by rowid desc",
            ((datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(days=2)).isoformat(),)):
        if r['lead'] and (r['lead'] not in known or excluded(c,r['lead'])):continue
        x=dict(r,facts=json.loads(r['facts']))
        x['stale']=bool(r['lead'] and latest.get(r['lead'])!=r['after']);x['parent']=parents.get(r['lead'],'')
        items.append(x)
    out['items']=items
    return out

@bp.get('/agents.js')
def agents_script():
    if not authorized():abort(401)
    return send_from_directory(root,'agents.js')

@bp.get('/overview.js')
def overview_script():
    if not authorized():abort(401)
    return send_from_directory(root,'overview.js')

@bp.post('/agents')
def agents():
    if not authorized():abort(401)
    if not session.get('csrf') or request.headers.get('X-CSRF-Token')!=session['csrf']:abort(403)
    d=request.get_json(silent=True)
    if not isinstance(d,dict):abort(400)
    op=d.get('op')
    with db() as c:
        setup(c);c.execute('begin immediate')
        if op=='loop':
            if type(d.get('on')) is not bool or d.get('every',60) not in EVERY:abort(400)
            if d.get('changed')!=c.execute('select changed from agent_loop').fetchone()[0]:return jsonify('The loop changed. Check it and try again.'),409
            c.execute("update agent_loop set enabled=?,every=?,changed=?,cycle=case when ? then null else cycle end",(d['on'],d.get('every',60),now(),d['on']))
            if not d['on']:c.execute('update agent_state set requested=null')
        elif op in ('agent','run'):
            if d.get('agent') not in AGENTS:abort(400)
            if op=='run':c.execute('update agent_state set requested=? where agent=?',(now(),d['agent']))
            else:
                if type(d.get('on')) is not bool:abort(400)
                c.execute('update agent_state set enabled=? where agent=?',(d['on'],d['agent']))
        elif op=='decide':
            if d.get('status') not in ('New','Used','Dismissed') or not isinstance(d.get('id'),str):abort(400)
            if not c.execute("update agent_items set status=?,decided=? where id=? and status in ('New','Used','Dismissed')",(d['status'],now(),d['id'])).rowcount:
                return jsonify('That draft was replaced by a newer one.'),409
        elif op!='status':abort(400)
        return jsonify(state(c))

@bp.post('/agents/worker')
def agents_worker():
    if not matches('worker',request.headers.get('X-Trades-Key')):abort(403)
    d=request.get_json();op=d.get('op')
    with db() as c:
        setup(c);c.execute('begin immediate')
        c.execute('update agent_loop set heartbeat=?',(now(),))
        if op=='pulse':
            if 'detail' in d:c.execute('update agent_loop set detail=?',(str(d['detail'])[:240],))
        elif op=='cycle':c.execute('update agent_loop set cycle=?',(now(),))
        elif op in ('begin','finish','item'):
            a=d.get('agent')
            if a not in AGENTS:abort(400)
            if op=='begin':
                if any(age(r[0])<STALL for r in c.execute('select running from agent_state')):return jsonify('An agent is already running.'),409
                c.execute("update agent_state set running=?,requested=null,detail='Working' where agent=?",(now(),a))
            elif op=='finish':
                c.execute('update agent_state set running=null,finished=?,ok=?,detail=?,calls=calls+? where agent=?',(now(),bool(d['ok']),str(d['detail'])[:300],int(d.get('calls',0)),a))
            else:
                v={k:d.get(k,'') for k in LIMITS};lead,after=d.get('lead',''),d.get('after','')
                if not all(isinstance(x,str) for x in [*v.values(),lead,after]) or any(len(v[k])>n for k,n in LIMITS.items()):abort(400)
                if not v['title'].strip() or not after or not isinstance(d.get('facts',{}),dict) or d.get('status','New') not in ('New','Note'):abort(400)
                if v['url'] and not v['url'].startswith('https://'):abort(400)
                if lead:
                    if excluded(c,lead):abort(409)
                    m=c.execute('select id from messages where lead=? order by rowid desc limit 1',(lead,)).fetchone()
                    if not m or m['id']!=after:return jsonify('Conversation changed.'),409
                elif a!='systems':abort(400)
                key=hashlib.sha256('|'.join((a,lead,after,'' if lead else v['title'])).encode()).hexdigest()[:24]
                fresh=not c.execute('select 1 from agent_items where id=?',(key,)).fetchone()
                if fresh:
                    if lead:c.execute("update agent_items set status='Replaced' where agent=? and lead=? and status in ('New','Note')",(a,lead))
                    c.execute('insert into agent_items values(?,?,?,?,?,?,?,?,?,?,?,?,?)',(key,a,lead,after,v['name'],v['url'],v['title'],v['why'],v['body'],json.dumps(d.get('facts',{})),d.get('status','New'),now(),now()))
                c.execute('update agent_state set running=? where agent=? and running is not null',(now(),a))
        else:abort(400)
        return jsonify(state(c,True))
