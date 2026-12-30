import shutil,subprocess,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from flask import Flask
from trades import bp,store,mock

class Phone(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.old=store.DB;store.DB=Path(self.tmp.name)/'phone.sqlite'
  app=Flask(__name__);app.secret_key='test';app.register_blueprint(bp);self.client=app.test_client()
 def tearDown(self):
  store.DB=self.old;self.tmp.cleanup()
 def test_page(self):
  self.assertEqual(self.client.get('/trades/phone.js').status_code,401)
  for path in ('/trades/phone','/trades/phone.js','/trades/mock_call.js'):
   r=self.client.get(path);self.assertEqual(r.status_code,200);r.close()
 def test_mock_relay(self):
  from unittest.mock import patch
  keys={'phone':'phone-key','worker':'mac-key'}
  with patch.object(mock,'matches',lambda n,v:v==keys[n]):
   mac={'X-Trades-Key':'mac-key'};ask=lambda **d:self.client.post('/trades/mock/ask',json=d)
   self.assertEqual(ask(op='talk',data={}).status_code,401)
   self.client.get('/trades/phone').close()
   self.assertEqual(ask(op='talk',data={}).status_code,403)
   self.assertEqual(self.client.post('/trades/mock/pair',json=dict(key='nope')).status_code,403)
   self.client.set_cookie('trades_phone','phone-key',path='/trades/mock')
   self.assertEqual(ask(op='shell',data={}).status_code,400);self.assertEqual(ask(op='start',data=dict(lead='nope')).status_code,400)
   self.assertEqual(self.client.get('/trades/mock/next').status_code,403)
   self.assertIsNone(self.client.get('/trades/mock/next',headers=mac).json['job']);self.assertTrue(self.client.get('/trades/mock/ready').json['mac'])
   jid=ask(op='talk',data=dict(x=1)).json['id']
   self.assertEqual(self.client.get('/trades/mock/next',headers=mac).json['job'],dict(id=jid,op='talk',data=dict(x=1)))
   self.assertIsNone(self.client.get('/trades/mock/next',headers=mac).json['job'])
   self.assertEqual(self.client.post('/trades/mock/done',json=dict(id=jid,result={})).status_code,403)
   self.client.post('/trades/mock/done',json=dict(id=jid,result=dict(text='hi')),headers=mac)
   self.assertEqual(self.client.get('/trades/mock/answer/'+jid).json,dict(done=True,text='hi'));self.assertEqual(self.client.get('/trades/mock/answer/'+jid).status_code,404)
 @unittest.skipUnless(shutil.which('node'),'node is not installed')
 def test_builder(self):
  r=subprocess.run(['node',str(Path(__file__).parent/'phone_check.js')],capture_output=True,text=True,timeout=60)
  self.assertEqual(r.returncode,0,r.stdout+r.stderr)
if __name__=='__main__':unittest.main()
