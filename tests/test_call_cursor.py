import concurrent.futures
import json
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import crm_calling as calling
import crm_store as store
import crm_web


class SharedCallingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        env=patch.dict(os.environ,BMT_DATA_DIR=self.temp.name);env.start();self.addCleanup(env.stop)
        result=calling.import_list('Shared Calling',[dict(company=name,phone='212555012'+str(n),email='',location='',contact='',website='',need='',call_zone='') for n,name in enumerate(['One','Two','Three'])],commit=True)
        self.list_id=result['list_id'];self.leads=calling.items(self.list_id)
        self.clients=[crm_web.app.test_client(),crm_web.app.test_client()];self.headers=[]
        for client in self.clients:
            client.get('/')
            with client.session_transaction() as session:self.headers.append({'X-CSRF-Token':session['csrf']})
        self.assertEqual(self.clients[0].get('/api/calling/cursor').json['revision'],0)
        self.selected=self.select(0,self.leads[0]['id']).json

    def select(self, revision, lead, client=0):
        return self.clients[client].post('/api/calling/cursor',headers=self.headers[client],json={'revision':revision,'list_id':self.list_id,'lead_id':lead})

    def payload(self):
        return dict(revision=self.leads[0]['revision'],outcome='No answer',note='',cursor_revision=self.selected['revision'],next_ids=[l['id'] for l in self.leads[1:]])

    def record(self, client=0, payload=None):
        return self.clients[client].post(f"/api/calling/lists/{self.list_id}/{self.leads[0]['id']}/outcome",headers=self.headers[client],json=payload or self.payload())

    def test_two_devices_advance_once_and_reads_are_small(self):
        before=calling.call_counts()
        self.assertEqual(before['total'],0)
        self.assertEqual(self.clients[1].get('/api/calling/cursor?after=1').json,{'revision':1,'unchanged':True})
        result=self.record();self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(result.json['cursor']['lead_id'],self.leads[1]['id'])
        peer=self.clients[1].get('/api/calling/cursor?after=1').json
        self.assertEqual(peer['lead_id'],self.leads[1]['id'])
        self.assertEqual(peer['completed_lead_ids'],[self.leads[0]['id']])
        self.assertEqual(self.record(1).status_code,409)
        self.assertEqual(calling.call_counts()['total'],1)
        with store.connect() as con:self.assertEqual(con.execute('SELECT COUNT(*) FROM crm_notes').fetchone()[0],1)

    def test_simultaneous_taps_record_exactly_one_call(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(self.record,[0,1]))
        self.assertEqual(sorted(r.status_code for r in results),[200,409])
        self.assertEqual(calling.call_counts()['total'],1)
        self.assertEqual(self.clients[0].get('/api/calling/cursor').json['revision'],2)

    def test_manual_next_rejects_an_old_screen_without_logging_a_call(self):
        self.assertEqual(self.select(1,self.leads[1]['id']).status_code,200)
        self.assertEqual(self.record(1).status_code,409)
        self.assertEqual(calling.call_counts()['total'],0)
        self.assertEqual(self.select(1,self.leads[2]['id'],1).status_code,409)

    def test_next_skips_a_company_already_called_elsewhere(self):
        calling.outcome(self.list_id,self.leads[1]['id'],self.leads[1]['revision'],'No answer')
        result=self.record();self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(result.json['cursor']['lead_id'],self.leads[2]['id'])

    def test_large_mobile_batch_advances_and_peer_syncs_without_queue_reload(self):
        # The production mobile queue has 2,281 leads. The former 2,000-ID
        # validation cap rejected every disposition before saving anything.
        with store.connect() as con:
            first=con.execute('SELECT * FROM crm_leads WHERE id=?',(self.leads[2]['id'],)).fetchone()
            columns=[k for k in first.keys() if k!='id']
            values=[first[k] for k in columns]
            for position in range(2500):
                lead_id=con.execute('INSERT INTO crm_leads ('+','.join(columns)+') VALUES ('+','.join('?' for _ in columns)+')',values).lastrowid
                con.execute('INSERT INTO crm_call_items(list_id,lead_id,position) VALUES(?,?,?)',(self.list_id,lead_id,position+3))
        payload=self.payload()
        payload['next_ids']=[row['id'] for row in calling.items(self.list_id) if row['id']!=self.leads[0]['id']]
        self.assertGreater(len(payload['next_ids']),2500)
        with patch.object(calling,'items',side_effect=AssertionError('Reloaded the entire queue')):
            result=self.record(payload=payload)
            self.assertEqual(result.status_code,200,result.json)
            self.assertEqual(result.json['cursor']['lead_id'],self.leads[1]['id'])
            peer=self.clients[1].get('/api/calling/cursor?after=1')
            self.assertEqual(peer.json['lead_id'],self.leads[1]['id'])
            self.assertEqual(self.record(1,payload).status_code,409)
        self.assertEqual(calling.call_counts()['total'],1)

    def test_invalid_transition_rolls_back_outcome_and_cursor(self):
        payload=self.payload();payload['next_ids']=['invalid']
        self.assertEqual(self.record(payload=payload).status_code,400)
        self.assertEqual(calling.call_counts()['total'],0)
        self.assertEqual(self.clients[0].get('/api/calling/cursor').json['revision'],1)

    def test_notes_and_calling_list_are_not_downloaded_on_unchanged_checks(self):
        calling.save_notes(self.leads[0]['id'],'Keep dictated notes',0)
        self.assertEqual(self.clients[1].get('/api/calling/cursor').json['lead']['call_notes'],'Keep dictated notes')
        with patch.object(calling,'items',side_effect=AssertionError('Built a full queue')):
            for _ in range(10):
                response=self.clients[1].get('/api/calling/cursor?after=1')
                self.assertEqual(response.status_code,200);self.assertLess(len(response.data),80)
            self.assertEqual(self.select(1,self.leads[1]['id']).status_code,200)

    def test_unchanged_cursor_read_does_not_wait_for_a_note_writer(self):
        ready=threading.Event();release=threading.Event();errors=[]
        def writer():
            try:
                with store.connect() as con:
                    con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',(self.leads[0]['id'],'Michael','Draft',store.now()))
                    ready.set();release.wait(3)
            except Exception as exc:errors.append(exc);ready.set()
        worker=threading.Thread(target=writer);worker.start()
        try:
            self.assertTrue(ready.wait(2));start=time.monotonic()
            response=self.clients[1].get('/api/calling/cursor?after=1')
            self.assertEqual(response.status_code,200);self.assertLess(time.monotonic()-start,1)
        finally:release.set();worker.join(3)
        self.assertFalse(errors)

    def test_cursor_posts_require_csrf(self):
        self.assertEqual(self.clients[0].post('/api/calling/cursor',json={}).status_code,403)

    def test_older_open_phone_tab_advances_newer_screens_without_duplicate_calls(self):
        payload=self.payload();payload.pop('cursor_revision');payload.pop('next_ids')
        result=self.record(payload=payload)
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(self.clients[1].get('/api/calling/cursor').json['lead_id'],self.leads[1]['id'])
        self.assertEqual(self.record(1).status_code,409)
        self.assertEqual(calling.call_counts()['total'],1)
