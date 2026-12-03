import os,tempfile,unittest
from unittest.mock import patch
import crm_store as store,crm_web,crm_calling,crm_followups as fu

class FollowupTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name});self.env.start()
  self.client=crm_web.app.test_client();self.client.get('/')
  with self.client.session_transaction() as s:self.headers={'X-CSRF-Token':s['csrf']}
  self.id=store.add_lead('Good Concrete',phone='9165550100',email='owner@example.com',location='Sacramento, CA',follow_up='2030-01-02',stage='Cold')
 def tearDown(self):self.env.stop();self.tmp.cleanup()
 def lead(self):return next(x for x in fu.rows() if x['id']==self.id)
 def saved_lead(self):
  lead=next(x for x in store.list_leads() if x['id']==self.id)
  with store.connect() as con:
   crm_calling.schema(con);notes=con.execute('SELECT version FROM crm_call_notes WHERE lead_id=?',(self.id,)).fetchone()
  return {**lead,'note_version':notes['version'] if notes else 0}
 def action(self,action,**kw):
  l=self.saved_lead();payload=dict(action=action,revision=l['revision'],note_version=l['note_version'],notes='Call back about stamped patios',follow_up=l['follow_up']);payload.update(kw)
  return self.client.post(f'/api/followups/{self.id}',json=payload,headers=self.headers)
 def test_save_and_repeated_calls_preserve_callback_and_count_each_attempt(self):
  self.assertEqual(self.action('save').status_code,200);self.assertEqual(self.lead()['call_count'],0)
  self.assertEqual(self.action('No answer').status_code,200)
  self.assertEqual(self.action('Follow up').status_code,200)
  l=self.lead();self.assertEqual(l['call_count'],2);self.assertEqual(l['call_notes'],'Call back about stamped patios')
  self.assertEqual(l['status'],'Follow-up');self.assertEqual(len(l['call_history']),2)
  self.assertEqual(crm_calling.call_counts()['total'],2)
 def test_remove_is_recoverable_and_does_not_erase_call_history(self):
  with store.connect() as c:c.execute("UPDATE crm_leads SET stage='Cold' WHERE id=?",(self.id,))
  self.action('Follow up');before=crm_calling.call_counts();r=self.action('remove');self.assertEqual(r.status_code,200)
  self.assertFalse(fu.rows());self.assertEqual(store.list_leads()[0]['status'],'Contacted');self.assertEqual(crm_calling.call_counts(),before)
  called=crm_calling.called();self.assertEqual(called[0]['id'],self.id);self.assertEqual(called[0]['call_notes'],'Call back about stamped patios')
  restored=self.client.post(f'/api/followups/{self.id}',json={'action':'restore','revision':r.json['revision']},headers=self.headers)
  self.assertEqual(restored.status_code,200);self.assertEqual(self.lead()['call_count'],1)
 def test_remove_without_dated_call_goes_to_called_without_inventing_a_call(self):
  with store.connect() as c:c.execute("UPDATE crm_leads SET stage='Cold' WHERE id=?",(self.id,))
  before=crm_calling.call_counts();self.assertEqual(self.action('remove').status_code,200)
  called=crm_calling.called();self.assertEqual(called[0]['id'],self.id)
  self.assertIsNone(called[0]['last_called_at']);self.assertTrue(called[0]['returned_to_called_at'])
  self.assertEqual(crm_calling.call_counts(),before)
 def test_warm_remove_keeps_active_prospect_in_tier_two_without_counting_a_call(self):
  with store.connect() as c:c.execute("UPDATE crm_leads SET stage='Prospect',prospect_tier=1 WHERE id=?",(self.id,))
  self.assertFalse(fu.rows())
  self.assertEqual(self.action('Follow up').status_code,200)
  before=crm_calling.call_counts();result=self.action('remove')
  self.assertEqual(result.status_code,200,result.get_json())
  lead=next(row for row in store.list_leads() if row['id']==self.id)
  self.assertEqual((lead['stage'],lead['status'],lead['prospect_tier']),('Prospect','Contacted',2))
  self.assertIsNone(lead['follow_up']);self.assertFalse(fu.rows())
  self.assertEqual(crm_calling.call_counts(),before)
  self.assertIn('nurturing',store.notes_for(self.id)[0]['text'])
 def test_interested_prospect_keeps_callback_date_without_entering_followups(self):
  for status in ('Contacted','Follow-up'):
   with self.subTest(status=status):
    with store.connect() as c:c.execute("UPDATE crm_leads SET stage='Prospect',status=?,follow_up='2000-01-02' WHERE id=?",(status,self.id))
    before=self.saved_lead()
    self.assertFalse(any(row['id']==self.id for row in self.client.get('/api/followups').json['leads']))
    after=self.saved_lead()
    self.assertEqual((after['stage'],after['status'],after['follow_up']),('Prospect',status,'2000-01-02'))
    self.assertEqual(after['revision'],before['revision'])
 def test_direct_prospect_callback_updates_preserve_pipeline_and_conflict_guards(self):
  with store.connect() as c:c.execute("UPDATE crm_leads SET stage='Prospect',status='Follow-up' WHERE id=?",(self.id,))
  self.assertEqual(self.action('save',follow_up='2030-01-03').status_code,200)
  self.assertEqual(self.action('No answer',follow_up='2030-01-04').status_code,200)
  lead=self.saved_lead()
  self.assertEqual((lead['stage'],lead['status'],lead['follow_up']),('Prospect','Follow-up','2030-01-04'))
  self.assertFalse(fu.rows());self.assertEqual(crm_calling.call_counts()['total'],1)
  self.assertEqual(self.action('save',note_version=0).status_code,409)
  self.assertEqual(self.saved_lead()['revision'],lead['revision'])
 def test_validation_conflicts_and_pipeline_exclusions(self):
  l=self.lead();p=dict(action='save',revision=l['revision'],note_version=0,notes='',follow_up='')
  self.assertEqual(self.client.post(f'/api/followups/{self.id}',json=p).status_code,403)
  self.assertEqual(self.action('save').status_code,200)
  self.assertEqual(self.client.post(f'/api/followups/{self.id}',json=p,headers=self.headers).status_code,409)
  for status,stage,test in [('Call booked','Prospect',0),('Won','Prospect',0),('Follow-up','Outreach',0),('Follow-up','Prospect',0),('Follow-up','Prospect',1)]:
   with store.connect() as c:c.execute('UPDATE crm_leads SET status=?,stage=?,is_test=? WHERE id=?',(status,stage,test,self.id))
   self.assertFalse(fu.rows())
 def test_not_interested_leaves_callback_queue(self):
  self.assertEqual(self.action('Not interested').status_code,200);self.assertFalse(fu.rows())
