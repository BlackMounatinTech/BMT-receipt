from test_trades_calls import Calls as Base
from trades import store
import datetime as dt
class Astra(Base):
 def auth(self):
  with self.client.session_transaction() as s:s.update(trades_exp=9999999999,csrf='x')
  today=dt.datetime.now(dt.timezone.utc)-dt.timedelta(days=1)
  self.meta=dict(kind='Qualification',method='test',started=today.isoformat(),finished=(today+dt.timedelta(hours=1)).isoformat(),model='qwen',prompt='1')
  self.row=dict(name='Example',platform='Instagram',profile='https://www.instagram.com/tester/',source='https://instagram.com/p/example',launch_url='https://instagram.com/p/post',country='USA',location='Texas',owner='I own it',trade='painting',launch=today.astimezone(dt.timezone(dt.timedelta(hours=-7))).date().isoformat(),pain_date=today.astimezone(dt.timezone(dt.timedelta(hours=-7))).date().isoformat(),pain='losing money',launch_evidence='opened yesterday',assessment='candidate')
 def send(self,op,path='reports',**d):
  return self.client.post('/trades/'+path,json=dict(op=op,**d),headers={'X-CSRF-Token':'x'})
 def test_cleaning_exclusion(self):
  from trades.astra import screen
  self.auth()
  for field,value in [('name','Central Cleaning'),('trade','maid service'),('profile','https://www.instagram.com/xyzcleaning/'),('pain','My cleaning business needs leads')]:
   assert screen(dict(self.row,**{field:value}),dt.date.today())=='Cleaning business excluded'
 def test_reports(self):
  self.auth()
  assert self.client.post('/trades/reports',json={'op':'list'}).status_code==403
  d=dict(id='example',meta=self.meta,rows=[self.row,self.row])
  res=self.send('create',**d)
  assert res.status_code==200,res.data
  assert [x['status'] for x in res.json['rows']]==["Pending","Held"],res.json
  assert self.send('create',**d).status_code==409
  review=dict(id='example',n=1,version=0,decision='Verified',note='test',audit=True)
  assert self.send('review',**review).status_code==200
  assert self.send('review',**review).status_code==409
  with store.db() as c:
   c.execute('update leads set profile=? where id="a"',(self.row['profile'],))
   c.execute("insert into messages values('message','a','out','hello',?,'Queued','','','')",(store.now(),))
  review.update(decision='Recorded',proof='message',body='hello',version=1)
  assert self.send('review',**review).status_code==400
  with store.db() as c:c.execute("update messages set status='Sent'")
  assert len(self.send('read',id='example').json['rows'][0]['options'])==1
  assert self.send('review',**review).json['rows'][0]['status']=='Recorded'
  assert self.send('list').json[0]['stats']==dict(Recorded=1,Held=1)
 def test_night(self):
  self.auth()
  d=dict(id='example',meta=self.meta,rows=[self.row])
  s=self.send('on','night').json
  assert self.send('go','cycles').status_code==409
  assert self.send('create',night=s['token'],**d).status_code==200
  assert self.send('off','night',changed=s['changed']).json['token']==None
  d['id']='second'
  assert self.send('create',night=s['token'],**d).status_code==409
  assert self.send('go','cycles').status_code==200
  assert self.send('on','night',changed=self.send('status','night').json['changed']).status_code==409
 def test_checks(self):
  self.auth()
  with store.db() as c:c.execute("insert into messages values('mid','a','in','Hello','today','Received','','','')")
  d=dict(id='check01',meta=dict(self.meta,kind='Check'),rows=[dict(lead='b',coverage='opened',inbound='mid')])
  assert self.send('create',**d).status_code==400
  d['rows'][0]['lead']='a'
  assert self.send('create',**d).json['rows'][0]['finding']['messages']=='Hello'
 def test_night_consent(self):
  self.auth()
  assert self.send('on','night',mode='x').status_code==400
  assert self.send('on','night',mode='social').status_code==400
  assert self.send('on','night',mode='social',public_read_consent=True).json['mode']=='social'
  assert self.send('history','night').json[0]['mode']=='social'
 def test_add_evidence(self):
  self.auth()
  d=dict(id='example',meta=self.meta,rows=[dict(platform='Public trade feed',name='Example',assessment='research')])
  assert self.send('create',**d).json['rows'][0]['status']=='Held'
  review=dict(id='example',n=1,version=0,decision='Verified',note='test',audit=True)
  assert self.send('review',**review).status_code==400
  row=self.send('review',evidence=self.row,**review).json['rows'][0]
  assert row['events'][0]['evidence']==self.row and row['finding']['platform']=='Public trade feed'
 def test_open_trades(self):
  page=self.client.get('/trades/')
  assert b'openDesk' in page.data and b'Access code' not in page.data
  assert self.client.get('/trades/api').status_code==200
  assert self.client.post('/trades/dispatch',json={'ids':['a']}).status_code==403
  assert self.client.post('/trades/worker',json={'op':'read'}).status_code==403
  assert self.client.get('/trades/wake').status_code==403
 def test_snapshot_does_not_change_active_cycle(self):
  self.auth()
  with store.db() as c:c.execute("insert into messages values('mid','a','in','Hello','today','Received','','','')")
  before=self.send('go','cycles').json
  d=dict(id='check02',meta=dict(self.meta,kind='Check'),rows=[dict(lead='a',coverage='opened',last_id='mid',inbound='mid')])
  assert self.send('create',**d).status_code==409
  item=self.send('create',crm_snapshot=True,**d).json
  assert item['cycle'] is None and item['rows'][0]['finding']['coverage']=='CRM only'
  assert item['rows'][0]['status']=='Held'
  assert self.send('status','cycles').json==before
 def test_native_instagram(self):
  from unittest.mock import patch
  self.auth()
  url='https://www.instagram.com/direct/t/123/'
  with store.db() as c:c.execute("insert into messages values('mid','a','out','Hello','today','Sent',?,'','')",(url,))
  row=dict(lead='a',coverage='opened',thread=url,observed=store.now(),last_id='mid',new=[dict(id=x*24,body='🤔') for x in ('a','b')])
  d=dict(id='igtest01',meta=dict(self.meta,kind='Check',platform='Instagram'),rows=[row])
  assert self.send('instagram_check',**d).status_code==403
  with patch('trades.matches',return_value=True):
   assert self.send('instagram_check',**dict(d,rows=[row,row])).status_code==409
   res=self.send('instagram_check',**d)
   assert res.json['rows'][0]['finding']['messages']=='🤔\n🤔',res.data
   assert self.send('instagram_check',**dict(d,id='igtest02')).status_code==409
   with store.db() as c:assert c.execute("select count(*) from messages where side='in'").fetchone()[0]==2
 def test_native_facebook(self):
  from unittest.mock import patch
  self.auth()
  url='https://www.facebook.com/messages/e2ee/t/123/'
  with store.db() as c:c.execute("update leads set platform='Facebook' where id='a'")
  with store.db() as c:c.execute("insert into messages values('mid','a','out','Hello','today','Sent',?,'','')",(url,))
  row=dict(lead='a',coverage='opened',thread=url,observed=store.now(),last_id='mid',new=[dict(id=x*24,body='🤔') for x in ('a','b')])
  d=dict(id='igtest01',meta=dict(self.meta,kind='Check',platform='Facebook'),rows=[row])
  assert self.send('facebook_check',**d).status_code==403
  with patch('trades.matches',return_value=True):
   assert self.send('facebook_check',**dict(d,rows=[row,row])).status_code==409
   assert self.send('facebook_check',**dict(d,rows=[dict(row,thread='https://www.facebook.com/messages/t/999/')])).status_code==400
   assert self.send('facebook_check',**dict(d,meta=dict(d['meta'],platform='Instagram'))).status_code==400
   res=self.send('facebook_check',**d)
   assert res.json['rows'][0]['finding']['messages']=='🤔\n🤔',res.data
   assert self.send('facebook_check',**dict(d,id='igtest02')).status_code==409
   with store.db() as c:assert c.execute("select count(*) from messages where side='in'").fetchone()[0]==2
 def test_public_threads(self):
  from unittest.mock import patch
  self.auth()
  for n,(platform,source,url) in enumerate([('YouTube','https://www.youtube.com/watch?v=12345678901&lc=root.old','https://www.youtube.com/watch?v=12345678901&lc=root.new'),('X','https://x.com/MackrellMickey/status/12','https://x.com/test/status/22')]):
   with store.db() as c:
    c.execute("update leads set platform=?,profile='https://x.com/test' where id='a'",(platform,))
    c.execute("insert into messages values(?,'a','out','Hello','today','Sent',?,'','')",('old'+str(n),source))
   def send(link):
    row=dict(lead='a',coverage='opened',thread=source,observed=store.now(),last_id='old'+str(n),new=[dict(id=str(n)*24,body='🤔',url=link)])
    return self.send(platform.lower()+'_check',id='public'+str(n),meta=dict(self.meta,kind='Check',platform=platform),rows=[row])
   assert send(url).status_code==403
   with patch('trades.matches',return_value=True):
    assert send(url.replace('root','other').replace('/test/','/wrong/')).status_code==400
    res=send(url)
    assert res.status_code==200,res.data
    assert res.json['rows'][0]['finding']['messages']=='🤔'
    assert send(url).status_code==409
 def test_thread_repair(self):
  from unittest.mock import patch
  self.auth()
  url='https://www.instagram.com/direct/t/123/'
  profile='https://www.instagram.com/example/'
  with store.db() as c:
   c.execute('update leads set profile=? where id="a"',(profile,))
   c.execute("insert into messages values('mid','a','out','Hello','today','Sent',?,'',?)",(profile,url+' Verified'))
  with patch('trades.matches',return_value=True):
   assert self.send('repair_instagram_thread','worker',ids=['mid','unknown']).status_code==409
   with store.db() as c:assert c.execute('select url from messages where id="mid"').fetchone()[0]==profile
   for _ in range(2):assert self.send('repair_instagram_thread','worker',ids=['mid']).status_code==200
   with store.db() as c:assert tuple(c.execute('select url,body,status from messages where id="mid"').fetchone())==(url,'Hello','Sent')
