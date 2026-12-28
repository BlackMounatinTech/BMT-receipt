import sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).parent))
from test_trades_categories import CategoriesTest as Base
import trades.store as store
class AgentsTest(Base):
 def ui(self,csrf='x',**d):
  with self.client.session_transaction() as s:s['csrf']='x'
  return self.client.post('/trades/agents',json=d,headers={'X-CSRF-Token':csrf})
 def mac(self,**d):
  with patch('trades.agents.matches',return_value=True):return self.client.post('/trades/agents/worker',json=d)
 def item(self,**d):return self.mac(**{**dict(op='item',agent='followup',lead='abc',after='mabc',name='Test',url='https://instagram.com/test',title='Reply',why='They asked',body='Hey man, how did it go?',facts={'step':'Solve it'}),**d})
 def test_locks(self):
  self.assertEqual(self.ui('bad',op='status').status_code,403)
  self.assertEqual(self.client.post('/trades/agents/worker',json=dict(op='pulse')).status_code,403)
  with self.client.session_transaction() as s:s.clear()
  self.assertEqual(self.client.post('/trades/agents',json=dict(op='status')).status_code,401)
  self.assertEqual(self.client.get('/trades/agents.js').status_code,401)
 def test_page_renders_with_the_tab(self):
  page=self.client.get('/trades/');self.assertEqual(page.status_code,200)
  self.assertIn(b'id="agents"',page.data);self.assertIn(b'agents.js',page.data);self.assertEqual(self.client.get('/trades/agents.js').status_code,200);self.assertEqual(self.client.get('/trades/overview.js').status_code,200);self.assertIn(b'id="openDesk"',page.data)
 def test_loop_starts_off_and_switches(self):
  s=self.ui(op='status').json;self.assertIs(s['loop']['enabled'],False);self.assertIs(s['loop']['live'],False)
  self.assertEqual([a['agent'] for a in s['agents']],['qualification','followup','outreach','systems'])
  self.assertEqual(self.ui(op='loop',on=True,changed='old').status_code,409)
  s=self.ui(op='loop',on=True,every=30,changed='').json;self.assertIs(s['loop']['enabled'],True);self.assertEqual(s['loop']['every'],30)
  self.assertEqual(self.ui(op='loop',on=True,every=1,changed=s['loop']['changed']).status_code,400)
  self.ui(op='run',agent='outreach');m=self.mac(op='pulse',detail='Ready').json
  self.assertTrue(m['agents'][2]['requested']);self.assertIs(m['loop']['live'],True)
  s=self.ui(op='loop',on=False,every=30,changed=s['loop']['changed']).json
  self.assertIs(s['loop']['enabled'],False);self.assertIsNone(s['agents'][2]['requested'])
  self.assertIs(self.ui(op='agent',agent='systems',on=False).json['agents'][3]['enabled'],False)
  self.assertEqual(self.ui(op='agent',agent='nope',on=False).status_code,400)
 def test_one_run_at_a_time(self):
  self.assertEqual(self.mac(op='begin',agent='followup').status_code,200)
  self.assertEqual(self.mac(op='begin',agent='outreach').status_code,409)
  s=self.mac(op='finish',agent='followup',ok=True,detail='2 drafts',calls=1).json['agents'][1]
  self.assertIsNone(s['running']);self.assertEqual((s['ok'],s['detail'],s['calls']),(1,'2 drafts',1))
  self.assertEqual(self.mac(op='begin',agent='outreach').status_code,200)
 def test_draft_never_becomes_a_message_and_goes_stale(self):
  self.worker(op='import',rows=[self.row()])
  self.assertEqual(self.item().status_code,200);self.assertEqual(self.item().status_code,200)
  s=self.ui(op='status').json;self.assertEqual(len(s['items']),1);self.assertIs(s['items'][0]['stale'],False)
  self.assertIn('followup|abc|mabc',self.mac(op='pulse').json['seen'])
  s=self.ui(op='decide',id=s['items'][0]['id'],status='Used').json;self.assertEqual(s['items'][0]['status'],'Used')
  with store.db() as c:self.assertEqual(c.execute('select count(*) from messages').fetchone()[0],1)
  r=self.row();r['messages'].append(dict(r['messages'][0],id='in1',side='in',body='New reply',status='Received'))
  self.worker(op='import',rows=[r])
  x=self.ui(op='status').json['items'][0];self.assertIs(x['stale'],True);self.assertEqual(x['parent'],'in1')
  self.assertEqual(self.item().status_code,409)
  self.assertEqual(self.item(after='in1',body='Newer').status_code,200)
 def test_newer_draft_replaces_the_old_one(self):
  self.worker(op='import',rows=[self.row()]);self.item()
  r=self.row();r['messages'].append(dict(r['messages'][0],id='in1',side='in'));self.worker(op='import',rows=[r]);self.item(after='in1',body='Newer')
  self.assertEqual([x['body'] for x in self.ui(op='status').json['items']],['Newer'])
 def test_bad_or_excluded_items_are_refused(self):
  self.worker(op='import',rows=[self.row()])
  for bad in (dict(title=''),dict(url='javascript:x'),dict(body='x'*5001),dict(agent='nope'),dict(lead=''),dict(status='Sent')):self.assertEqual(self.item(**bad).status_code,400,bad)
  self.item();self.worker(op='exclude',ids=['abc'],reason='No')
  self.assertEqual(self.ui(op='status').json['items'],[]);self.assertEqual(self.item().status_code,409)
 def test_systems_notes_need_no_lead(self):
  for t in ('One','Two'):self.assertEqual(self.item(agent='systems',lead='',after='2026-12-28',title=t).status_code,200)
  self.assertEqual(len(self.ui(op='status').json['items']),2)
del Base
if __name__=='__main__':unittest.main()
