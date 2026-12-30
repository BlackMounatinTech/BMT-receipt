import os,sqlite3,datetime,secrets,re,json
from pathlib import Path
DB=Path(os.environ.get("BMT_DATA_DIR","/var/data" if os.environ.get("RENDER") else Path(__file__).parent / "data"))/"trades-inbox.sqlite"
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def db():
 c=sqlite3.connect(DB,timeout=10);c.row_factory=sqlite3.Row
 c.executescript("""CREATE TABLE IF NOT EXISTS leads(id TEXT PRIMARY KEY,name,platform,profile,trade,location);
 CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY,lead,side,body,stamp,status,url,parent,proof);
 CREATE TABLE IF NOT EXISTS strategy_calls(lead TEXT PRIMARY KEY, stage TEXT NOT NULL, scheduled TEXT, note TEXT, updated TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY,v);
 CREATE TABLE IF NOT EXISTS prospects(id TEXT PRIMARY KEY,name TEXT,email TEXT UNIQUE,phone TEXT,trade TEXT,stamp TEXT,consent TEXT);
 CREATE TABLE IF NOT EXISTS prospect_limits(bucket TEXT PRIMARY KEY,hits INTEGER);""")
 return c
def excluded(c,lid):
 return c.execute("select 1 from settings where k=?",("excluded:"+lid,)).fetchone() is not None

# to_contact leads carry a side='note' message. Any real message makes them ordinary leads.
CATEGORIES={'lead','referral_partner','adjacent_contractor','to_contact'}
def promote(c):
 c.execute("""update settings set v='lead' where k like 'category:%' and v='to_contact'
  and exists(select 1 from messages where 'category:'||lead=k and side in ('in','out'))""")
def set_category(c,lid,category):
 if category not in CATEGORIES:raise ValueError('Invalid category.')
 if not c.execute('select 1 from leads where id=?',(lid,)).fetchone():raise ValueError('Unknown lead.')
 c.execute('insert or replace into settings values(?,?)',('category:'+lid,category))

# A brief puts an ordinary lead under Active Prospects. The category stays 'lead' so calls and cohorts still work.
BRIEF=('location','timezone','trade','pain','help')
def set_brief(c,lid,brief):
 if not c.execute('select 1 from leads where id=?',(lid,)).fetchone():raise ValueError('Unknown lead.')
 if brief is None:c.execute('delete from settings where k=?',('brief:'+lid,));return
 if not isinstance(brief,dict) or set(brief)!=set(BRIEF) or not all(isinstance(v,str) and 0<len(v.strip())<=1000 for v in brief.values()):raise ValueError('Invalid brief.')
 c.execute('insert or replace into settings values(?,?)',('brief:'+lid,json.dumps({k:brief[k].strip() for k in BRIEF})))

# A client keeps the category 'lead' so calls still work. Clients sit in their own tab and are never cold.
def set_client(c,lid,client):
 if type(client) is not bool:raise ValueError('Invalid client.')
 if not c.execute('select 1 from leads where id=?',(lid,)).fetchone():raise ValueError('Unknown lead.')
 if client:c.execute('insert or ignore into settings values(?,?)',('client:'+lid,now()))
 else:c.execute('delete from settings where k=?',('client:'+lid,))

