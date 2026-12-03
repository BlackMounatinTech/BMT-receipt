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
 def test_manual_promotion_saves_rationale_and_drafts_without_recording_a_call(self):
  self.assertEqual(self.action('Follow up').status_code,200)
  before=self.saved_lead();counts=crm_calling.call_counts()
  with store.connect() as con:events=[dict(row) for row in con.execute('SELECT * FROM crm_call_events WHERE lead_id=?',(self.id,))]
  reason='Strong fit: two crews, project capacity and a clear need for better advertising.'
  response=self.action('promote',reason=reason,prospect_tier=1,notes='Owner asked for a Monday call. No interest expressed yet.',follow_up='2030-01-07')
  self.assertEqual(response.status_code,200,response.get_json())
  after=self.saved_lead()
  self.assertEqual((after['stage'],after['prospect_tier'],after['status'],after['follow_up']),('Prospect',1,before['status'],'2030-01-07'))
  self.assertEqual(response.json['revision'],before['revision']+1);self.assertEqual(after['revision'],response.json['revision'])
  for field in ('phone','email','contact_method','last_contacted_at','meeting_followup_reason'):
   self.assertEqual(after[field],before[field],field)
  self.assertEqual(after['note_version'],before['note_version']+1);self.assertEqual(crm_calling.call_counts(),counts)
  with store.connect() as con:
   self.assertEqual([dict(row) for row in con.execute('SELECT * FROM crm_call_events WHERE lead_id=?',(self.id,))],events)
   self.assertEqual(con.execute('SELECT text FROM crm_call_notes WHERE lead_id=?',(self.id,)).fetchone()['text'],'Owner asked for a Monday call. No interest expressed yet.')
  note=self.client.get(f'/api/leads/{self.id}/notes').json['notes'][0]
  self.assertEqual(note['author'],'Michael');self.assertIn(reason,note['text']);self.assertIn('Tier 1',note['text']);self.assertIn('Manually moved',note['text'])
  self.assertFalse(any(row['id']==self.id for row in self.client.get('/api/followups').json['leads']))
 def test_manual_promotion_defaults_to_tier_two_and_retains_status_and_omitted_date(self):
  for status in ('New','Contacted','Follow-up'):
   with self.subTest(status=status):
    with store.connect() as con:con.execute("UPDATE crm_leads SET stage='Cold',status=?,prospect_tier=1 WHERE id=?",(status,self.id))
    before=self.saved_lead()
    response=self.client.post(f'/api/followups/{self.id}',json=dict(action='promote',revision=before['revision'],note_version=before['note_version'],notes='Fit reviewed by Michael',reason='Michael selected this high-fit company.'),headers=self.headers)
    self.assertEqual(response.status_code,200,response.get_json())
    after=self.saved_lead()
    self.assertEqual((after['stage'],after['status'],after['prospect_tier'],after['follow_up']),('Prospect',status,2,before['follow_up']))
    self.assertEqual(crm_calling.call_counts()['total'],0)
 def test_manual_promotion_requires_reason_and_valid_tier_without_partial_saves(self):
  before=self.saved_lead();notes=store.notes_for(self.id)
  for changes in ({'reason':''},{'reason':'   '},{'reason':None},{'reason':42},{'reason':'x'*4001},{'prospect_tier':0},{'prospect_tier':3},{'prospect_tier':True},{'prospect_tier':None},{'prospect_tier':'hot'}):
   with self.subTest(changes=changes):
    payload=dict(reason='High-fit company selected by Michael.',notes='Unsaved draft',follow_up='2030-01-08');payload.update(changes)
    response=self.action('promote',**payload)
    self.assertEqual(response.status_code,400,response.get_json())
    self.assertEqual(self.saved_lead(),before);self.assertEqual(store.notes_for(self.id),notes)
  self.assertEqual(crm_calling.call_counts()['total'],0)
 def test_manual_promotion_obeys_revision_and_note_conflicts(self):
  before=self.saved_lead()
  for changes in ({'revision':999},{'note_version':999},{'note_version':False},{'note_version':'0'}):
   response=self.action('promote',reason='High-fit company selected by Michael.',**changes)
   self.assertEqual(response.status_code,409,response.get_json());self.assertEqual(self.saved_lead(),before)
  self.assertEqual(store.notes_for(self.id),[])
 def test_manual_promotion_rejects_contacts_outside_the_callback_queue(self):
  for stage,status,is_test,day in [('Prospect','Follow-up',0,'2030-01-02'),('Outreach','Follow-up',0,'2030-01-02'),('Archived','Follow-up',0,'2030-01-02'),('Cold','Call booked',0,'2030-01-02'),('Cold','Won',0,'2030-01-02'),('Cold','Lost',0,'2030-01-02'),('Cold','New',0,None),('Cold','Follow-up',1,'2030-01-02')]:
   with self.subTest(stage=stage,status=status,is_test=is_test):
    with store.connect() as con:
     con.execute('UPDATE crm_leads SET stage=?,status=?,is_test=?,follow_up=? WHERE id=?',(stage,status,is_test,day,self.id))
     before=dict(con.execute('SELECT * FROM crm_leads WHERE id=?',(self.id,)).fetchone())
    response=self.client.post(f'/api/followups/{self.id}',json=dict(action='promote',revision=before['revision'],note_version=0,notes='Draft',follow_up=day,reason='High-fit company selected by Michael.'),headers=self.headers)
    self.assertEqual(response.status_code,400,response.get_json())
    with store.connect() as con:self.assertEqual(dict(con.execute('SELECT * FROM crm_leads WHERE id=?',(self.id,)).fetchone()),before)
    self.assertEqual(store.notes_for(self.id),[])
