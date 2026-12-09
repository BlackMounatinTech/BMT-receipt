import os
import tempfile
import unittest
from unittest.mock import patch
import crm_calling
import crm_call_sync
import crm_store
import crm_web


class SharedCursorTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env=patch.dict(os.environ,BMT_DATA_DIR=self.temp.name)
        self.env.start();self.addCleanup(self.env.stop)
        batch=crm_calling.import_list('Sync test',[dict(company=name,phone=phone,email='',location='',contact='',website='',need='',call_zone='') for name,phone in [('One','2125550123'),('Two','2125550124')]],commit=True)
        self.list_id=batch['list_id']
        self.rows=crm_calling.items(self.list_id)
        self.phone=crm_web.app.test_client();self.desktop=crm_web.app.test_client()
        self.phone.get('/')
        with self.phone.session_transaction() as session:self.headers={'X-CSRF-Token':session['csrf']}

    def select(self,revision,lead=None):
        return self.phone.post('/api/calling/session',headers=self.headers,json=dict(revision=revision,list_id=self.list_id,lead_id=lead or self.rows[0]['id']))

    def test_two_devices_share_selection_without_logging_a_call(self):
        before=crm_calling.call_counts()
        self.assertEqual(self.desktop.get('/api/calling/session').json['revision'],0)
        selected=self.select(0)
        self.assertEqual(selected.status_code,200)
        self.assertEqual(self.desktop.get('/api/calling/session').json,selected.json)
        self.assertEqual(crm_calling.call_counts(),before)
        changed=self.select(1,self.rows[1]['id'])
        self.assertEqual(changed.json['lead_id'],self.rows[1]['id'])
        self.assertEqual(crm_calling.items(self.list_id)[0]['revision'],self.rows[0]['revision'])

    def test_stale_device_cannot_overwrite_and_unknown_leads_are_rejected(self):
        self.assertEqual(self.select(0).status_code,200)
        self.assertEqual(self.select(0,self.rows[1]['id']).status_code,409)
        self.assertEqual(self.select(1,999999).status_code,400)
        self.assertEqual(crm_call_sync.read()['lead_id'],self.rows[0]['id'])

    def test_write_requires_csrf_and_survives_new_client(self):
        self.assertEqual(self.phone.post('/api/calling/session',json={}).status_code,403)
        self.assertEqual(self.select(0).status_code,200)
        self.assertEqual(crm_web.app.test_client().get('/api/calling/session').json['revision'],1)
