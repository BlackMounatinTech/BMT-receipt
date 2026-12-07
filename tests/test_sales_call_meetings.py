import json,os,sqlite3,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import crm_store as store,crm_web,crm_sales_call as sales

class SalesCallMeetingsTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name});self.env.start()
  self.client=crm_web.app.test_client();self.client.get('/')
  with self.client.session_transaction() as session:self.headers={'X-CSRF-Token':session['csrf']}
  self.lead=store.add_lead('Fernando Grading',contact='Fernando',phone='6025550100',location='Wendell, NC')
  self.other=store.add_lead('Another Contractor',contact='Pat',phone='6025550101',location='Phoenix, AZ')
  with store.connect() as con:con.execute("UPDATE crm_leads SET status='Call booked',call_start_utc='2030-01-01T15:00:00+00:00' WHERE id IN (?,?)",(self.lead,self.other))
  self.route=f'/api/leads/{self.lead}/sales-call/meetings'
 def tearDown(self):self.env.stop();self.tmp.cleanup()
 def payload(self,**changes):
  return dict(meeting_id='meeting-first-123',revision=0,data={'services':' Grading '},answers={'goals':' Keep a crew booked ','ideal_jobs':'Site preparation'},coaching={'questions':{'warmth':2,'notes':'Ask about capacity'}},**changes)
 def post(self,payload,route=None):return self.client.post(route or self.route,json=payload,headers=self.headers)
 def snapshots(self,lead=None):
  with store.connect() as con:return [dict(r) for r in con.execute('SELECT * FROM crm_sales_call_meetings WHERE lead_id=? ORDER BY number',(lead or self.lead,))]

 def test_completion_archives_answers_checkins_and_latest_facts_without_changing_lead(self):
  before=store.list_leads();initial=self.client.get(f'/api/leads/{self.lead}/sales-call').json
  self.assertEqual(initial['meetings'],[])
  response=self.post(self.payload());self.assertEqual(response.status_code,200)
  result=response.json;self.assertEqual(result['revision'],1);self.assertEqual(result['meeting']['number'],1)
  self.assertEqual(result['meeting']['id'],'meeting-first-123');self.assertEqual(result['answers']['goals'],'Keep a crew booked')
  self.assertEqual(result['coaching']['questions']['warmth'],2)
  snapshot=json.loads(self.snapshots()[0]['snapshot']);self.assertEqual(snapshot['answers'],result['answers']);self.assertEqual(snapshot['coaching'],result['coaching']);self.assertEqual(snapshot['data'],result['data'])
  summaries=self.client.get(self.route).json['meetings'];self.assertEqual(summaries,[result['meeting']]);self.assertNotIn('snapshot',summaries[0]);self.assertNotIn('answers',summaries[0]);self.assertEqual(store.list_leads(),before)

 def test_lost_response_retry_is_idempotent_and_edits_update_same_meeting(self):
  payload=self.payload();first=self.post(payload).json
  retry=self.post(payload);self.assertEqual(retry.status_code,200);self.assertEqual(retry.json['revision'],1);self.assertEqual(retry.json['meeting'],first['meeting'])
  payload['answers']['goals']='A revised goal'
  self.assertEqual(self.post(payload).status_code,409)
  payload['revision']=1;edited=self.post(payload).json
  self.assertEqual(edited['revision'],2);self.assertEqual(edited['meeting']['number'],1);self.assertEqual(len(self.snapshots()),1)
  self.assertEqual(json.loads(self.snapshots()[0]['snapshot'])['answers']['goals'],'A revised goal')

 def test_new_run_is_meeting_two_and_preserves_meeting_one_and_prospect_isolation(self):
  first=self.post(self.payload()).json
  second_payload=self.payload();second_payload.update(meeting_id='meeting-second-456',revision=1,answers={'goals':'Second call goal'},coaching={})
  second=self.post(second_payload).json;self.assertEqual(second['meeting']['number'],2)
  rows=self.snapshots();self.assertEqual(len(rows),2);self.assertEqual(json.loads(rows[0]['snapshot'])['answers']['goals'],'Keep a crew booked')
  self.assertEqual(json.loads(rows[1]['snapshot'])['answers']['goals'],'Second call goal')
  # A delayed duplicate of Meeting 1 never restores its older facts over Meeting 2.
  retry=self.post(self.payload());self.assertEqual(retry.status_code,200);self.assertEqual(retry.json['revision'],2);self.assertEqual(retry.json['answers']['goals'],'Second call goal')
  other_route=f'/api/leads/{self.other}/sales-call/meetings'
  self.assertEqual(self.post(self.payload(),other_route).status_code,400)
  other_payload=self.payload();other_payload['meeting_id']='other-meeting-789'
  other=self.post(other_payload,other_route);self.assertEqual(other.status_code,200);self.assertEqual(other.json['meeting']['number'],1)
  self.assertEqual(first['meeting']['number'],1);self.assertEqual(len(self.snapshots()),2)

 def test_conflicts_validation_csrf_and_unbooked_records_never_create_a_meeting(self):
  self.assertEqual(self.client.post(self.route,json=self.payload()).status_code,403)
  for change in ({'meeting_id':'../bad'},{'meeting_id':''},{'answers':{'unknown':'x'}},{'coaching':{'questions':{'warmth':99}}},{'revision':False}):
   payload=self.payload();payload.update(change);self.assertEqual(self.post(payload).status_code,400)
  missing=self.payload();del missing['coaching'];self.assertEqual(self.post(missing).status_code,400)
  stale=self.payload();stale['revision']=5;self.assertEqual(self.post(stale).status_code,409)
  with store.connect() as con:con.execute("UPDATE crm_leads SET status='New' WHERE id=?",(self.lead,))
  self.assertEqual(self.post(self.payload()).status_code,400)
  self.assertEqual(self.snapshots(),[]);self.assertEqual(sales.read(self.lead)['revision'],0)
  self.assertEqual(self.client.get('/api/leads/99999/sales-call/meetings').status_code,404)

 def test_question_wording_survives_copy_updates_and_legacy_meeting_retries(self):
  payload=self.payload()
  self.assertEqual(self.post(payload).status_code,200)
  route=self.route+'/meeting-first-123'
  original=self.client.get(route).json
  self.assertEqual(len(original['question_prompts']),12)
  with patch('crm_sales_questions.COMMON',[('goals','New wording')]):
   self.assertEqual(self.post(payload).json['revision'],1)
   payload.update(revision=1,answers={'goals':'Updated answer'})
   self.assertEqual(self.post(payload).json['revision'],2)
   self.assertEqual(self.client.get(route).json['question_prompts'],original['question_prompts'])
  with store.connect() as con:
   row=con.execute('SELECT snapshot FROM crm_sales_call_meetings WHERE id=?',(payload['meeting_id'],)).fetchone()
   old=json.loads(row['snapshot']);del old['question_prompts']
   con.execute('UPDATE crm_sales_call_meetings SET snapshot=? WHERE id=?',(json.dumps(old),payload['meeting_id']))
  self.assertEqual(self.post(payload).json['revision'],2)
  self.assertEqual(self.client.get(route).json['answers'],{'goals':'Updated answer'})
 def test_snapshot_failure_rolls_back_latest_worksheet_update(self):
  sales.read(self.lead)
  with store.connect() as con:con.execute("CREATE TRIGGER reject_saved_meeting BEFORE INSERT ON crm_sales_call_meetings BEGIN SELECT RAISE(ABORT, 'snapshot failure'); END")
  with self.assertRaisesRegex(sqlite3.IntegrityError,'snapshot failure'):sales.save_meeting(self.lead,self.payload())
  current=sales.read(self.lead);self.assertEqual(current['revision'],0);self.assertEqual(current['answers'],{});self.assertEqual(self.snapshots(),[])

 def test_archived_meeting_read_is_prospect_scoped_and_does_not_change_any_snapshot(self):
  first=self.post(self.payload()).json
  second=self.payload();second.update(meeting_id='meeting-second-456',revision=1,answers={'goals':'Second call goal'},coaching={})
  self.post(second);before=self.snapshots();revision=sales.read(self.lead)['revision']
  route=self.route+'/meeting-first-123'
  for _ in range(2):
   response=self.client.get(route);self.assertEqual(response.status_code,200)
   self.assertEqual(response.json['meeting'],first['meeting']);self.assertEqual(response.json['answers']['goals'],'Keep a crew booked')
   self.assertEqual(response.json['coaching']['questions']['warmth'],2)
  self.assertEqual(self.client.get(f'/api/leads/{self.other}/sales-call/meetings/meeting-first-123').status_code,404)
  self.assertEqual(self.client.get(self.route+'/unknown-meeting').status_code,404)
  self.assertEqual(self.client.get('/api/leads/99999/sales-call/meetings/meeting-first-123').status_code,404)
  self.assertEqual(self.snapshots(),before);self.assertEqual(sales.read(self.lead)['revision'],revision)

 def test_meeting_snapshots_cascade_when_lead_cleanup_deletes_the_prospect(self):
  self.post(self.payload())
  with store.connect() as con:
   self.assertEqual(con.execute('PRAGMA foreign_key_list(crm_sales_call_meetings)').fetchone()['on_delete'],'CASCADE')
   # The existing worksheet FK is handled by lead cleanup; snapshots should
   # not add a new deletion blocker once that worksheet has been removed.
   con.execute('DELETE FROM crm_sales_call_facts WHERE lead_id=?',(self.lead,))
   con.execute('DELETE FROM crm_leads WHERE id=?',(self.lead,))
   self.assertEqual(con.execute('SELECT COUNT(*) FROM crm_sales_call_meetings WHERE lead_id=?',(self.lead,)).fetchone()[0],0)

if __name__=='__main__':unittest.main()
