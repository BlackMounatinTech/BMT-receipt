import os
import tempfile
import unittest
from unittest.mock import patch
import crm_calling as calling
import crm_store as store
import crm_web


class CallFavoriteTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        env=patch.dict(os.environ,BMT_DATA_DIR=self.temp.name);env.start();self.addCleanup(env.stop)
        batch=calling.import_list('Favorite test',[dict(company='A contractor',phone='2125550123',email='owner@example.com',location='',contact='',website='',need='',call_zone='')],commit=True)
        self.lead=calling.items(batch['list_id'])[0]
        self.client=crm_web.app.test_client();self.client.get('/')
        with self.client.session_transaction() as session:self.headers={'X-CSRF-Token':session['csrf']}
        self.url=f"/api/calling/leads/{self.lead['id']}/favorite"

    def star(self, revision=None):
        return self.client.post(self.url,headers=self.headers,json={'revision':self.lead['revision'] if revision is None else revision})

    def test_star_persists_in_prospects_preserving_notes_without_call_or_booking(self):
        calling.save_notes(self.lead['id'],'Email tomorrow with the patio details',0)
        counts=calling.call_counts()
        result=self.star();self.assertEqual(result.status_code,200)
        row=next(l for l in store.list_leads() if l['id']==self.lead['id'])
        self.assertEqual((row['stage'],row['email']),('Prospect','owner@example.com'))
        with store.connect() as con:
            self.assertEqual(con.execute('SELECT text FROM crm_call_notes WHERE lead_id=?',(row['id'],)).fetchone()[0],'Email tomorrow with the patio details')
            self.assertEqual(con.execute('SELECT COUNT(*) FROM crm_call_events').fetchone()[0],0)
            self.assertIsNone(row['booked_at'])
            self.assertEqual(con.execute('SELECT COUNT(*) FROM crm_notes WHERE lead_id=?',(row['id'],)).fetchone()[0],1)
        self.assertEqual(calling.call_counts(),counts)
        self.assertEqual(self.star().status_code,200)
        with store.connect() as con:self.assertEqual(con.execute('SELECT COUNT(*) FROM crm_notes WHERE lead_id=?',(row['id'],)).fetchone()[0],1)

    def test_conflicts_and_closed_leads_are_protected_and_csrf_required(self):
        self.assertEqual(self.client.post(self.url,json={'revision':0}).status_code,403)
        with store.connect() as con:con.execute('UPDATE crm_leads SET revision=revision+1 WHERE id=?',(self.lead['id'],))
        self.assertEqual(self.star().status_code,409)
        with store.connect() as con:con.execute("UPDATE crm_leads SET status='Won' WHERE id=?",(self.lead['id'],))
        self.assertEqual(self.star(self.lead['revision']+1).status_code,400)

    def test_sync_removed(self):
        self.assertEqual(self.client.get('/api/calling/session').status_code,404)
        self.assertNotIn('call-sync-enabled',self.client.get('/').text)
