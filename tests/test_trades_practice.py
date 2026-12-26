import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from test_trades_brief import BriefTest as Base,BRIEF
class PracticeTest(Base):
 def test_only_active_prospects_can_be_practised(self):
  self.worker(op='import',rows=[self.row()]);self.assertEqual(self.client.get('/trades/practice/abc').status_code,404)
  self.worker(op='brief',id='abc',brief=BRIEF)
  self.client.post('/trades/calls',json=dict(lead='abc',stage='Booked',scheduled='2026-12-28T20:00:00Z',note='private',updated=''))
  d=self.client.get('/trades/practice/abc').json
  self.assertEqual((d['name'],d['brief'],d['call']['stage']),('Test contractor',BRIEF,'Booked'));self.assertEqual(d['messages'][0]['body'],'Verified outreach');self.assertNotIn('note',d['call'])
  page=self.client.get('/trades/');self.assertEqual(page.status_code,200);self.assertIn(b'id="salesCalls"',page.data)
  self.assertIn('frame-src http://127.0.0.1:4318',page.headers['Content-Security-Policy'])
  with self.client.session_transaction() as s:s.clear()
  self.assertEqual(self.client.get('/trades/practice/abc').status_code,401)
del Base
if __name__=='__main__':unittest.main()
