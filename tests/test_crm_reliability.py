import io,json,os,tempfile,unittest
from unittest.mock import patch
import crm_store as store,crm_calling as calling,crm_schedules as schedules
import crm_web,crm_research,crm_outreach_inbox as inbox,crm_followups as followups


class QueueReliabilityTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name});self.env.start()
  self.client=crm_web.app.test_client();self.client.get('/')
  with self.client.session_transaction() as session:self.headers={'X-CSRF-Token':session['csrf']}
 def tearDown(self):self.env.stop();self.tmp.cleanup()
 def hours(self):return dict(weekly={str(i):[[420,1020]] for i in range(7)},source='Official company contact page',source_url='https://example.com/contact')
 def test_manual_lead_is_reachable_then_hours_move_it_into_scheduled_queues(self):
  lid=store.add_lead('Manual concrete',phone='2065550100',stage='Cold',need='Keep advertising notes',location='Phoenix, AZ')
  calling.save_notes(lid,'Keep private call notes',0)
  self.assertEqual([l['id'] for l in calling.items('schedule:research')],[lid])
  self.assertEqual(calling.items('schedule:daytime'),[])
  response=self.client.post(f'/api/leads/{lid}/hours',headers=self.headers,json=dict(revision=0,zone='America/Denver',checked_now=True,business_hours=self.hours()))
  self.assertEqual(response.status_code,200,response.json)
  lead=response.json['lead'];self.assertEqual(lead['need'],'Keep advertising notes')
  self.assertEqual(lead['revision'],1);self.assertEqual(lead['company_timezone'],'America/Phoenix')
  self.assertNotEqual(lead['lead_timezone'],'America/Denver')
  self.assertIsNotNone(__import__('datetime').datetime.fromisoformat(json.loads(lead['business_hours'])['checked_at']).tzinfo)
  self.assertEqual(calling.items('schedule:research'),[])
  self.assertEqual([l['id'] for l in calling.items('schedule:daytime')],[lid])
  with store.connect() as con:
   self.assertEqual(con.execute('SELECT text FROM crm_call_notes WHERE lead_id=?',(lid,)).fetchone()[0],'Keep private call notes')
   self.assertEqual(con.execute('SELECT COUNT(*) FROM crm_call_items WHERE lead_id=?',(lid,)).fetchone()[0],1)
  self.assertEqual(calling.call_counts()['total'],0)
 def test_uploads_without_hours_are_visible_in_needs_research(self):
  csv=b'Company,Phone,Location,Time zone\nNew excavation,2065550101,Seattle WA,Pacific (US)\n'
  response=self.client.post('/api/calling/import',headers=self.headers,data={'name':'Audit import','commit':'true','file':(io.BytesIO(csv),'fixture.csv')},content_type='multipart/form-data')
  self.assertEqual(response.status_code,200,response.json)
  self.assertEqual(response.json['new'],1)
  queue=self.client.get('/api/calling/lists/schedule:research').json['leads']
  self.assertEqual(queue[0]['company'],'New excavation')
  self.assertEqual(next(l for l in self.client.get('/api/calling/lists').json['lists'] if l['id']=='schedule:research')['total'],1)
 def test_legacy_researched_orphan_is_visible_without_get_writes_then_callable_once(self):
  with store.connect() as con:
   calling.schema(con)
   lid=con.execute('''INSERT INTO crm_leads(company,phone,status,stage,lead_timezone,business_hours,created_at,updated_at)
    VALUES(?,?,'New','Cold',?,?,?,?)''',('Legacy researched builder','2065550104','America/Phoenix',json.dumps({**self.hours(),'checked_at':'2026-11-29'}),store.now(),store.now())).lastrowid
  for _ in range(2):
   queue=self.client.get('/api/calling/lists/schedule:daytime').json['leads']
   self.assertEqual([l['id'] for l in queue],[lid])
   lists=self.client.get('/api/calling/lists').json['lists']
   self.assertEqual(next(l for l in lists if l['id']=='schedule:daytime')['total'],1)
   self.assertEqual(calling.items('schedule:research'),[])
  with store.connect() as con:
   self.assertEqual(con.execute('SELECT COUNT(*) FROM crm_call_items WHERE lead_id=?',(lid,)).fetchone()[0],0)
   self.assertEqual(con.execute("SELECT COUNT(*) FROM crm_call_lists WHERE id='manual-leads'").fetchone()[0],0)
   self.assertEqual(con.execute('SELECT COUNT(*) FROM crm_call_events WHERE lead_id=?',(lid,)).fetchone()[0],0)
  route=f'/api/calling/lists/schedule:daytime/{lid}/outcome';payload=dict(revision=0,outcome='No answer',note='Legacy lead reached through its schedule.')
  self.assertEqual(self.client.post(route,json=payload,headers=self.headers).status_code,200)
  self.assertEqual(self.client.post(route,json=payload,headers=self.headers).status_code,409)
  with store.connect() as con:
   self.assertEqual(con.execute('SELECT COUNT(*) FROM crm_call_items WHERE lead_id=?',(lid,)).fetchone()[0],1)
   self.assertEqual(con.execute('SELECT COUNT(*) FROM crm_call_events WHERE lead_id=?',(lid,)).fetchone()[0],1)
  self.assertEqual(calling.call_counts()['total'],1)
  self.assertEqual(calling.items('schedule:daytime'),[])
 def test_hours_require_explicit_source_review_and_revision(self):
  lid=store.add_lead('Hours validation',phone='2065550102',stage='Cold')
  route=f'/api/leads/{lid}/hours';p=dict(revision=0,zone='America/Los_Angeles',checked_now=True,business_hours=self.hours())
  self.assertEqual(self.client.post(route,json=p).status_code,403)
  self.assertEqual(self.client.post(route,headers=self.headers,json={**p,'checked_now':False}).status_code,400)
  self.assertEqual(self.client.post(route,headers=self.headers,json=p).status_code,200)
  self.assertEqual(self.client.post(route,headers=self.headers,json=p).status_code,409)
 def test_date_only_research_evidence_retains_its_original_precision(self):
  hours={**self.hours(),'checked_at':'2026-11-29'}
  self.assertTrue(crm_research.researched_hours(hours));self.assertEqual(hours['checked_at'],'2026-11-29')
  self.assertFalse(crm_research.researched_hours({**hours,'checked_at':'2026-11-29T10:00:00'}))
  self.assertFalse(crm_research.researched_hours({**hours,'checked_at':'not a date'}))
 def test_removed_callback_can_be_explicitly_returned_to_warm_without_inventing_a_call(self):
  lid=store.add_lead('Warm return',phone='2065550103',stage='Outreach',contact_method='Instagram DM',last_contacted_at='2026-11-29')
  with store.connect() as con:con.execute('UPDATE crm_leads SET business_hours=?,lead_timezone=? WHERE id=?',(json.dumps({**self.hours(),'checked_at':'2026-11-29'}),'America/Phoenix',lid))
  p=dict(revision=0,phone='2065550103',summary='Michael selected this company for a call.',manually_selected=True,list_id='warm-leads')
  inbox.push_to_call_list(lid,p)
  row=calling.items('warm-leads')[0];calling.outcome('warm-leads',lid,row['revision'],'Follow up','Call again')
  row=followups.rows()[0];followups.update(lid,dict(action='remove',revision=row['revision'],note_version=row['note_version'],notes=row['call_notes'],follow_up=None))
  lead=store.list_leads()[0];snapshot=inbox.snapshot(lead_id=lid)['conversations'][0]
  self.assertTrue(snapshot['dm_call_handoff']['completed'])
  before=calling.call_counts()['total']
  with self.assertRaisesRegex(ValueError,'Explicitly reopen|Explicitly|explicitly'):inbox.push_to_call_list(lid,{**p,'revision':lead['revision']})
  inbox.push_to_call_list(lid,{**p,'revision':lead['revision'],'new_call_cycle':True})
  self.assertEqual([l['id'] for l in calling.items('warm-leads')],[lid]);self.assertEqual(calling.call_counts()['total'],before)
  self.assertTrue(calling.items('warm-leads')[0]['last_called_at'])
  self.assertTrue(inbox.push_to_call_list(lid,{**p,'new_call_cycle':True})['duplicate'])
 def test_closed_and_booked_leads_never_enter_schedule(self):
  for status in ('Won','Lost','Call booked'):
   row=dict(id=1,company=status,status=status,stage='Cold',call_zone='Arizona',business_hours=json.dumps(self.hours()))
   self.assertEqual(schedules.select('daytime',[row]),[])
 def test_missing_session_token_cannot_use_fallback_sentinel(self):
  fresh=crm_web.app.test_client()
  response=fresh.post('/api/leads',headers={'X-CSRF-Token':'!'},json={'company':'Must not create','phone':'2065550199'})
  self.assertEqual(response.status_code,403);self.assertEqual(store.list_leads(),[])


if __name__=='__main__':unittest.main()
