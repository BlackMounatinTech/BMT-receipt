import os
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import crm_calling as calling
import crm_booking as booking
import crm_schedules as schedules
import crm_store as store
import crm_web


class CRMLoadingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        env=patch.dict(os.environ,BMT_DATA_DIR=self.temp.name);env.start();self.addCleanup(env.stop)
        self.client=crm_web.app.test_client();self.client.get('/')
        self.lead=store.add_lead('Calling company',phone='2125550123',stage='Cold')
        with store.connect() as con:
            calling.schema(con);booking.schema(con)
            self.assertEqual(con.execute('PRAGMA journal_mode').fetchone()[0],'wal')

    def test_picker_does_not_build_unselected_queues(self):
        with patch.object(calling,'items',side_effect=AssertionError('Built an unselected queue')),patch.object(schedules,'imported',side_effect=AssertionError('Loaded all calling leads')):
            response=self.client.get('/api/calling/lists?summary=1')
        self.assertEqual(response.status_code,200)
        self.assertIn('schedule:morning',[l['id'] for l in response.json['lists']])

    def test_workspace_reads_are_scoped_and_private_research_stays_hidden(self):
        prospect=store.add_lead('Interested',phone='2125550124',stage='Prospect')
        customer=store.add_lead('Customer',phone='2125550125',stage='Prospect')
        with store.connect() as con:con.execute("UPDATE crm_leads SET status='Won' WHERE id=?",(customer,))
        self.assertEqual({r['id'] for r in self.client.get('/api/leads?view=prospects').json['leads']},{prospect,customer})
        self.assertEqual([r['id'] for r in self.client.get('/api/leads?view=customers').json['leads']],[customer])
        self.assertEqual(self.client.get('/api/leads?view=calendar').json['leads'],[])
        self.assertEqual(self.client.get('/api/leads?view=invalid').status_code,400)
        self.assertEqual(self.client.get(f'/api/leads/{self.lead}').json['lead']['company'],'Calling company')

    def test_counter_can_read_while_another_device_is_saving_notes(self):
        ready=threading.Event();release=threading.Event();errors=[]
        def write():
            try:
                with store.connect() as con:
                    con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',(self.lead,'Michael','A draft being saved',store.now()))
                    ready.set();release.wait(3)
            except Exception as exc:errors.append(exc);ready.set()
        worker=threading.Thread(target=write);worker.start()
        try:
            self.assertTrue(ready.wait(2));start=time.monotonic()
            self.assertEqual(calling.call_counts()['total'],0)
            self.assertLess(time.monotonic()-start,1)
        finally:release.set();worker.join(3)
        self.assertFalse(errors)

    def test_booking_list_reuses_its_open_connection(self):
        # A completed job must not open a second connection inside a live reader.
        import json
        with store.connect() as con:
            details={'start':'2030-01-01T17:00:00+00:00','host':{'name':'Michael'}}
            con.execute("INSERT INTO crm_booking_jobs(id,lead_id,state,busy,payload,updated_at) VALUES(?,?,'complete',0,?,?)",('fixture',self.lead,json.dumps(details),store.now()))
        original=store.connect;calls=[]
        def connect():calls.append(True);return original()
        with patch.object(store,'connect',side_effect=connect):result=self.client.get('/api/booking/jobs')
        self.assertEqual(result.status_code,200);self.assertEqual(len(calls),1)

    def test_only_versioned_public_assets_are_cached(self):
        with self.client.get('/crm-assets/calling.js?v=fixture') as response:
            self.assertIn('max-age=',response.headers['Cache-Control'])
        self.assertEqual(self.client.get('/api/leads').headers['Cache-Control'],'no-store')
        self.assertEqual(self.client.get('/').headers['Cache-Control'],'no-store')
