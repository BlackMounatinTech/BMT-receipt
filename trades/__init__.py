from flask import Blueprint,request,session,jsonify,abort,render_template,send_from_directory
from pathlib import Path
import hashlib,hmac,secrets,time,re
from .store import db,snapshot,queue,now,excluded,set_category,promote,set_brief,set_plan,set_client
bp=Blueprint('trades',__name__,url_prefix='/trades',template_folder='.')
root=Path(__file__).parent

def matches(name,value):
    return bool(value and hmac.compare_digest(hashlib.sha256(value.encode()).hexdigest(),(root/(name+'.sha256')).read_text().strip()))

def authorized():
    return session.get('trades_exp',0)>time.time() or (session.get('outreach_operator') and not session.get('trades_signed_out'))

@bp.after_request
def private(r):
    r.headers['X-Robots-Tag']='noindex, nofollow, noarchive'
    r.headers['Cache-Control']='private,no-store'
    r.headers['X-Frame-Options']='DENY'
    r.headers['Referrer-Policy']='no-referrer'
    r.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    return r

@bp.get('/')
def index():
    session.setdefault('csrf',secrets.token_hex(24))
    session['trades_exp']=time.time()+86400*7
    return render_template('trades_inbox.html',csrf=session['csrf'])

@bp.get('/app.js')
def script():
    if not authorized():abort(401)
    return send_from_directory(root,'app.js')

@bp.get('/call_script.js')
def call_script():
    if not authorized():abort(401)
    return send_from_directory(root,'call_script.js')

# Michael's phone page for practicing and doing calls. It reads the CRM and never changes it.
@bp.get('/phone')
def phone():
    # Opens the same way the CRM page does. A redirect here would loop when the link is tapped on another site.
    session['trades_exp']=time.time()+86400*7
    session.setdefault('csrf',secrets.token_hex(24))
    return render_template('phone.html',csrf=session['csrf'])

@bp.get('/phone.js')
def phone_script():
    if not authorized():abort(401)
    return send_from_directory(root,'phone.js')

@bp.get('/mock_call.js')
def mock_script():
    if not authorized():abort(401)
    return send_from_directory(root,'mock_call.js')

@bp.post('/logout')
def logout():
    session.pop('trades_exp',None);session['trades_signed_out']=True
    return jsonify(True)

@bp.get('/api')
def api():
    if not authorized():abort(401)
    with db() as c:return jsonify(snapshot(c))

