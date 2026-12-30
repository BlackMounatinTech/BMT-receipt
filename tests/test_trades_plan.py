import copy,json,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from test_trades_brief import BriefTest as Base,BRIEF
# The same plan the call script checks use, so the CRM and the page agree on the shape.
PLAN=json.loads((Path(__file__).parent/'plan_fixture.json').read_text(encoding='utf-8'))
def tweak(**kw):
 p=copy.deepcopy(PLAN);p.update(kw);return p
def without(key):
 p=copy.deepcopy(PLAN);del p[key];return p
class PlanTest(Base):
 def test_plan_saves_trims_survives_import_and_can_be_removed(self):
  self.worker(op='import',rows=[self.row()]);self.worker(op='brief',id='abc',brief=BRIEF);self.assertNotIn('plan',self.lead())
  self.assertEqual(self.worker(op='plan',id='abc',plan=tweak(confirm='  So you launch on February 20.  ')).status_code,200)
  self.worker(op='import',rows=[self.row()])
  got=self.lead()['plan'];self.assertEqual(got,tweak(confirm='So you launch on February 20.'));self.assertEqual(self.lead()['brief'],BRIEF)
  empty=tweak(watch=[],ready=[],owed=[],videos=[],objections={})
  self.assertEqual(self.worker(op='plan',id='abc',plan=empty).status_code,200);l=self.lead()['plan'];self.assertEqual((l['owed'],l['videos'],l['objections']),([],[],{}))
  self.assertEqual(self.worker(op='plan',id='abc',plan=None).status_code,200);self.assertNotIn('plan',self.lead());self.assertEqual(self.lead()['brief'],BRIEF)
 def test_every_objection_and_card_round_trips(self):
  self.worker(op='import',rows=[self.row()])
  full=tweak(objections={k:'Ammo for '+k for k in ('price','think','partner','busy','guide','works','someone')},
   pains=[dict(title='T%d'%i,ask='A%d?'%i,ammo='M%d'%i) for i in range(8)],levers=[dict(title='L%d'%i,ask='B%d?'%i,ammo='N%d'%i) for i in range(8)],
   videos=[dict(title='V%d'%i,channel='Chan',url='https://www.youtube.com/watch?v=abcdefghi%02d'%i,why='Why') for i in range(6)])
  self.assertEqual(self.worker(op='plan',id='abc',plan=full).status_code,200);self.assertEqual(self.lead()['plan'],full)
 def test_chat_overview_is_optional_and_saved(self):
  self.worker(op='import',rows=[self.row()]);told=tweak(chat=['You offered a call.','They said yes.'])
  self.assertEqual(self.worker(op='plan',id='abc',plan=told).status_code,200);self.assertEqual(self.lead()['plan'],told)
 def test_bad_plans_are_refused_and_nothing_changes(self):
  self.worker(op='import',rows=[self.row()]);self.worker(op='plan',id='abc',plan=PLAN)
  card=PLAN['pains'][0];video=PLAN['videos'][0]
  bad=[{},'x',[],tweak(extra='x'),without('build'),without('rapport'),without('pains'),without('videos'),without('objections'),
   tweak(confirm=''),tweak(confirm=5),tweak(confirm='x'*701),tweak(offer=' '),tweak(build=None),tweak(example=['x']),
   tweak(rapport=['a','b']),tweak(rapport=['a']*11),tweak(check=[]),tweak(steps=[]),tweak(recap=[]),tweak(about=[]),tweak(check='one'),tweak(steps=[1]),tweak(watch=['']),tweak(owed=['a']*4),tweak(ready=['a']*4),tweak(watch=['a']*7),tweak(about=['a']*9),tweak(chat=[]),tweak(chat='x'),tweak(chat=['']),tweak(chat=['a']*9),
   tweak(pains=[]),tweak(levers=[]),tweak(pains=[card]*9),tweak(pains=['x']),tweak(pains=[dict(card,extra='x')]),tweak(pains=[{k:v for k,v in card.items() if k!='ammo'}]),
   tweak(pains=[dict(card,title='')]),tweak(pains=[dict(card,title='x'*121)]),tweak(pains=[dict(card,ask='x'*401)]),tweak(levers=[dict(card,ammo='x'*701)]),tweak(levers=[dict(card,ask=3)]),
   tweak(videos=[video]*7),tweak(videos='none'),tweak(videos=[dict(video,url='http://www.youtube.com/watch?v=abcdefghijk')]),tweak(videos=[dict(video,url='https://evil.example/watch?v=abcdefghijk')]),
   tweak(videos=[dict(video,url='https://www.youtube.com/watch?v=abcdefghijk&x=1')]),tweak(videos=[dict(video,url='javascript:alert(1)')]),tweak(videos=[dict(video,url='https://www.youtube.com/watch?v=short')]),
   tweak(videos=[dict(video,title='')]),tweak(videos=[dict(video,channel='x'*101)]),tweak(videos=[dict(video,why='x'*501)]),tweak(videos=[dict(video,extra='x')]),
   tweak(objections={'rude':'x'}),tweak(objections={'price':''}),tweak(objections={'price':'x'*701}),tweak(objections=['price']),tweak(objections='price'),
   tweak(zone='Central'),tweak(zone='America/Chicago; drop'),tweak(zone='../etc/passwd'),tweak(zone=7),tweak(zone='')]
  for plan in bad:self.assertEqual(self.worker(op='plan',id='abc',plan=plan).status_code,400,str(plan)[:160])
  self.assertEqual(self.worker(op='plan',id='nope',plan=PLAN).status_code,400);self.assertEqual(self.lead()['plan'],PLAN)
 def test_a_script_is_kept_and_checked(self):
  self.worker(op='import',rows=[self.row()]);step=dict(title='Say hi',say='Hey',they='Hi',why='Be nice');good=dict(PLAN,script=[step]*3,tree=[dict(pain='P',back='K',ask='A',why='B',next=[dict(hear='C',ask='D',then='E')])]*2)
  self.assertEqual(self.worker(op='plan',id='abc',plan=good).status_code,200);self.assertEqual(self.lead()['plan']['script'],[step]*3)
  for bad in ([step],[step]*17,[dict(step,x='y')]*3,'hi'):self.assertEqual(self.worker(op='plan',id='abc',plan=dict(PLAN,script=bad)).status_code,400)
  for bad in ([],[dict(ask='A',why='B',next=[dict(hear='C',ask='D',then='E')])]*2,[dict(pain='P',back='K',ask='A',why='B',next=[])]*2,[dict(pain='P',back='K',ask='A',why='B')]*2,[dict(pain='P',back='K',ask='A',why='B',next=[dict(hear='C')])]*2,'x'):self.assertEqual(self.worker(op='plan',id='abc',plan=dict(PLAN,tree=bad)).status_code,400)
 def test_a_plan_from_the_first_format_is_refused(self):
  old=dict(zone='America/Chicago',opener='Hi',confirm='x',check=['a'],example='e',steps=['s'],watch=[],ready=[],owed=[],recap=['r'],build='around x.')
  self.worker(op='import',rows=[self.row()]);self.assertEqual(self.worker(op='plan',id='abc',plan=old).status_code,400);self.assertNotIn('plan',self.lead())
 def test_plan_never_reaches_the_practice_buyer_and_the_script_needs_sign_in(self):
  self.worker(op='import',rows=[self.row()]);self.worker(op='brief',id='abc',brief=BRIEF);self.worker(op='plan',id='abc',plan=PLAN)
  r=self.client.get('/trades/practice/abc');self.assertEqual(r.status_code,200);self.assertNotIn('plan',r.json);body=r.get_data(as_text=True)
  for text in (PLAN['confirm'],PLAN['build'],PLAN['offer'],PLAN['pains'][0]['ammo'],PLAN['levers'][0]['ammo'],PLAN['objections']['price'],PLAN['videos'][0]['url'],PLAN['about'][0]):self.assertNotIn(text,body)
  js=self.client.get('/trades/call_script.js');self.assertEqual(js.status_code,200);self.assertIn(b'callScript',js.data);self.assertIn('no-store',js.headers['Cache-Control'])
  page=self.client.get('/trades/');self.assertIn(b'/trades/call_script.js',page.data);self.assertNotIn(b'data-objections',page.data)
  with self.client.session_transaction() as s:s.clear()
  self.assertEqual(self.client.get('/trades/call_script.js').status_code,401)
del Base
if __name__=='__main__':unittest.main()
