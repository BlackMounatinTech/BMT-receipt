from flask import Blueprint,request,session,jsonify,abort,render_template,send_from_directory
from pathlib import Path
import hashlib,hmac,secrets,time
from .store import db,snapshot,queue,now
bp=Blueprint('trades',__name__,url_prefix='/trades',template_folder='.')
root=Path(__file__).parent

def matches(name,value):
    return bool(value and hmac.compare_digest(hashlib.sha256(value.encode()).hexdigest(),(root/(name+'.sha256')).read_text().strip()))

def authorized():
    return session.get('trades_exp',0)>time.time() or (session.get('outreach_operator') and not session.get('trades_signed_out'))

@bp.after_request
def private(r):
    r.headers['Cache-Control']='private,no-store'
    r.headers['X-Frame-Options']='DENY'
    r.headers['Referrer-Policy']='no-referrer'
    r.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    return r

@bp.get('/')
def index():
    session.setdefault('csrf',secrets.token_hex(24))
    return render_template('trades_inbox.html' if authorized() else 'trades_login.html',csrf=session['csrf'])

@bp.get('/app.js')
def script():
    if not authorized():abort(401)
    return send_from_directory(root,'app.js')

@bp.get('/login.js')
def loginjs():return send_from_directory(root,'login.js')

@bp.post('/login')
def login():
    code=request.get_json().get('code')
    if not isinstance(code,str) or not matches('access_code',code):return jsonify('Invalid access code'),401
    session['trades_exp']=time.time()+86400*7
    session.permanent=True
    return jsonify(True)

@bp.post('/logout')
def logout():
    session.pop('trades_exp',None);session['trades_signed_out']=True
    return jsonify(True)

@bp.get('/api')
def api():
    if not authorized():abort(401)
    with db() as c:return jsonify(snapshot(c))

@bp.post('/queue')
@bp.post('/cancel')
def change():
    if not authorized():abort(401)
    d=request.get_json()
    try:
        with db() as c:
            if request.endpoint=='trades.change' and request.path.endswith('/queue'):queue(c,d)
            elif not c.execute("delete from messages where id=? and status in ('Queued','Waiting for Mac')",(d['id'],)).rowcount:raise ValueError('Already claimed.')
    except (KeyError,ValueError,TypeError,AttributeError) as e:return jsonify(str(e)),400
    return jsonify(True)

@bp.post('/worker')
def worker():
    if not matches('worker',request.headers.get('X-Trades-Key')):abort(403)
    d=request.get_json();op=d['op']
    with db() as c:
        c.execute('begin immediate')
        if op=='import':
            for r in d['rows']:
                c.execute('insert or ignore into leads values(?,?,?,?,?,?)',tuple(r[k] for k in ('id','name','platform','profile','trade','location')))
                for m in r['messages']:
                    if m['lead']!=r['id']:abort(400)
                    c.execute('insert or ignore into messages values(?,?,?,?,?,?,?,?,?)',tuple(m[k] for k in ('id','lead','side','body','stamp','status','url','parent','proof')))
        elif op=='claim':
            if not c.execute("update messages set status='Sending' where id=? and status='Queued'",(d['id'],)).rowcount:abort(409)
        elif op in ('sent','hold'):
            if not d['proof'].strip():abort(400)
            if not c.execute("update messages set status=?,proof=? where id=? and status='Sending'",('Sent' if op=='sent' else 'Needs review',d['proof'],d['id'])).rowcount:abort(409)
        elif op!='read':abort(400)
        return jsonify(snapshot(c))

@bp.post('/dispatch')
def dispatch():
    if not authorized():abort(401)
    ids=request.get_json().get('ids')
    if not isinstance(ids,list) or not ids or not all(isinstance(x,str) for x in ids):return jsonify('No queued replies.'),400
    with db() as c:
        c.execute('begin immediate')
        live=[r[0] for r in c.execute("select id from messages where status='Queued'")]
        if sorted(ids)!=sorted(live):return jsonify('Queue changed. Review and press Send again.'),409
        c.execute("update messages set status='Waiting for Mac' where status='Queued'")
        return jsonify(len(live))

@bp.get('/mac')
def mac():
    if not authorized():abort(401)
    with db() as c:
        r=c.execute("select v from settings where k='mac'").fetchone()
        return jsonify(bool(r and time.time()-float(r[0])<90))

@bp.get('/wake')
def wake():
    if not matches('worker',request.headers.get('X-Trades-Key')):abort(403)
    session.setdefault('csrf',secrets.token_hex(24))
    with db() as c:
        c.execute("insert or replace into settings values('mac',?)",(time.time(),))
        browser=request.headers.get('X-Trades-Browser','unknown')
        if browser in ('blocked','unknown','checking','ready'):
            c.execute("insert or replace into settings values('browser',?)",(browser,))
        pending=c.execute("select 1 from messages where status='Waiting for Mac' limit 1").fetchone()
        return jsonify(csrf=session['csrf'],pending=bool(pending))

@bp.post('/next')
def next_message():
    if not matches('worker',request.headers.get('X-Trades-Key')):abort(403)
    with db() as c:
        c.execute('begin immediate')
        r=c.execute("""select m.id,l.name,l.platform,l.profile,m.url,p.body as original,p.stamp as original_date,m.body as approved
            from messages m join leads l on l.id=m.lead join messages p on p.id=m.parent and p.lead=m.lead and p.side='in'
            where m.status='Waiting for Mac' and m.side='out' order by m.rowid limit 1""").fetchone()
        if not r:return jsonify(None)
        c.execute("update messages set status='Sending' where id=?",(r['id'],))
        return jsonify(dict(r))

@bp.post('/stage')
def stage():
    if not authorized():abort(401)
    d=request.get_json()
    if not isinstance(d,dict) or not isinstance(d.get('lead'),str) or type(d.get('cold')) is not bool:
        return jsonify('Invalid lead.'),400
    with db() as c:
        c.execute('begin immediate')
        latest=c.execute("select id from messages where lead=? and side='in' order by rowid desc limit 1",(d['lead'],)).fetchone()
        if not latest or latest['id']!=d.get('lastReply'):
            return jsonify('Conversation changed. Review the latest reply first.'),409
        k='cold:'+d['lead']
        if d['cold']:
            c.execute('insert or replace into settings values(?,?)',(k,latest['id']))
        else:
            c.execute('delete from settings where k=?',(k,))
    return jsonify(True)

@bp.get('/sender')
def sender():
    if not authorized():abort(401)
    with db() as c:
        state=dict(c.execute("select k,v from settings where k in ('mac','browser')"))
        return jsonify(state.get('browser','unknown') if time.time()-float(state.get('mac',0))<90 else 'offline')

@bp.post('/manual')
def manual():
    if not authorized():abort(401)
    d=request.get_json()
    if not isinstance(d,dict) or not isinstance(d.get('id'),str):abort(400)
    with db() as c:
        c.execute('begin immediate')
        if d.get('action')=='take':
            changed=c.execute("""update messages set status='Manual reply' where id=? and side='out'
                and status in ('Waiting for Mac','Queued')""",(d['id'],)).rowcount
        elif d.get('action')=='confirm':
            changed=c.execute("""update messages set status='Sent manually',proof='Confirmed by owner' where id=?
                and side='out' and status='Manual reply'""",(d['id'],)).rowcount
        else:abort(400)
        if not changed:return jsonify('Status changed. Check the original thread before sending.'),409
    return jsonify(True)