@bp.get('/practice/<lid>')
def practice(lid):
    # One Active Prospect for the phone practice app on Michael's Mac.
    if not authorized():abort(401)
    with db() as c:
        lead=next((r for r in snapshot(c) if r['id']==lid and r.get('brief')),None)
        if not lead:abort(404)
        call=c.execute('select stage,scheduled from strategy_calls where lead=?',(lid,)).fetchone()
        return jsonify(id=lid,name=lead['name'],brief=lead['brief'],call=dict(call) if call else None,
            messages=[{k:m[k] for k in ('side','body','status')} for m in lead['messages']])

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
                if 'category' in r:
                    try:set_category(c,r['id'],r['category'])
                    except ValueError:abort(400)
                for m in r['messages']:
                    if m['lead']!=r['id']:abort(400)
                    c.execute('insert or ignore into messages values(?,?,?,?,?,?,?,?,?)',tuple(m[k] for k in ('id','lead','side','body','stamp','status','url','parent','proof')))
            promote(c)
        elif op=='to_contact':
            # Turn stored research notes into notes so they never count as replies.
            ids=d.get('ids')
            if not isinstance(ids,list) or not ids:abort(400)
            for mid in ids:
                row=c.execute("select lead from messages where id=? and status='Note: not contacted yet' and side in ('in','note')",(mid,)).fetchone()
                if not row or c.execute("select 1 from messages where lead=? and id!=?",(row['lead'],mid)).fetchone():abort(409)
                c.execute("update messages set side='note' where id=?",(mid,))
                set_category(c,row['lead'],'to_contact')
        elif op=='repair_instagram_thread':
            # Promote a verified sent-message proof URL only over its own profile link.
            for mid in d['ids']:
                row=c.execute("""select m.*,l.profile from messages m join leads l on l.id=m.lead
                    where l.platform='Instagram' and m.side='out' and m.status='Sent' and m.id=?""",(mid,)).fetchone()
                if not row or excluded(c,row['lead']):abort(409)
                proof=re.match(r'^(https://www[.]instagram[.]com/direct/t/[0-9]+/)(?: |$)',row['proof'] or '')
                if not proof:abort(409)
                url=proof[1]
                if row['url']==url:continue
                if row['url'].rstrip('/')!=row['profile'].rstrip('/'):abort(409)
                if c.execute("""select 1 from messages where
                    (lead!=? and rtrim(url,'/')=?) or
                    (lead=? and url like 'https://www.instagram.com/direct/t/%' and rtrim(url,'/')!=?)""",
                    (row['lead'],url[:-1],row['lead'],url[:-1])).fetchone():abort(409)
                c.execute('update messages set url=? where id=?',(url,mid))
        elif op=='category':
            try:set_category(c,d['id'],d['category'])
            except (KeyError,ValueError):abort(400)
        elif op=='brief':
            try:set_brief(c,d['id'],d['brief'])
            except (KeyError,ValueError):abort(400)
        elif op=='client':
            try:set_client(c,d['id'],d['client'])
            except (KeyError,ValueError):abort(400)
        elif op=='plan':
            try:set_plan(c,d['id'],d['plan'])
            except (KeyError,ValueError):abort(400)
        elif op=='exclude':
            ids=d.get('ids');reason=d.get('reason','').strip()
            if not isinstance(ids,list) or not ids or not reason:abort(400)
            for lid in ids:
                if not c.execute('select 1 from leads where id=?',(lid,)).fetchone():abort(404)
                if c.execute("select 1 from messages where lead=? and status='Sending'",(lid,)).fetchone():abort(409)
                c.execute('insert or replace into settings values(?,?)',('excluded:'+lid,reason))
                c.execute("update messages set status='Cancelled',proof=? where lead=? and status in ('Queued','Waiting for Mac','Manual reply')",(reason,lid))
        elif op=='claim':
            row=c.execute('select lead from messages where id=?',(d['id'],)).fetchone()
            if row and excluded(c,row['lead']):abort(409)
            if not c.execute("update messages set status='Sending' where id=? and status='Queued'",(d['id'],)).rowcount:abort(409)
        elif op in ('sent','hold'):
            if not d['proof'].strip():abort(400)
            if not c.execute("update messages set status=?,proof=? where id=? and status='Sending'",('Sent' if op=='sent' else 'Needs review',d['proof'],d['id'])).rowcount:abort(409)
        elif op!='read':abort(400)
        return jsonify(snapshot(c))