# A plan is Michael's script for the 15 minute call with an Active Prospect. It stays on the CRM and is never given to the practice buyer.
PLAN_TEXT=('confirm','example','offer','build')
PLAN_LISTS={'about':(1,8),'watch':(0,6),'ready':(0,3),'owed':(0,3),'rapport':(3,10),'check':(1,5),'steps':(1,8),'recap':(1,5)}
PLAN_EXTRA={'chat':(1,8)}   # may be left out: what the two of them have said so far
SCRIPT={'title':60,'say':900,'they':400,'why':400}   # may be left out: the ideal call, both sides, a step at a time
KEY={'pain':120,'ask':400,'why':400,'back':400};BRANCH={'hear':120,'ask':400,'then':400}   # may be left out: the question tree: a pain point, the big question on it, the reasons they might give, and the line that brings it back up later
PLAN_CARDS=('pains','levers')   # each item: {title, ask, ammo}
CARD={'title':120,'ask':400,'ammo':700}
VIDEO={'title':200,'channel':100,'url':200,'why':500}
OBJECTIONS=('price','think','partner','busy','guide','works','someone')
PLAN=('zone',)+PLAN_TEXT+tuple(PLAN_LISTS)+PLAN_CARDS+('videos','objections')
YOUTUBE=re.compile(r'https://www[.]youtube[.]com/watch[?]v=[A-Za-z0-9_-]{11}')
def clean_plan(plan):
 bad=ValueError('Invalid plan.')
 def text(v,n=700):
  if not isinstance(v,str) or not 0<len(v.strip())<=n:raise bad
  return v.strip()
 def many(v,low,high,one):
  if not isinstance(v,list) or not low<=len(v)<=high:raise bad
  return [one(i) for i in v]
 def fields(sizes):
  def one(i):
   if not isinstance(i,dict) or set(i)!=set(sizes):raise bad
   return {k:text(i[k],n) for k,n in sizes.items()}
  return one
 if not isinstance(plan,dict) or set(plan)-set(PLAN_EXTRA)-{'script','tree'}!=set(PLAN):raise bad
 if not isinstance(plan['zone'],str) or not re.fullmatch(r'[A-Za-z]+(?:/[A-Za-z_+-]+){1,2}',plan['zone']):raise bad
 out={'zone':plan['zone']}
 for k in PLAN_TEXT:out[k]=text(plan[k])
 for k,(low,high) in PLAN_LISTS.items():out[k]=many(plan[k],low,high,text)
 for k,(low,high) in PLAN_EXTRA.items():
  if k in plan:out[k]=many(plan[k],low,high,text)
 for k in PLAN_CARDS:out[k]=many(plan[k],1,8,fields(CARD))
 if 'script' in plan:out['script']=many(plan['script'],3,16,fields(SCRIPT))
 if 'tree' in plan:
  def key(i):
   if not isinstance(i,dict) or set(i)!={*KEY,'next'}:raise bad
   return dict(fields(KEY)({k:i[k] for k in KEY}),next=many(i['next'],1,4,fields(BRANCH)))
  out['tree']=many(plan['tree'],2,6,key)
 out['videos']=many(plan['videos'],0,6,fields(VIDEO))
 if not all(YOUTUBE.fullmatch(v['url']) for v in out['videos']):raise bad
 o=plan['objections']
 if not isinstance(o,dict) or not set(o)<=set(OBJECTIONS):raise bad
 out['objections']={k:text(v) for k,v in o.items()}
 return out
def set_plan(c,lid,plan):
 if not c.execute('select 1 from leads where id=?',(lid,)).fetchone():raise ValueError('Unknown lead.')
 if plan is None:c.execute('delete from settings where k=?',('plan:'+lid,));return
 c.execute('insert or replace into settings values(?,?)',('plan:'+lid,json.dumps(clean_plan(plan))))

def snapshot(c):
 a={r['id']:dict(r,messages=[]) for r in c.execute('select * from leads order by rowid desc')}
 for r in c.execute('select * from messages order by rowid'):a[r['lead']]['messages'].append(dict(r))
 # A cold marker applies only until a distinct inbound message arrives.
 categories=dict(c.execute("select k,v from settings where k like 'category:%'"))
 cold=dict(c.execute("select k,v from settings where k like 'cold:%'"))
 briefs=dict(c.execute("select k,v from settings where k like 'brief:%'"))
 plans=dict(c.execute("select k,v from settings where k like 'plan:%'"))
 clients={r[0] for r in c.execute("select k from settings where k like 'client:%'")}
 for lead in a.values():
  if 'brief:'+lead['id'] in briefs:lead['brief']=json.loads(briefs['brief:'+lead['id']])
  if 'plan:'+lead['id'] in plans:lead['plan']=json.loads(plans['plan:'+lead['id']])
  lead['category']=categories.get('category:'+lead['id'],'lead')
  if lead['category']=='to_contact' and any(m['side'] in ('in','out') for m in lead['messages']):lead['category']='lead'
  last=next((m for m in reversed(lead['messages']) if m['side']=='in'),None)
  lead['client']='client:'+lead['id'] in clients
  lead['cold']=bool(not lead['client'] and last and cold.get('cold:'+lead['id'])==last['id'])
 return [r for r in a.values() if not excluded(c,r['id'])]
def queue(c,d):
 c.execute('begin immediate')
 if excluded(c,d['lead']):raise ValueError('Lead excluded from outreach.')
 r=c.execute("select * from messages where id=? and lead=? and side='in'",(d['parent'],d['lead'])).fetchone()
 body=d['body'].strip()
 if not r or not 0<len(body)<=5000:raise ValueError('Select an incoming message and enter a reply.')
 if c.execute("select 1 from messages where parent=? and body=? and side='out' and status!='Cancelled'",(r['id'],body)).fetchone():raise ValueError('That reply is already recorded.')
 c.execute('insert into messages values(?,?,?,?,?,?,?,?,?)',(secrets.token_hex(12),r['lead'],'out',body,now(),'Queued',r['url'],r['id'],''))
