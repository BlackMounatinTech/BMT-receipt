import json,os,sqlite3,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import crm_store as store,crm_web,crm_sales_call as sales

class DiscardSalesMeetingTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name});self.env.start()
  self.client=crm_web.app.test_client();self.client.get('/')
  with self.client.session_transaction() as session:self.headers={'X-CSRF-Token':session['csrf']}
  self.lead=store.add_lead('Fernando Grading',contact='Fernando',phone='6025550100',location='Wendell, NC')
  self.other=store.add_lead('Other Contractor',contact='Pat',phone='6025550101',location='Phoenix, AZ')
  with store.connect() as con:con.execute("UPDATE crm_leads SET status='Call booked',call_start_utc='2030-01-01T15:00:00+00:00' WHERE id IN (?,?)",(self.lead,self.other))
  self.base=f'/api/leads/{self.lead}/sales-call';self.meeting_id='accidental-test-save-123'
  self.payload={'meeting_id':self.meeting_id,'revision':0,'data':{'services':'Grading','service_areas':'Wendell'},'answers':{'ideal_jobs':'House pads','goals':'Practice goal'},'coaching':{'questions':{'warmth':2,'notes':'Practice notes'}}}
  self.saved=self.post(self.base+'/meetings',self.payload).json
 def tearDown(self):self.env.stop();self.tmp.cleanup()
 def post(self,url,payload):return self.client.post(url,json=payload,headers=self.headers)
 def discard(self,revision=1):return self.post(self.base+'/meetings/'+self.meeting_id+'/discard',{'revision':revision,'reason':'test_run'})
 def restore(self,revision):return self.post(self.base+'/meetings/'+self.meeting_id+'/restore',{'revision':revision})
 def trash_count(self):
  with store.connect() as con:return con.execute('SELECT COUNT(*) FROM crm_sales_call_meeting_trash WHERE restored_at IS NULL').fetchone()[0]

 def test_discard_is_recoverable_clears_only_matching_test_answers_and_keeps_research(self):
  response=self.discard();self.assertEqual(response.status_code,200);result=response.json
  self.assertEqual(result['meetings'],[]);self.assertEqual(result['answers'],{});self.assertEqual(result['coaching'],{})
  self.assertEqual(result['data'],self.saved['data']);self.assertEqual(result['revision'],2)
  self.assertTrue(result['discarded_meeting']['answers_cleared']);self.assertEqual(self.trash_count(),1)
  archive=self.client.get(self.base+'/meetings/discarded/'+self.meeting_id)
  self.assertEqual(archive.status_code,200);self.assertEqual(archive.json['answers'],self.saved['answers']);self.assertEqual(archive.json['coaching'],self.saved['coaching'])
  summaries=self.client.get(self.base+'/meetings/discarded').json['discarded_meetings']
  self.assertEqual(summaries,[result['discarded_meeting']]);self.assertNotIn('snapshot',summaries[0])
  self.assertEqual(self.client.get(self.base+'/meetings/'+self.meeting_id).status_code,404)

 def test_repeat_discard_is_idempotent_and_stale_old_page_cannot_resurrect_it(self):
  first=self.discard().json;retry=self.discard().json
  self.assertEqual(retry['revision'],2);self.assertEqual(first['discarded_meeting'],retry['discarded_meeting']);self.assertEqual(self.trash_count(),1)
  stale={**self.payload,'revision':2}
  response=self.post(self.base+'/meetings',stale);self.assertEqual(response.status_code,409)
  self.assertEqual(sales.read(self.lead)['meetings'],[]);self.assertEqual(sales.read(self.lead)['answers'],{})

 def test_new_real_run_can_be_meeting_one_and_restore_never_overwrites_its_answers(self):
  self.discard();real={**self.payload,'meeting_id':'real-meeting-456','revision':2,'answers':{'goals':'Actual new meeting'},'coaching':{}}
  saved=self.post(self.base+'/meetings',real).json;self.assertEqual(saved['meeting']['number'],1);self.assertEqual(saved['revision'],3)
  restored=self.restore(3);self.assertEqual(restored.status_code,200);result=restored.json
  self.assertEqual(result['meeting']['number'],2);self.assertFalse(result['answers_restored']);self.assertEqual(result['answers'],real['answers']);self.assertEqual(result['revision'],3)
  self.assertEqual(len(result['meetings']),2);self.assertEqual(self.trash_count(),0)
  archived_meeting=self.client.get(self.base+'/meetings/'+self.meeting_id).json
  self.assertEqual(archived_meeting['answers'],self.saved['answers'])
  retry=self.restore(2);self.assertEqual(retry.status_code,200);self.assertEqual(retry.json['revision'],3);self.assertEqual(len(retry.json['meetings']),2)

 def test_restore_recovers_the_original_worksheet_only_if_undo_revision_is_unchanged(self):
  self.discard();restored=self.restore(2);self.assertEqual(restored.status_code,200);result=restored.json
  self.assertTrue(result['answers_restored']);self.assertEqual(result['answers'],self.saved['answers']);self.assertEqual(result['coaching'],self.saved['coaching'])
  self.assertEqual(result['data'],self.saved['data']);self.assertEqual(result['revision'],3);self.assertEqual(result['meeting']['number'],1)
  self.assertEqual(result['meeting']['saved_at'],self.saved['meeting']['saved_at'])
  # A restored record can be undone again, without leaving a blocked identifier.
  self.assertEqual(self.discard(3).status_code,200);self.assertEqual(self.restore(4).status_code,200)

 def test_discarding_an_older_meeting_preserves_newer_work(self):
  newer={**self.payload,'meeting_id':'newer-meeting-789','revision':1,'answers':{'goals':'Latest real work'},'coaching':{}}
  latest=self.post(self.base+'/meetings',newer).json
  discarded=self.discard(2).json
  self.assertFalse(discarded['discarded_meeting']['answers_cleared']);self.assertEqual(discarded['answers'],newer['answers']);self.assertEqual(discarded['revision'],2)
  restored=self.restore(2).json;self.assertFalse(restored['answers_restored']);self.assertEqual(restored['answers'],newer['answers']);self.assertEqual(restored['revision'],2)
  self.assertEqual(restored['data'],latest['data'])

 def test_revision_reason_csrf_and_prospect_scoping_protect_undo_and_restore(self):
  url=self.base+'/meetings/'+self.meeting_id+'/discard'
  self.assertEqual(self.client.post(url,json={'revision':1}).status_code,403)
  for payload,status in [({},400),({'revision':True},400),({'revision':0},409),({'revision':1,'reason':'delete'},400)]:self.assertEqual(self.post(url,payload).status_code,status)
  other=f'/api/leads/{self.other}/sales-call/meetings/'+self.meeting_id
  self.assertEqual(self.post(other+'/discard',{'revision':0}).status_code,404)
  self.assertEqual(sales.read(self.lead)['revision'],1);self.assertEqual(self.trash_count(),0)
  self.discard()
  self.assertEqual(self.client.get(other.replace('/meetings/','/meetings/discarded/')).status_code,404)
  self.assertEqual(self.post(other+'/restore',{'revision':0}).status_code,404)
  self.assertEqual(self.restore(1).status_code,409);self.assertEqual(self.trash_count(),1)
  self.assertEqual(self.client.get('/api/leads/99999/sales-call/meetings/discarded').status_code,404)

 def test_archive_and_answer_clear_roll_back_if_active_record_removal_fails(self):
  with store.connect() as con:con.execute("CREATE TRIGGER reject_test_discard BEFORE DELETE ON crm_sales_call_meetings BEGIN SELECT RAISE(ABORT, 'discard failed'); END")
  with self.assertRaisesRegex(sqlite3.IntegrityError,'discard failed'):sales.discard_meeting(self.lead,self.meeting_id,{'revision':1})
  current=sales.read(self.lead);self.assertEqual(current['revision'],1);self.assertEqual(current['answers'],self.saved['answers']);self.assertEqual(len(current['meetings']),1);self.assertEqual(self.trash_count(),0)

 def test_newer_company_facts_are_preserved_even_if_answers_still_match_the_test(self):
  updated=sales.save(self.lead,{'revision':1,'data':{**self.saved['data'],'services':'Updated business research'}})
  result=self.discard(2).json
  self.assertFalse(result['discarded_meeting']['answers_cleared']);self.assertEqual(result['revision'],2)
  self.assertEqual(result['data'],updated['data']);self.assertEqual(result['answers'],self.saved['answers'])
  restored=self.restore(2).json;self.assertFalse(restored['answers_restored']);self.assertEqual(restored['data'],updated['data'])

 def test_failed_restore_rolls_back_active_record_and_answer_recovery(self):
  self.discard()
  with store.connect() as con:con.execute("CREATE TRIGGER reject_test_restore BEFORE UPDATE ON crm_sales_call_meeting_trash BEGIN SELECT RAISE(ABORT, 'restore failed'); END")
  with self.assertRaisesRegex(sqlite3.IntegrityError,'restore failed'):sales.restore_meeting(self.lead,self.meeting_id,{'revision':2})
  current=sales.read(self.lead);self.assertEqual(current['revision'],2);self.assertEqual(current['answers'],{});self.assertEqual(current['meetings'],[]);self.assertEqual(self.trash_count(),1)

 def test_discarded_records_do_not_block_existing_lead_cleanup(self):
  self.discard()
  with store.connect() as con:
   con.execute('DELETE FROM crm_sales_call_facts WHERE lead_id=?',(self.lead,));con.execute('DELETE FROM crm_leads WHERE id=?',(self.lead,))
   self.assertEqual(con.execute('SELECT COUNT(*) FROM crm_sales_call_meeting_trash WHERE lead_id=?',(self.lead,)).fetchone()[0],0)

if __name__=='__main__':unittest.main()
