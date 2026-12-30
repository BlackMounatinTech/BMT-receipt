import tempfile,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from flask import Flask
from trades import bp,store

class Calls(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory()
  self.old=store.DB
  store.DB=Path(self.tmp.name)/'calls.sqlite'
  app=Flask(__name__)
  app.secret_key='test'
  app.register_blueprint(bp)
  self.client=app.test_client()
  with store.db() as c:
   for i in ['a','b','c']:c.execute("insert into leads values(?,?,'Instagram','','','USA')",(i,i))
   store.set_category(c,'c','adjacent_contractor')
  self.data=dict(lead='a',stage='Booked',note='Quoting',scheduled='2026-12-22T09:00:00-07:00',updated='')
 def tearDown(self):
  store.DB=self.old
  self.tmp.cleanup()
 def save(self,**kw):
  return self.client.post('/trades/calls',json={**self.data,**kw})
 def test_calls(self):
  self.assertEqual(self.save().status_code,401)
  with self.client.session_transaction() as s:s['trades_exp']=9999999999
  self.assertEqual(self.save(lead='c').status_code,404)
  self.assertEqual(self.save(scheduled='').status_code,400)
  self.assertEqual(self.save(scheduled='2026-12-22T08:00').status_code,400)
  saved=self.save().json[0]
  self.assertEqual(saved['scheduled'],'2026-12-22T16:00:00+00:00')
  self.assertEqual(self.save().status_code,409)
  self.assertEqual(self.save(lead='b',scheduled='2026-12-22T16:14:00Z').status_code,409)
  self.assertEqual(self.save(lead='b',scheduled='2026-12-22T16:15:00Z').status_code,200)
  self.assertEqual(self.save(updated=saved['updated'],stage='Completed').status_code,200)
  self.assertEqual(self.client.get('/trades/calls').json[0]['stage'],'Completed')
  offer=self.save(lead='b',stage='Interested',scheduled='2026-12-22T17:00:00Z',updated=next(r['updated'] for r in self.client.get('/trades/calls').json if r['lead']=='b')).json
  offer=next(r for r in offer if r['lead']=='b');self.assertEqual(offer['scheduled'],'2026-12-22T17:00:00+00:00')
  self.assertEqual(next(r for r in self.save(lead='b',stage='Declined',updated=offer['updated']).json if r['lead']=='b')['scheduled'],'')
  self.assertFalse(self.client.get('/trades/api').json[0]['messages'])
