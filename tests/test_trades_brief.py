import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from test_trades_categories import CategoriesTest as Base
BRIEF=dict(location='Memphis',timezone='Central',trade='Cleaning',pain='Pricing',help='One clean')
class BriefTest(Base):
 def lead(self):return self.client.get('/trades/api').json[0]
 def test_brief_saves_survives_import_and_keeps_calls(self):
  self.worker(op='import',rows=[self.row()]);self.assertNotIn('brief',self.lead())
  self.assertEqual(self.worker(op='brief',id='abc',brief=BRIEF).status_code,200)
  self.worker(op='import',rows=[self.row()])
  self.assertEqual(self.lead()['brief'],BRIEF);self.assertEqual(self.lead()['category'],'lead');self.assertEqual(len(self.lead()['messages']),1)
  call=dict(lead='abc',stage='Booked',scheduled='2026-12-28T20:00:00Z',note='',updated='')
  self.assertEqual(len(self.client.post('/trades/calls',json=call).json),1)
  self.assertEqual(self.worker(op='brief',id='abc',brief=None).status_code,200);self.assertNotIn('brief',self.lead())
 def test_bad_brief_is_refused(self):
  self.worker(op='import',rows=[self.row()])
  for bad in ({},dict(BRIEF,pain=''),dict(BRIEF,extra='x'),dict(BRIEF,pain=1),'x'):self.assertEqual(self.worker(op='brief',id='abc',brief=bad).status_code,400)
  self.assertEqual(self.worker(op='brief',id='nope',brief=BRIEF).status_code,400);self.assertNotIn('brief',self.lead())
del Base
if __name__=='__main__':unittest.main()
