import json,os,re,sqlite3,sys,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import crm_store as store,crm_web,crm_calling

class SalesCallTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name});self.env.start()
  self.client=crm_web.app.test_client();self.client.get('/')
  with self.client.session_transaction() as s:self.headers={'X-CSRF-Token':s['csrf']}
  self.id=store.add_lead('Booked Contractor',contact='Pat',phone='6025550100',need='Original research',location='Phoenix, AZ')
  with store.connect() as con:con.execute("UPDATE crm_leads SET status='Call booked',call_start_utc='2030-01-01T15:00:00+00:00' WHERE id=?",(self.id,))
  crm_calling.save_notes(self.id,'Private call notes',0)
  self.route=f'/api/leads/{self.id}/sales-call'
 def tearDown(self):self.env.stop();self.tmp.cleanup()
 def test_facts_persist_separately_and_do_not_change_lead_or_counts(self):
  before=store.list_leads();counts=crm_calling.call_counts()
  initial=self.client.get(self.route).json
  self.assertEqual(initial['location'],'Phoenix, AZ');self.assertTrue(all(not v for v in initial['data'].values()))
  body={'revision':0,'data':{'services':'Pavers','service_areas':'Phoenix','google_reviews':'4.8 stars from 25 reviews','project_photos':'Completed-project photos verified'}}
  saved=self.client.post(self.route,json=body,headers=self.headers)
  self.assertEqual(saved.status_code,200);self.assertEqual(saved.json['revision'],1)
  self.assertEqual(self.client.get(self.route).json['data']['services'],'Pavers')
  self.assertEqual(self.client.post(self.route,json=body,headers=self.headers).status_code,409)
  self.assertEqual(store.list_leads(),before);self.assertEqual(crm_calling.call_counts(),counts)
  with store.connect() as con:self.assertEqual(con.execute('SELECT text FROM crm_call_notes WHERE lead_id=?',(self.id,)).fetchone()[0],'Private call notes')
 def test_rejects_unbooked_tests_invalid_facts_and_missing_csrf(self):
  body={'revision':0,'data':{}}
  self.assertEqual(self.client.post(self.route,json=body).status_code,403)
  for data in ({'made_up':1},{'services':False},{'services':'x'*2001},{'project_photos':'Yes'}):
   self.assertEqual(self.client.post(self.route,json={'revision':0,'data':data},headers=self.headers).status_code,400)
  with store.connect() as con:con.execute("UPDATE crm_leads SET status='New' WHERE id=?",(self.id,))
  self.assertEqual(self.client.post(self.route,json=body,headers=self.headers).status_code,400)
  with store.connect() as con:con.execute("UPDATE crm_leads SET status='Call booked',is_test=1 WHERE id=?",(self.id,))
  self.assertEqual(self.client.post(self.route,json=body,headers=self.headers).status_code,400)
  self.assertEqual(self.client.get('/api/leads/9999/sales-call').status_code,404)
 def test_ryan_fixture_matches_practice_preserves_answers_and_stays_test_only(self):
  import crm_sales_call as sales,crm_sales_close as close
  counts=crm_calling.call_counts()
  self.assertEqual(self.client.post('/api/sales-call/ryan-test',json={}).status_code,403)
  r=self.client.post('/api/sales-call/ryan-test',json={},headers=self.headers)
  self.assertEqual(r.status_code,200);fixture=r.json;lid=fixture['lead_id']
  self.assertTrue(fixture['lead']['is_test']);self.assertEqual(fixture['practice_scenario'],'concrete')
  self.assertEqual(fixture['contact'],'Ryan');self.assertEqual(fixture['location'],'Sacramento, California')
  self.assertIn('47',fixture['data']['google_reviews']);self.assertEqual(fixture['answers'],{'trade':'Concrete'})
  sales.save(lid,{'revision':fixture['revision'],'data':fixture['data'],'answers':{'trade':'Concrete','ideal_jobs':'Stamped patios'}})
  again=sales.ryan_test_prospect();self.assertEqual(again['lead_id'],lid)
  self.assertEqual(again['answers']['ideal_jobs'],'Stamped patios')
  self.assertEqual(crm_calling.call_counts(),counts)
  self.assertTrue(close.read(lid)['is_test'])
  with self.assertRaises(ValueError):close.confirm_payment(lid,{'revision':0,'payment_received':True})
 def test_page_has_ordered_navigation_selector_and_new_opening_script(self):
  html=self.client.get('/').text
  self.assertLess(html.index('id="nav-calling"'),html.index('id="nav-called"'))
  self.assertLess(html.index('id="nav-called"'),html.index('id="nav-booked"'))
  self.assertIn('id="sales-prospect"',html);self.assertIn('/crm-assets/sales_call.js?v=',html)
 def test_six_section_flow_keeps_offer_visible_and_payment_tools_collapsed(self):
  html=self.client.get('/').text.split('<main id="sales-call-page"',1)[1].split('</main>',1)[0]
  headings=re.findall(r'<h2(?:\s[^>]*)?>([1-6]\. [^<]+)</h2>',html)
  self.assertEqual(headings,['1. Opening','2. Discovery','3. Background &amp; presentation','4. Price &amp; numbers','5. Questions &amp; objections','6. Decision &amp; next step'])
  tools=re.search(r'<details\b[^>]*\bid="sales-close-tools"[^>]*>',html)
  self.assertIsNotNone(tools);self.assertNotRegex(tools.group(0),r'\bopen(?:\s|>|=)')
  self.assertLess(html.index('id="sales-close-cost-script"'),html.index('id="sales-close-value-script"'))
  self.assertLess(html.index('id="sales-close-value-script"'),tools.start())
  for line in ('$3,000 U.S. for each thirty-day period','$1,500 for launch','six qualified leads in each active, funded thirty-day period','more of their bread-and-butter jobs'):
   self.assertIn(line,html)
  section=html.split('id="sales-objections"',1)[1].split('id="sales-close-script"',1)[0]
  self.assertEqual(section.count('<details class="sales-objection"'),14)
  for line in ('What makes it feel too expensive for you?','What happened last time?','What part are you still weighing up?','What would be different for you in January?','What would be most useful for you to see?'):
   self.assertIn(line,section)
  self.assertIn('After they agree: payment and onboarding',html)
  self.assertIn('id="sales-extra-renewal_budget"',html)
  self.assertIn('id="sales-saved-meetings"',html)
 def test_revised_question_flow_keeps_saved_answers_and_adds_objection_notes(self):
  initial=self.client.get(self.route).json
  old_answers={'current_leads':'Referrals bring our best jobs','lead_quality':'Local stamped patio projects','decision':'Pat decides','concrete_constraints':'Pump access needed','concerns':'Wants proof first'}
  saved=self.client.post(self.route,json={'revision':initial['revision'],'data':initial['data'],'answers':old_answers},headers=self.headers)
  self.assertEqual(saved.status_code,200)
  defs=self.client.get('/api/sales-call/questions').json
  common=dict(defs['common']);self.assertNotIn('frustrating',common['current_leads']);self.assertNotIn('when would you want to start',common['decision']);self.assertIn('before you drive out',common['lead_quality'])
  self.assertEqual(self.client.get(self.route).json['answers'],old_answers)
  answers={**old_answers,'growth_gap':'Referrals alone will not fill second crew','job_impact':'Could handle three more patios','staying_same':'Would need to reduce crew','objections':'Asked how leads are qualified'}
  updated=self.client.post(self.route,json={'revision':saved.json['revision'],'data':saved.json['data'],'answers':answers},headers=self.headers)
  self.assertEqual(updated.status_code,200);self.assertEqual(self.client.get(self.route).json['answers'],answers)
  page=self.client.get('/').text
  self.assertIn('5. Questions &amp; objections',page);self.assertIn('Open their presentation',page);self.assertNotIn('Questions for this trade',page)

 def test_one_discovery_sequence_replaces_trade_repeats_without_erasing_legacy_answers(self):
  from crm_sales_questions import validate
  defs=self.client.get('/api/sales-call/questions').json
  keys=[key for key,_ in defs['common']]
  self.assertEqual(len(keys),len(set(keys)))
  self.assertEqual(keys.count('ideal_jobs'),1);self.assertEqual(keys.count('declined_work'),1)
  self.assertTrue(all(not prompts for prompts in defs['specific'].values()))
  self.assertNotIn('excavation_equipment',keys)
  legacy={'trade':'Excavation','excavation_work':'House pads','excavation_equipment':'Existing crew notes','excavation_constraints':'No steep sites','growth_gap':'Old planning notes','staying_same':'Existing saved answer'}
  self.assertEqual(validate(legacy),legacy)
  current=self.client.get(self.route).json
  answers={'ideal_jobs':'House pads','declined_work':'Small repair jobs and sites outside our area'}
  saved=self.client.post(self.route,json={'revision':current['revision'],'data':current['data'],'answers':answers},headers=self.headers)
  self.assertEqual(saved.status_code,200);self.assertEqual(self.client.get(self.route).json['answers'],answers)

 def test_coaching_roundtrip_is_per_prospect_and_preserves_lead_and_calls(self):
  initial=self.client.get(self.route).json
  self.assertEqual(initial['coaching'],{})
  coaching={
   'opening':{'warmth':1,'discussed':True,'notes':'Needs a clearer agenda'},
   'questions':{'warmth':2,'discussed':True,'concerns':['budget','trust'],'resolved':['budget'],'notes':'Ask for their previous agency experience',
                'responses':{'trust-old_123':{'prompt':'  What happened with the last agency?\n','answer':'They stopped answering.\n  Keep this detail.'}}},
   'presentation':{'warmth':3,'concerns':['lead_quality']},
   'objections':{'concerns':['timing'],'resolved':['timing']},
   'close':{'warmth':2,'position':'considering','notes':'Wants to speak with the other owner'}}
  before=store.list_leads();counts=crm_calling.call_counts()
  result=self.client.post(self.route,json={'revision':initial['revision'],'data':initial['data'],'answers':{'goals':'Fill the second crew'},'coaching':coaching},headers=self.headers)
  self.assertEqual(result.status_code,200);saved=result.json
  self.assertEqual(saved['revision'],1)
  self.assertEqual(self.client.get(self.route).json['coaching'],saved['coaching'])
  self.assertEqual(saved['coaching']['questions']['resolved'],['budget'])
  self.assertEqual(saved['coaching']['questions']['responses'],coaching['questions']['responses'])
  self.assertEqual(saved['coaching']['close']['position'],'considering')
  self.assertEqual(store.list_leads(),before);self.assertEqual(crm_calling.call_counts(),counts)
  other=store.add_lead('Other booked contractor',phone='6025550101')
  self.assertEqual(self.client.get(f'/api/leads/{other}/sales-call').json['coaching'],{})
  with store.connect() as con:self.assertEqual(con.execute('SELECT text FROM crm_call_notes WHERE lead_id=?',(self.id,)).fetchone()[0],'Private call notes')

 def test_old_client_save_omitting_coaching_preserves_answers_and_checkins(self):
  initial=self.client.get(self.route).json
  answers={'current_leads':'Referrals','call_notes':'x'*4500}
  first=self.client.post(self.route,json={'revision':0,'data':initial['data'],'answers':answers,'coaching':{'questions':{'warmth':2,'concerns':['capacity'],'responses':{'capacity_a':{'prompt':'How many jobs?','answer':'Three more.'}}}}},headers=self.headers).json
  data={**first['data'],'services':'Stamped patios'}
  legacy=self.client.post(self.route,json={'revision':first['revision'],'data':data},headers=self.headers)
  self.assertEqual(legacy.status_code,200)
  self.assertEqual(legacy.json['coaching'],first['coaching']);self.assertEqual(legacy.json['answers'],answers)
  updated=self.client.post(self.route,json={'revision':legacy.json['revision'],'data':data,'answers':{**answers,'capacity':'Three jobs'}},headers=self.headers)
  self.assertEqual(updated.status_code,200);self.assertEqual(updated.json['coaching'],first['coaching'])
  self.assertEqual(updated.json['data']['services'],'Stamped patios')

 def test_coaching_snapshot_defaults_replaces_sections_and_can_clear(self):
  initial=self.client.get(self.route).json
  first=self.client.post(self.route,json={'revision':0,'data':initial['data'],'answers':{'concerns':'Keep this answer'},'coaching':{'questions':{'warmth':3,'discussed':True,'concerns':['budget'],'resolved':['budget'],'notes':'Cost answered'},'close':{'position':'open'}}},headers=self.headers).json
  second=self.client.post(self.route,json={'revision':first['revision'],'data':first['data'],'coaching':{'questions':{},'close':{}}},headers=self.headers)
  self.assertEqual(second.status_code,200)
  default={'warmth':None,'discussed':False,'concerns':[],'resolved':[],'notes':'','responses':{}}
  self.assertEqual(second.json['coaching'],{'questions':default,'close':{**default,'position':''}})
  third=self.client.post(self.route,json={'revision':second.json['revision'],'data':second.json['data'],'coaching':{'opening':{'notes':'New opening note'}}},headers=self.headers).json
  self.assertEqual(set(third['coaching']),{'opening'})
  cleared=self.client.post(self.route,json={'revision':third['revision'],'data':third['data'],'coaching':{}},headers=self.headers)
  self.assertEqual(cleared.status_code,200);self.assertEqual(cleared.json['coaching'],{})
  self.assertEqual(cleared.json['answers'],{'concerns':'Keep this answer'})

 def test_invalid_coaching_never_changes_saved_worksheet(self):
  initial=self.client.get(self.route).json
  valid=self.client.post(self.route,json={'revision':0,'data':{**initial['data'],'services':'Original facts'},'answers':{'goals':'Original answer'},'coaching':{'opening':{'warmth':2,'notes':'Original note'}}},headers=self.headers).json
  invalid=[None,[],{'unknown':{}},{'opening':None},{'opening':{'dig_deeper':'Not a field'}},
   *({'opening':{'warmth':v}} for v in (True,False,0,4,1.0,'1')),
   {'opening':{'discussed':1}},{'opening':{'concerns':'budget'}},{'opening':{'concerns':['unknown']}},
   {'opening':{'concerns':[{}]}},{'opening':{'concerns':['budget','budget']}},
   {'opening':{'resolved':['budget']}},{'opening':{'resolved':False}},
   {'opening':{'notes':None}},{'opening':{'notes':'x'*3001}},
   {'opening':{'position':'open'}},{'close':{'position':'yes'}},{'close':{'position':None}}]
  for coaching in invalid:
   with self.subTest(coaching=coaching):
    result=self.client.post(self.route,json={'revision':valid['revision'],'data':initial['data'],'answers':{'goals':'Must not overwrite'},'coaching':coaching},headers=self.headers)
    self.assertEqual(result.status_code,400)
    current=self.client.get(self.route).json
    self.assertEqual(current['revision'],valid['revision']);self.assertEqual(current['data'],valid['data'])
    self.assertEqual(current['answers'],valid['answers']);self.assertEqual(current['coaching'],valid['coaching'])

 def test_adaptive_response_validation_and_exact_text_bounds(self):
  initial=self.client.get(self.route).json
  responses={f'q_{i}':{'prompt':'p'*1500,'answer':'a'*5000} for i in range(30)}
  responses['q_0']={'prompt':'  Exact question?\n','answer':'  Exact answer.\n'}
  saved=self.client.post(self.route,json={'revision':0,'data':initial['data'],'coaching':{'questions':{'notes':'n'*3000,'responses':responses}}},headers=self.headers)
  self.assertEqual(saved.status_code,200);self.assertEqual(saved.json['coaching']['questions']['responses'],responses)
  self.assertEqual(len(saved.json['coaching']['questions']['notes']),3000)
  invalid=[None,[],{**responses,'q_30':{'prompt':'Extra','answer':''}},
   {'1bad':{'prompt':'Q','answer':'A'}},{'Bad':{'prompt':'Q','answer':'A'}},
   {'bad key':{'prompt':'Q','answer':'A'}},{'a'*81:{'prompt':'Q','answer':'A'}},
   {'q':None},{'q':{'prompt':'Missing answer'}},{'q':{'prompt':'Q','answer':'A','extra':''}},
   {'q':{'prompt':False,'answer':'A'}},{'q':{'prompt':'Q','answer':2}},
   {'q':{'prompt':'p'*1501,'answer':''}},{'q':{'prompt':'Q','answer':'a'*5001}}]
  for value in invalid:
   with self.subTest(response=value):
    result=self.client.post(self.route,json={'revision':saved.json['revision'],'data':saved.json['data'],'coaching':{'questions':{'responses':value}}},headers=self.headers)
    self.assertEqual(result.status_code,400)
  current=self.client.get(self.route).json
  self.assertEqual(current['revision'],saved.json['revision']);self.assertEqual(current['coaching'],saved.json['coaching'])

 def test_stale_coaching_save_cannot_overwrite_new_answers_or_facts(self):
  initial=self.client.get(self.route).json
  first=self.client.post(self.route,json={'revision':0,'data':{**initial['data'],'services':'Current facts'},'answers':{'goals':'Current goal'},'coaching':{'questions':{'responses':{'old_prompt':{'prompt':'Old prompt?','answer':'Its answer'}}}}},headers=self.headers).json
  second=self.client.post(self.route,json={'revision':first['revision'],'data':first['data'],'answers':first['answers'],'coaching':{'questions':{'responses':{**first['coaching']['questions']['responses'],'new_prompt':{'prompt':'New prompt?','answer':''}}}}},headers=self.headers).json
  stale=self.client.post(self.route,json={'revision':first['revision'],'data':initial['data'],'answers':{'goals':'Stale goal'},'coaching':{'opening':{'warmth':1}}},headers=self.headers)
  self.assertEqual(stale.status_code,409)
  current=self.client.get(self.route).json
  for key in ('revision','data','answers','coaching'):self.assertEqual(current[key],second[key])
  self.assertEqual(current['coaching']['questions']['responses']['old_prompt']['answer'],'Its answer')
  self.assertEqual(current['coaching']['questions']['responses']['new_prompt']['answer'],'')

 def test_coaching_migration_preserves_legacy_facts_answers_and_revision(self):
  facts={'services':'Legacy pavers','service_areas':'Phoenix','google_reviews':'25 reviews','project_photos':'Completed-project photos verified','sources':'Original source'}
  for with_answers in (False,True):
   with self.subTest(with_answers=with_answers):
    answers={'current_leads':'Legacy referrals'} if with_answers else {}
    with store.connect() as con:
     con.execute('DROP TABLE IF EXISTS crm_sales_call_facts')
     con.execute('CREATE TABLE crm_sales_call_facts (lead_id INTEGER PRIMARY KEY REFERENCES crm_leads(id),data TEXT NOT NULL,revision INTEGER NOT NULL,updated_at TEXT NOT NULL'+(",answers TEXT NOT NULL DEFAULT '{}'" if with_answers else '')+')')
     columns='lead_id,data,revision,updated_at'+(',answers' if with_answers else '')
     values=[self.id,json.dumps(facts),7,'2026-11-01T00:00:00+00:00']+([json.dumps(answers)] if with_answers else [])
     con.execute('INSERT INTO crm_sales_call_facts ('+columns+') VALUES ('+','.join('?' for _ in values)+')',values)
    legacy=self.client.get(self.route).json
    self.assertEqual(legacy['coaching'],{});self.assertEqual(legacy['revision'],7)
    self.assertEqual(legacy['data'],facts);self.assertEqual(legacy['answers'],answers)
    saved=self.client.post(self.route,json={'revision':7,'data':legacy['data'],'coaching':{'close':{'position':'not_now'}}},headers=self.headers)
    self.assertEqual(saved.status_code,200);self.assertEqual(saved.json['revision'],8)
    self.assertEqual(saved.json['data'],facts);self.assertEqual(saved.json['answers'],answers)

 def test_closing_positions_are_notes_and_never_change_customer_status(self):
  initial=self.client.get(self.route).json;before=store.list_leads();counts=crm_calling.call_counts()
  current=initial
  for position in ('','open','considering','not_now','no'):
   result=self.client.post(self.route,json={'revision':current['revision'],'data':current['data'],'coaching':{'close':{'position':position,'concerns':['fit','lead_quality','budget','trust','capacity','decision','timing'],'resolved':['fit','lead_quality','budget','trust','capacity','decision','timing']}}},headers=self.headers)
   self.assertEqual(result.status_code,200);current=result.json
   self.assertEqual(current['coaching']['close']['position'],position)
   self.assertEqual(current['status'],'Call booked')
  self.assertEqual(store.list_leads(),before);self.assertEqual(crm_calling.call_counts(),counts)

 def test_simultaneous_first_requests_recover_coaching_column_race(self):
  import crm_sales_call as sales
  facts={'services':'Legacy concrete'};answers={'goals':'Keep the saved goal'}
  with store.connect() as con:
   con.execute("CREATE TABLE crm_sales_call_facts (lead_id INTEGER PRIMARY KEY REFERENCES crm_leads(id),data TEXT NOT NULL,revision INTEGER NOT NULL,updated_at TEXT NOT NULL,answers TEXT NOT NULL DEFAULT '{}')")
   con.execute('INSERT INTO crm_sales_call_facts VALUES(?,?,?,?,?)',(self.id,json.dumps(facts),4,'2026-11-01T00:00:00+00:00',json.dumps(answers)))
  barrier=threading.Barrier(2);lock=threading.Lock();attempts=[];duplicates=[];failures=[]
  class RacingConnection:
   def __init__(self,con):self.con=con;self.first_columns=True
   def execute(self,sql,*args):
    if sql=='PRAGMA table_info(crm_sales_call_facts)' and self.first_columns:
     self.first_columns=False
     snapshot=self.con.execute(sql,*args).fetchall()
     barrier.wait(timeout=5) # Both requests must see the column missing before either ALTER.
     return snapshot
    if sql.startswith('ALTER TABLE crm_sales_call_facts ADD COLUMN coaching '):
     with lock:attempts.append(sql)
     try:return self.con.execute(sql,*args)
     except sqlite3.OperationalError as error:
      with lock:duplicates.append(str(error))
      raise
    return self.con.execute(sql,*args)
  def migrate():
   try:
    with store.connect() as con:sales.schema(RacingConnection(con))
   except Exception as error:
    with lock:failures.append(error)
  threads=[threading.Thread(target=migrate) for _ in range(2)]
  for thread in threads:thread.start()
  for thread in threads:thread.join(timeout=10)
  self.assertFalse(any(thread.is_alive() for thread in threads));self.assertEqual(failures,[])
  self.assertEqual(len(attempts),2);self.assertEqual(len(duplicates),1)
  self.assertIn('duplicate column name: coaching',duplicates[0].lower())
  with store.connect() as con:
   columns=[r[1] for r in con.execute('PRAGMA table_info(crm_sales_call_facts)')]
   row=con.execute('SELECT * FROM crm_sales_call_facts WHERE lead_id=?',(self.id,)).fetchone()
   self.assertEqual(columns.count('coaching'),1);self.assertEqual(json.loads(row['coaching']),{})
   self.assertEqual(json.loads(row['data']),facts);self.assertEqual(json.loads(row['answers']),answers)
   self.assertEqual(row['revision'],4);self.assertEqual(row['updated_at'],'2026-11-01T00:00:00+00:00')

 def test_failed_coaching_migration_is_not_suppressed_when_column_is_absent(self):
  import crm_sales_call as sales
  class FailingConnection:
   def __init__(self,con):self.con=con
   def execute(self,sql,*args):
    if sql.startswith('ALTER TABLE crm_sales_call_facts ADD COLUMN coaching '):
     raise sqlite3.OperationalError('simulated migration I/O failure')
    return self.con.execute(sql,*args)
  with store.connect() as con:
   con.execute("CREATE TABLE crm_sales_call_facts (lead_id INTEGER PRIMARY KEY REFERENCES crm_leads(id),data TEXT NOT NULL,revision INTEGER NOT NULL,updated_at TEXT NOT NULL,answers TEXT NOT NULL DEFAULT '{}')")
   with self.assertRaisesRegex(sqlite3.OperationalError,'simulated migration I/O failure'):
    sales.schema(FailingConnection(con))
   self.assertNotIn('coaching',[r[1] for r in con.execute('PRAGMA table_info(crm_sales_call_facts)')])

if __name__=='__main__':unittest.main()
