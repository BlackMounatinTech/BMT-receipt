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

def snapshot(c):
 a={r['id']:dict(r,messages=[]) for r in c.execute('select * from leads order by rowid desc')}
 for r in c.execute('select * from messages order by rowid'):a[r['lead']]['messages'].append(dict(r))
 # A cold marker applies only until a distinct inbound message arrives.
 categories=dict(c.execute("select k,v from settings where k like 'category:%'"))
 cold=dict(c.execute("select k,v from settings where k like 'cold:%'"))
 briefs=dict(c.execute("select k,v from settings where k like 'brief:%'"))
 for lead in a.values():
  if 'brief:'+lead['id'] in briefs:lead['brief']=json.loads(briefs['brief:'+lead['id']])
  lead['category']=categories.get('category:'+lead['id'],'lead')
  if lead['category']=='to_contact' and any(m['side'] in ('in','out') for m in lead['messages']):lead['category']='lead'
  last=next((m for m in reversed(lead['messages']) if m['side']=='in'),None)
  lead['cold']=bool(last and cold.get('cold:'+lead['id'])==last['id'])
 return [r for r in a.values() if not excluded(c,r['id'])]
def queue(c,d):
 c.execute('begin immediate')
 if excluded(c,d['lead']):raise ValueError('Lead excluded from outreach.')
 r=c.execute("select * from messages where id=? and lead=? and side='in'",(d['parent'],d['lead'])).fetchone()
 body=d['body'].strip()
 if not r or not 0<len(body)<=5000:raise ValueError('Select an incoming message and enter a reply.')
 if c.execute("select 1 from messages where parent=? and body=? and side='out' and status!='Cancelled'",(r['id'],body)).fetchone():raise ValueError('That reply is already recorded.')
 c.execute('insert into messages values(?,?,?,?,?,?,?,?,?)',(secrets.token_hex(12),r['lead'],'out',body,now(),'Queued',r['url'],r['id'],''))
