"""The mock call on Michael's phone. The buyer and voice run on his Mac, so the phone leaves a job here and the Mac picks it up.
Everything stays in memory: the CRM runs as one process and nothing from a practice call is stored. Only a paired phone can use it."""
from . import bp,authorized,matches
from .store import db,excluded
from flask import request,session,jsonify,abort
import secrets,threading,time
OPS={'start','talk','rest','say','review','hang'}
lock=threading.Condition();jobs={};seen=0.0

def tidy():
    for k in [k for k,j in jobs.items() if time.time()-j['at']>180]:del jobs[k]
def paired():return matches('phone',request.cookies.get('trades_phone'))

@bp.post('/mock/pair')
def mock_pair():
    if not authorized():abort(401)
    d=request.get_json(silent=True);key=d.get('key') if isinstance(d,dict) else None
    if not isinstance(key,str) or not matches('phone',key):return jsonify('That link is not right.'),403
    r=jsonify(True);r.set_cookie('trades_phone',key,max_age=86400*365,path='/trades/mock',secure=not request.host.startswith('127.0.0.1'),httponly=True,samesite='Strict');return r

@bp.get('/mock/ready')
def mock_ready():
    if not authorized():abort(401)
    return jsonify(paired=paired(),mac=time.time()-seen<30)

@bp.post('/mock/ask')
def mock_ask():
    if not authorized():abort(401)
    if not paired():return jsonify('This phone is not set up for mock calls yet.'),403
    if (request.content_length or 0)>120000:abort(413)
    d=request.get_json(silent=True)
    if not isinstance(d,dict) or d.get('op') not in OPS or not isinstance(d.get('data'),dict):abort(400)
    if d['op']=='start':
        lid=d['data'].get('lead')
        with db() as c:
            if not isinstance(lid,str) or excluded(c,lid) or not c.execute("select 1 from settings where k=?",('brief:'+lid,)).fetchone():return jsonify('Pick an Active Prospect.'),400
    with lock:
        tidy()
        if len(jobs)>=8:return jsonify('Too much at once. Try again.'),429
        jid=secrets.token_hex(12);jobs[jid]=dict(op=d['op'],data=d['data'],at=time.time(),taken=False,done=False,result=None);lock.notify_all()
    return jsonify(id=jid)

@bp.get('/mock/answer/<jid>')
def mock_answer(jid):
    if not authorized() or not paired():abort(401)
    end=time.time()+8
    with lock:
        while True:
            j=jobs.get(jid)
            if not j:abort(404)
            if j['done']:del jobs[jid];return jsonify(done=True,**j['result'])
            left=end-time.time()
            if left<=0:return jsonify(done=False)
            lock.wait(left)

# The Mac side. A short wait keeps the few server threads free.
@bp.get('/mock/next')
def mock_next():
    global seen
    if not matches('worker',request.headers.get('X-Trades-Key')):abort(403)
    session.setdefault('csrf',secrets.token_hex(24))
    end=time.time()+(8 if request.args.get('wait')=='1' else 0)
    with lock:
        seen=time.time();tidy()
        while True:
            for k,j in jobs.items():
                if not j['taken']:j['taken']=True;return jsonify(csrf=session['csrf'],job=dict(id=k,op=j['op'],data=j['data']))
            left=end-time.time()
            if left<=0:return jsonify(csrf=session['csrf'],job=None)
            lock.wait(left)

@bp.post('/mock/done')
def mock_done():
    if not matches('worker',request.headers.get('X-Trades-Key')):abort(403)
    d=request.get_json()
    if not isinstance(d.get('result'),dict):abort(400)
    with lock:
        j=jobs.get(d.get('id'))
        if j:j.update(done=True,result={k:v for k,v in d['result'].items() if k!='done'});lock.notify_all()
    return jsonify(True)
