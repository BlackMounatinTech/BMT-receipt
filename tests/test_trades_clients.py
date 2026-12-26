import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from test_trades_categories import CategoriesTest as Base
from test_trades_brief import BRIEF
class ClientsTest(Base):
 def lead(self):return self.client.get('/trades/api').json[0]
 def test_client_saves_survives_import_and_keeps_profile_and_calls(self):
  self.worker(op='import',rows=[self.row()]);self.assertIs(self.lead()['client'],False)
  self.worker(op='brief',id='abc',brief=BRIEF)
  self.assertEqual(self.worker(op='client',id='abc',client=True).status_code,200)
  self.worker(op='import',rows=[self.row()])
  r=self.lead();self.assertIs(r['client'],True);self.assertIs(r['cold'],False)
  self.assertEqual(r['brief'],BRIEF);self.assertEqual(r['category'],'lead');self.assertEqual(len(r['messages']),1)
  call=dict(lead='abc',stage='Booked',scheduled='2026-12-28T20:00:00Z',note='',updated='')
  self.assertEqual(len(self.client.post('/trades/calls',json=call).json),1)
  self.assertEqual(self.worker(op='client',id='abc',client=False).status_code,200);self.assertIs(self.lead()['client'],False)
 def test_bad_client_is_refused(self):
  self.worker(op='import',rows=[self.row()])
  for bad in (None,'yes',1):self.assertEqual(self.worker(op='client',id='abc',client=bad).status_code,400)
  self.assertEqual(self.worker(op='client',id='nope',client=True).status_code,400);self.assertIs(self.lead()['client'],False)
del Base
if __name__=='__main__':unittest.main()