@bp.post('/dispatch')
def dispatch():
    if not matches('worker',request.headers.get('X-Trades-Key')):abort(403)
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
            where m.status='Waiting for Mac' and m.side='out' and not exists (select 1 from settings where k='excluded:'||m.lead) order by m.rowid limit 1""").fetchone()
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

# Public education opt-in. No owner session or CRM credentials are exposed.
EDUCATION_ORIGINS={'https://blackmountaintech.ca','https://www.blackmountaintech.ca'}
CONSENT='Contact me about Black Mountain Education paid trade guides and help starting my business.'

@bp.route('/interest',methods=['POST','OPTIONS'])
def prospect_signup():
    origin=request.headers.get('Origin','')
    if origin not in EDUCATION_ORIGINS:abort(403)
    def reply(data,code=200):
        response=jsonify(data);response.status_code=code
        response.headers['Access-Control-Allow-Origin']=origin
        response.headers['Vary']='Origin'
        response.headers['Access-Control-Allow-Methods']='POST, OPTIONS'
        response.headers['Access-Control-Allow-Headers']='Content-Type'
        return response
    if request.method=='OPTIONS':return reply({'ok':True})
    if request.content_length is None or request.content_length>6000:return reply({'error':'Please keep the form short.'},413)
    d=request.get_json(silent=True)
    if not isinstance(d,dict):return reply({'error':'Please check the form and try again.'},400)
    if d.get('website'):return reply({'ok':True})
    fields={k:d.get(k,'') for k in ('name','email','phone','trade')}
    if not all(isinstance(v,str) for v in fields.values()):return reply({'error':'Please check the form.'},400)
    fields={k:v.strip() for k,v in fields.items()};fields['email']=fields['email'].lower()
    if not 1<=len(fields['name'])<=100 or not re.fullmatch(r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+',fields['email']) or len(fields['email'])>254 or len(fields['phone'])>40 or not 1<=len(fields['trade'])<=100 or d.get('consent') is not True:
        return reply({'error':'Add your name, a valid email, your trade and permission to contact you.'},400)
    if any(any(ord(ch)<32 for ch in v) for v in fields.values()):return reply({'error':'Please check your details.'},400)
    # Persist throttling across workers without storing raw IP addresses.
    bucket=str(int(time.time()//3600))+':'+hashlib.sha256((request.remote_addr or 'unknown').encode()).hexdigest()
    with db() as c:
        c.execute('begin immediate')
        c.execute('delete from prospect_limits where bucket < ?', (str(int(time.time()//3600)-24)+':',))
        hits=c.execute('select hits from prospect_limits where bucket=?',(bucket,)).fetchone()
        if hits and hits[0]>=20:return reply({'error':'Too many submissions. Please try again later.'},429)
        c.execute('insert into prospect_limits values(?,1) on conflict(bucket) do update set hits=hits+1',(bucket,))
        c.execute('insert into prospects values(?,?,?,?,?,?,?) on conflict(email) do update set\n            name=excluded.name,phone=excluded.phone,trade=excluded.trade,stamp=excluded.stamp,consent=excluded.consent',(secrets.token_hex(12),fields['name'],fields['email'],fields['phone'],fields['trade'],now(),CONSENT))
    return reply({'ok':True})

@bp.get('/prospects')
def prospects():
    if not authorized():abort(401)
    with db() as c:return jsonify([dict(r) for r in c.execute('select * from prospects order by stamp desc')])

@bp.post('/prospects/remove')
def remove_prospect():
    if not authorized():abort(401)
    d=request.get_json(silent=True)
    if not isinstance(d,dict) or not isinstance(d.get('id'),str):abort(400)
    with db() as c:
        c.execute('delete from strategy_calls where lead=?',(d['id'],))
        if not c.execute('delete from prospects where id=?',(d['id'],)).rowcount:abort(404)
    return jsonify(True)

@bp.route('/calls',methods=['GET','POST'])
def calls():
    import datetime
    if not authorized():abort(401)
    with db() as c:
        if request.method=='POST':
            d=request.get_json(silent=True)
            if not isinstance(d,dict) or not all(isinstance(d.get(k),str) for k in ('lead','stage','scheduled','note','updated')):
                return jsonify('Invalid call record.'),400
            lid,stage,stamp=d['lead'],d['stage'],d['scheduled']
            if stage not in ('Offered','Interested','Booked','Completed','Declined','Cancelled','No show','Paid','Helped client','Systems built') or len(d['note'])>500:
                return jsonify('Check the stage and note.'),400
            if stamp:
                try:
                    dt=datetime.datetime.fromisoformat(stamp.replace('Z','+00:00'))
                    if dt.tzinfo is None:raise ValueError
                    stamp=dt.astimezone(datetime.timezone.utc).isoformat()
                except (ValueError,OverflowError):
                    return jsonify('Choose a valid date and time.'),400
            if stage=='Booked' and not stamp:return jsonify('Set the confirmed date and time.'),400
            if stage in ('Offered','Interested','Declined'):stamp=''
            c.execute('begin immediate')
            if excluded(c,lid) or not c.execute("""select id from leads where id=? and not exists
                (select 1 from settings where k='category:'||leads.id and v!='lead')
                union select id from prospects where id=?""",(lid,lid)).fetchone():abort(404)
            prior=c.execute('select updated from strategy_calls where lead=?',(lid,)).fetchone()
            if d['updated']!=(prior[0] if prior else ''):return jsonify('Record changed. Reopen Calls to refresh.'),409
            if stage=='Booked' and c.execute("select 1 from strategy_calls where stage='Booked' and lead!=? and abs(julianday(scheduled)-julianday(?))*1440 < 14.9999",(lid,stamp)).fetchone():
                return jsonify('That 15-minute slot overlaps a booking.'),409
            c.execute('insert or replace into strategy_calls values(?,?,?,?,?)',(lid,stage,stamp,d['note'].strip(),now()))
        return jsonify([dict(r) for r in c.execute("""select * from strategy_calls where not exists
            (select 1 from settings where k='excluded:'||lead or (k='category:'||lead and v!='lead')) order by scheduled""")])

from . import cycles
from . import astra
from . import night
from . import agents
from . import mock
