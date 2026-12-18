import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from flask import Flask
from trades import bp
import trades.store as store
class ProspectsTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();store.DB=Path(self.tmp.name)/'test.sqlite'
  self.app=Flask(__name__);self.app.secret_key='test';self.app.register_blueprint(bp);self.client=self.app.test_client()
  self.headers={'Origin':'https://blackmountaintech.ca'}
  self.data=dict(name='Test Builder',email='builder@example.com',phone='',trade='Excavation',consent=True)
 def tearDown(self):self.tmp.cleanup()
 def signup(self,**changes):return self.client.post('/trades/interest',json=dict(self.data,**changes),headers=self.headers)
 def test_public_signup_private_read(self):
  r=self.signup();self.assertEqual(r.status_code,200);self.assertEqual(r.headers['Access-Control-Allow-Origin'],self.headers['Origin']);self.assertEqual(self.client.get('/trades/prospects').status_code,401)
  with self.client.session_transaction() as s:s['trades_exp']=99999999999
  rows=self.client.get('/trades/prospects').json;self.assertEqual(len(rows),1);self.assertEqual(rows[0]['trade'],'Excavation');self.assertIn('Contact me',rows[0]['consent'])
 def test_dedup(self):
  self.signup();self.signup(name='Updated Builder',phone='555-0100')
  with store.db() as c:
   self.assertEqual(c.execute('select count(*) from prospects').fetchone()[0],1);self.assertEqual(c.execute('select name from prospects').fetchone()[0],'Updated Builder')
 def test_validation(self):
  for changes in [dict(email='invalid'),dict(name=''),dict(consent=False),dict(trade=''),dict(phone=123),dict(name='a\nb')]:self.assertEqual(self.signup(**changes).status_code,400)
 def test_origin_preflight_and_honeypot(self):
  self.assertEqual(self.client.post('/trades/interest',json=self.data,headers={'Origin':'https://evil.example'}).status_code,403)
  self.assertEqual(self.client.options('/trades/interest',headers=self.headers).status_code,200)
  self.signup(website='spam')
  with store.db() as c:self.assertEqual(c.execute('select count(*) from prospects').fetchone()[0],0)
 def test_rate_limit(self):
  for n in range(20):self.assertEqual(self.signup().status_code,200)
  self.assertEqual(self.signup().status_code,429)
 def test_does_not_add_social_messages(self):
  self.signup()
  with store.db() as c:self.assertEqual(store.snapshot(c),[])
if __name__=='__main__':unittest.main()
