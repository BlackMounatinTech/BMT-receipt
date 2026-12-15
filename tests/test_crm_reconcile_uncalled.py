import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import crm_store as store
import crm_calling as calling

class ReconcileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get('BMT_DATA_DIR')
        os.environ['BMT_DATA_DIR'] = self.tmp.name
        self.a = store.add_lead('Existing concrete', phone='2065550100', stage='Cold')
        self.b = store.add_lead('New excavation', phone='2125550101', stage='Cold')
        with store.connect() as con:
            calling.schema(con)
            con.execute("INSERT INTO crm_call_lists(id,name,created_at) VALUES('target','Target',?)", (store.now(),))
            con.execute("INSERT INTO crm_call_items VALUES('target',?,1,NULL,NULL)", (self.a,))
    def tearDown(self):
        if self.old is None: os.environ.pop('BMT_DATA_DIR', None)
        else: os.environ['BMT_DATA_DIR'] = self.old
        self.tmp.cleanup()
    def rows(self, table):
        with store.connect() as con:
            return [tuple(r) for r in con.execute('SELECT * FROM '+table)]
    def test_append_reorder_idempotent_preserves_all_contacts(self):
        before = self.rows('crm_leads')
        result = calling.reconcile_uncalled_membership('target', dict(expected_ids=[self.a], ordered_ids=[self.b,self.a]))
        self.assertEqual(result['added'], 1)
        with store.connect() as con:
            self.assertEqual([r[0] for r in con.execute("SELECT lead_id FROM crm_call_items WHERE list_id='target' ORDER BY position")], [self.b,self.a])
        self.assertEqual(self.rows('crm_leads'), before)
        result = calling.reconcile_uncalled_membership('target', dict(expected_ids=[self.a,self.b], ordered_ids=[self.b,self.a]))
        self.assertEqual(result['added'], 0)
    def test_called_contact_rejected_atomically_and_history_retained(self):
        with store.connect() as con:
            con.execute("INSERT INTO crm_call_events(event_key,lead_id,outcome,created_at) VALUES('call',?,'No answer',?)",(self.b,store.now()))
            con.execute("UPDATE crm_call_items SET outcome='No answer',called_at=? WHERE list_id='target'",(store.now(),))
        before = self.rows('crm_call_items'); events = self.rows('crm_call_events')
        with self.assertRaises(ValueError):
            calling.reconcile_uncalled_membership('target', dict(expected_ids=[self.a], ordered_ids=[self.b]))
        self.assertEqual(self.rows('crm_call_items'), before)
        self.assertEqual(self.rows('crm_call_events'), events)
    def test_hidden_archived_membership_is_retained(self):
        with store.connect() as con:
            con.execute("UPDATE crm_leads SET stage='Archived' WHERE id=?", (self.a,))
            con.execute("INSERT INTO crm_call_items VALUES('target',?,2,NULL,NULL)", (self.b,))
        calling.reconcile_uncalled_membership('target', dict(expected_ids=[self.b], ordered_ids=[self.b]))
        with store.connect() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM crm_call_items WHERE list_id='target'").fetchone()[0], 2)

    def test_stale_membership_rejected(self):
        with self.assertRaises(store.Conflict):
            calling.reconcile_uncalled_membership('target', dict(expected_ids=[self.b],ordered_ids=[self.a,self.b]))
    def test_archived_and_booked_contacts_rejected(self):
        for field,value in [('stage','Archived'),('status','Call booked')]:
            with store.connect() as con:
                con.execute("UPDATE crm_leads SET stage='Cold',status='New' WHERE id=?",(self.b,))
                con.execute('UPDATE crm_leads SET '+field+'=? WHERE id=?',(value,self.b))
            with self.assertRaises(ValueError):
                calling.reconcile_uncalled_membership('target',dict(expected_ids=[self.a],ordered_ids=[self.a,self.b]))
    def test_historical_memberships_are_never_deleted_or_reset(self):
        with store.connect() as con:
            con.execute("UPDATE crm_call_items SET outcome='No answer',called_at='2026-12-01' WHERE list_id='target'")
        calling.reconcile_uncalled_membership('target',dict(expected_ids=[self.a],ordered_ids=[self.b]))
        with store.connect() as con:
            row=con.execute("SELECT outcome,called_at FROM crm_call_items WHERE list_id='target' AND lead_id=?",(self.a,)).fetchone()
            self.assertEqual(tuple(row),('No answer','2026-12-01'))

if __name__ == '__main__': unittest.main()
