"""CRM date edits retain the existing Zoom link and never contact providers."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import crm_booking as booking
import crm_store as store
import crm_appointments as appointments


class ConnectedRescheduleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.old=os.environ.get('BMT_DATA_DIR')
        os.environ['BMT_DATA_DIR']=self.tmp.name
        self.n=store.add_lead('Example Grading','Fernando','5550100','client@example.com')
        self.url='https://us05web.zoom.us/j/123456789?pwd=unchanged'
        store.update_lead(self.n,0,company='Example Grading',contact='Fernando',phone='5550100',email='client@example.com',need='',status='Call booked',call_date='2030-12-03',call_time='09:00',call_zone='Eastern',zoom_url=self.url)
        self.details={'company':'Example Grading','contact':'Fernando','email':'client@example.com',
            'host':{'id':'michael','name':'Michael','calendar_id':'owner@example.com','zoom_user':'owner@example.com'},
            'start':'2030-12-03T14:00:00+00:00','end':'2030-12-03T14:30:00+00:00',
            'date':'2030-12-03','time':'09:00','zone':'Eastern','note':'','description':'Meeting'}
        with store.connect() as con:
            booking.schema(con)
            con.execute("INSERT INTO crm_booking_jobs(id,lead_id,payload,state,zoom_id,zoom_url,event_id,event_url,updated_at) VALUES(?,?,?,'complete',?,?,?,?,?)",('job1',self.n,json.dumps(self.details),'123456789',self.url,'event1','https://calendar.google.com/event1',store.now()))
            con.execute('UPDATE crm_leads SET confirmation_sent_at=?,confirmed_at=?,reminder_sent_at=? WHERE id=?',('2029-01-01T00:00:00+00:00',)*3+(self.n,))
        self.original=self.lead()
        self.fields=dict(company='Example Grading',contact='Fernando',phone='5550100',email='client@example.com',need='',status='Call booked',call_date='2030-12-05',call_time='11:00',call_zone='Eastern',zoom_url=self.url,author='Michael')

    def tearDown(self):
        if self.old is None:os.environ.pop('BMT_DATA_DIR',None)
        else:os.environ['BMT_DATA_DIR']=self.old
        self.tmp.cleanup()

    def lead(self):
        return next(row for row in store.list_leads() if row['id']==self.n)

    def pending(self, error='Provider rejected the meeting update. Check account permissions and connection settings.', **flags):
        with store.connect() as con:
            booking.reschedule_schema(con)
            con.execute("INSERT OR REPLACE INTO crm_booking_reschedules(lead_id,job_id,revision,target,state,busy,zoom_done,calendar_done,error,updated_at) VALUES(?,?,?,?,'pending',?,?,?,?,?)",
                (self.n,'job1',self.original['revision'],'{}',flags.get('busy',0),flags.get('zoom_done',0),flags.get('calendar_done',0),error,store.now()))

    def test_save_is_crm_only_preserves_ids_link_and_requires_explicit_email(self):
        with patch.object(booking.requests,'request') as network,patch('tools.email_sender.send_email') as sender:
            self.assertTrue(booking.reschedule_connected(self.n,self.original['revision'],self.fields))
            network.assert_not_called();sender.assert_not_called()
        row=self.lead()
        self.assertEqual(row['call_start_utc'],'2030-12-05T16:00:00+00:00')
        self.assertEqual(row['zoom_url'],self.url)
        self.assertEqual(row['booking_version'],self.original['booking_version']+1)
        self.assertEqual(row['revision'],self.original['revision']+1)
        for key in ('confirmation_sent_at','confirmed_at','reminder_sent_at'):
            self.assertIsNone(row[key])
        job=booking.get_job('job1')
        self.assertEqual((job['zoom_id'],job['event_id'],job['zoom_url']),('123456789','event1',self.url))
        self.assertEqual(json.loads(job['payload'])['start'],row['call_start_utc'])
        self.assertIn('Same Zoom link retained',store.notes_for(self.n)[0]['text'])
        sender=Mock(return_value={'ok':True})
        appointments.send(self.n,row['booking_version'],sender=sender)
        self.assertIn('December 5',sender.call_args.args[2])
        self.assertIn('11:00 AM',sender.call_args.args[2])
        self.assertIn(self.url,sender.call_args.args[2])

    def test_definitely_rejected_provider_attempt_can_be_retired_locally(self):
        self.pending()
        with self.assertRaisesRegex(ValueError,'pending meeting reschedule'):
            appointments.send(self.n,self.original['booking_version'],sender=Mock())
        with patch.object(booking.requests,'request') as network:
            self.assertTrue(booking.reschedule_connected(self.n,self.original['revision'],self.fields))
            network.assert_not_called()
        with store.connect() as con:
            pending=con.execute('SELECT state,busy FROM crm_booking_reschedules WHERE lead_id=?',(self.n,)).fetchone()
            self.assertEqual(tuple(pending),('complete',0))
            booking.ensure_schedule_ready(con,self.n)

    def test_actual_provider_progress_or_uncertain_attempt_is_not_discarded(self):
        for flags,error in [({'zoom_done':1},'Calendar interrupted'),({'calendar_done':1},'Interrupted'),({'busy':1},'Provider rejected the meeting update. Check account permissions and connection settings.'),({},'Provider connection interrupted. Save the same appointment again to finish the update.')]:
            self.pending(error,**flags)
            with patch.object(booking.requests,'request') as network:
                with self.assertRaisesRegex(ValueError,'unfinished or uncertain'):
                    booking.reschedule_connected(self.n,self.original['revision'],self.fields)
                network.assert_not_called()
            self.assertEqual(self.lead()['call_start_utc'],self.original['call_start_utc'])
            self.assertEqual(self.lead()['revision'],self.original['revision'])

    def test_stale_or_invalid_edits_do_not_persist_or_use_providers(self):
        with patch.object(booking.requests,'request') as network:
            with self.assertRaises(store.Conflict):
                booking.reschedule_connected(self.n,self.original['revision']-1,self.fields)
            for changed in ({'email':'other@example.com'},{'zoom_url':'https://zoom.us/j/different'}):
                with self.assertRaisesRegex(ValueError,'recipient'):
                    booking.reschedule_connected(self.n,self.original['revision'],{**self.fields,**changed})
            network.assert_not_called()
        self.assertEqual(self.lead()['revision'],self.original['revision'])
        self.assertEqual(booking.get_job('job1')['payload'],json.dumps(self.details))

    def test_conflicting_crm_slot_is_rejected_atomically(self):
        other=store.add_lead('Other contractor',phone='5550200')
        store.update_lead(other,0,company='Other contractor',contact='',phone='5550200',email='',need='',status='Call booked',call_date='2030-12-05',call_time='11:00',call_zone='Eastern')
        with self.assertRaisesRegex(ValueError,'occupies'):
            booking.reschedule_connected(self.n,self.original['revision'],self.fields)
        self.assertEqual(self.lead()['revision'],self.original['revision'])
        self.assertEqual(booking.get_job('job1')['payload'],json.dumps(self.details))

    def test_existing_save_route_exposes_new_confirmation_without_provider_calls(self):
        import crm_web
        client=crm_web.app.test_client()
        with client.session_transaction() as session:session['csrf']='unit-test-csrf'
        with patch.object(booking.requests,'request') as network,patch('tools.email_sender.send_email') as sender:
            response=client.patch('/api/leads/'+str(self.n),json={**self.fields,'revision':self.original['revision']},headers={'X-CSRF-Token':'unit-test-csrf'})
            self.assertEqual(response.status_code,200,response.get_json())
            self.assertTrue(response.get_json()['rescheduled'])
            network.assert_not_called();sender.assert_not_called()
        response=client.get('/api/leads/'+str(self.n)+'/appointment-email')
        self.assertEqual(response.status_code,200,response.get_json())
        self.assertIn('Dec 5 at 11:00 AM Eastern',response.get_json()['subject'])
        row=self.lead()
        self.assertFalse(booking.reschedule_connected(self.n,row['revision'],self.fields))
        self.assertEqual(self.lead()['booking_version'],self.original['booking_version']+1)


if __name__=='__main__':unittest.main()
