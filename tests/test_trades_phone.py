import shutil,subprocess,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from flask import Flask
from trades import bp,store

class Phone(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.old=store.DB;store.DB=Path(self.tmp.name)/'phone.sqlite'
  app=Flask(__name__);app.secret_key='test';app.register_blueprint(bp);self.client=app.test_client()
 def tearDown(self):
  store.DB=self.old;self.tmp.cleanup()
 def test_page(self):
  r=self.client.get('/trades/phone');self.assertEqual((r.status_code,r.location),(302,'/trades/?next=phone'))
  self.assertEqual(self.client.get('/trades/phone.js').status_code,401)
  with self.client.session_transaction() as s:s['trades_exp']=9999999999
  for path in ('/trades/phone','/trades/phone.js'):
   r=self.client.get(path);self.assertEqual(r.status_code,200);r.close()
  self.assertEqual(self.client.get('/trades/?next=phone').location,'/trades/phone')
  self.assertEqual(self.client.get('/trades/?next=https://example.com').status_code,200)
 @unittest.skipUnless(shutil.which('node'),'node is not installed')
 def test_builder(self):
  r=subprocess.run(['node',str(Path(__file__).parent/'phone_check.js')],capture_output=True,text=True,timeout=60)
  self.assertEqual(r.returncode,0,r.stdout+r.stderr)
if __name__=='__main__':unittest.main()
