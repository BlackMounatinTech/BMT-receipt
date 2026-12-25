import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from test_trades_categories import CategoriesTest as Base
NOTE='Note: not contacted yet'
class ToContactTest(Base):
 def note(self,lid='n1',side='note',**extra):
  r=self.row(lid,**extra);r['messages'][0].update(side=side,status=NOTE,body='FOUND ON: Facebook, posted 2026-12-01');return r
 def lead(self,lid='n1'):return next(r for r in self.client.get('/trades/api').json if r['id']==lid)
 def test_note_stays_out_of_leads_until_a_real_message(self):
  self.assertEqual(self.worker(op='import',rows=[self.note(category='to_contact')]).status_code,200)
  self.assertEqual(self.lead()['category'],'to_contact')
  sent=self.note(category='to_contact');sent['messages'].append(dict(sent['messages'][0],id='o1',side='out',status='Sent',body='Hey'))
  self.assertEqual(self.worker(op='import',rows=[sent]).status_code,200)
  self.assertEqual(self.lead()['category'],'lead');self.assertFalse(any(m['side']=='in' for m in self.lead()['messages']))
  self.worker(op='import',rows=[self.note(category='to_contact')]);self.assertEqual(self.lead()['category'],'lead')
 def test_migration_only_touches_notes(self):
  self.worker(op='import',rows=[self.note(side='in',category='lead'),self.row('real')])
  self.assertEqual(self.worker(op='to_contact',ids=['mreal']).status_code,409)
  self.assertEqual(self.worker(op='to_contact',ids=['mn1','mreal']).status_code,409);self.assertEqual(self.lead()['category'],'lead')
  self.assertEqual(self.worker(op='to_contact',ids=['mn1']).status_code,200)
  self.assertEqual((self.lead()['category'],self.lead()['messages'][0]['side']),('to_contact','note'))
  self.assertEqual(self.lead('real')['category'],'lead')
 def test_note_cannot_be_replied_to(self):
  self.worker(op='import',rows=[self.note(category='to_contact')])
  self.assertEqual(self.client.post('/trades/queue',json=dict(lead='n1',parent='mn1',body='x')).status_code,400)
del Base
if __name__=='__main__':unittest.main()
