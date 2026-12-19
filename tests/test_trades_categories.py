import sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path.cwd()))
from flask import Flask
from trades import bp
import trades.store as store
class CategoriesTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.old=store.DB;store.DB=Path(self.tmp.name)/'test.sqlite'
  app=Flask(__name__);app.secret_key='test';app.register_blueprint(bp);self.client=app.test_client()
  with self.client.session_transaction() as s:s['trades_exp']=99999999999
 def tearDown(self):store.DB=self.old;self.tmp.cleanup()
 def row(self,lid='abc',**extra):
  return dict(id=lid,name='Test contractor',platform='Instagram',profile='https://instagram.com/test',trade='Fencing',location='Calgary',messages=[dict(id='m'+lid,lead=lid,side='out',body='Verified outreach',stamp='2026-12-19',status='Sent',url='',parent=None,proof='Verified')],**extra)
 def worker(self,**data):
  with patch('trades.matches',return_value=True):return self.client.post('/trades/worker',json=data)
 def test_import_persists_category_and_legacy_import_preserves_it(self):
  self.assertEqual(self.worker(op='import',rows=[self.row(category='adjacent_contractor')]).status_code,200)
  self.assertEqual(self.worker(op='import',rows=[self.row()]).status_code,200)
  rows=self.client.get('/trades/api').json
  self.assertEqual(rows[0]['category'],'adjacent_contractor');self.assertEqual(len(rows[0]['messages']),1)
 def test_default_and_partner_are_distinct_and_setting_category_preserves_messages(self):
  self.worker(op='import',rows=[self.row(),self.row('def',category='referral_partner')])
  self.assertEqual({r['category'] for r in self.client.get('/trades/api').json},{'lead','referral_partner'})
  self.assertEqual(self.worker(op='category',id='abc',category='adjacent_contractor').status_code,200)
  self.assertEqual(sum(len(r['messages']) for r in self.client.get('/trades/api').json),2)
 def test_invalid_category_rolls_back_import(self):
  self.assertEqual(self.worker(op='import',rows=[self.row(category='bad')]).status_code,400)
  self.assertEqual(self.client.get('/trades/api').json,[])
 def test_worker_requires_auth(self):
  with patch('trades.matches',return_value=False):
   self.assertEqual(self.client.post('/trades/worker',json=dict(op='category',id='abc',category='adjacent_contractor')).status_code,403)
if __name__=='__main__':unittest.main()
