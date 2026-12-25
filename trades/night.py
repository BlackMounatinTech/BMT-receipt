"""Night is a collection-only switch. A Mac heartbeat is separate from user intent."""
from . import bp,authorized
from .store import now,db
from .cycles import setup,state
from flask import request,abort,session,jsonify
import secrets

def init(c):
    setup(c)
    c.execute('create table if not exists astra_shifts(started text primary key,finished text,mode text)')
    c.execute("""create table if not exists astra_night(
    id integer primary key, token text, started text, changed text, heartbeat text,
    detail text, worker text, mode text default 'feeds')""")
    c.execute("insert or ignore into astra_night(id,detail) values(1,'Waiting for Mac')")

def current(c):
    return dict(c.execute('select * from astra_night where id=1').fetchone())

@bp.post('/night')
def night():
    if not authorized():abort(401)
    if not session.get('csrf') or request.headers.get('X-CSRF-Token')!=session['csrf']:abort(403)
    d=request.get_json()
    op=d.get('op')
    with db() as c:
        init(c)
        c.commit()
        c.execute('begin immediate')
        s=current(c)
        if op=='history':
            return jsonify([dict(x) for x in c.execute('select * from astra_shifts order by started desc')])
        if op in ('on','off'):
            if s['changed']!=d.get('changed'):return jsonify('Night state changed. Refresh first.'),409
            if op=='on' and not s['token']:
                if state(c)['token']:return jsonify('Stop the manual cycle first.'),409
                mode=d.get('mode','feeds')
                if mode not in ('feeds','social','x') or (mode in ('social','x') and d.get('public_read_consent') is not True):abort(400)
                c.execute("update astra_night set mode=?",(mode,))
                c.execute("update astra_night set token=?,started=?,changed=?,detail='Start requested',worker=NULL",(secrets.token_hex(16),now(),now()))
                c.execute('insert into astra_shifts(started,mode) select started,mode from astra_night')
            if op=='off' and s['token']:
                c.execute('update astra_shifts set finished=? where started=?',(now(),s['started']))
                c.execute("update astra_night set token=NULL,changed=?,detail='Stop requested'",(now(),))
        elif op=='pulse':
            if s['token'] and d.get('token')!=s['token']:return jsonify(s)
            c.execute('update astra_night set heartbeat=?,detail=?,worker=?',(now(),str(d.get('detail',''))[:240],str(d.get('worker',''))[:60]))
        elif op!='status':abort(400)
        return jsonify(current(c))
