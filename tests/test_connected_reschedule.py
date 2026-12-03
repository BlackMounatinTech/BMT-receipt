"""Connected appointment saves update the existing providers before permitting email."""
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
        self.provider=Mock()

    def tearDown(self):
        if self.old is None:os.environ.pop('BMT_DATA_DIR',None)
        else:os.environ['BMT_DATA_DIR']=self.old
        self.tmp.cleanup()

    def lead(self):
        return next(row for row in store.list_leads() if row['id']==self.n)

    def test_save_updates_same_provider_ids_then_resets_delivery_without_sending(self):
        with patch('tools.email_sender.send_email') as sender:
            self.assertTrue(booking.reschedule_connected(self.n,self.original['revision'],self.fields,self.provider))
            sender.assert_not_called()
        row=self.lead()
        self.assertEqual(row['call_start_utc'],'2030-12-05T16:00:00+00:00')
        self.assertEqual(row['zoom_url'],self.url)
        self.assertEqual(row['booking_version'],self.original['booking_version']+1)
        self.assertEqual(row['revision'],self.original['revision']+1)
        for key in ('confirmation_sent_at','confirmed_at','reminder_sent_at'):
            self.assertIsNone(row[key])
        self.provider.reschedule_zoom.assert_called_once()
        self.assertEqual(self.provider.reschedule_zoom.call_args.args[1],'123456789')
        self.assertEqual(self.provider.reschedule_calendar.call_args.args[1],'event1')
        job=booking.get_job('job1')
        self.assertEqual(job['state'],'complete')
        self.assertEqual(json.loads(job['payload'])['start'],row['call_start_utc'])
        self.assertFalse(booking.reschedule_connected(self.n,row['revision'],self.fields,self.provider))
        self.provider.reschedule_zoom.assert_called_once()
        message=appointments.preview(row)
        self.assertIn('December 5',message['body'])
        self.assertIn('11:00 AM',message['body'])

    def test_partial_update_keeps_old_crm_and_blocks_mail_then_same_target_finishes(self):
        self.provider.reschedule_calendar.side_effect=booking.ProviderError('Calendar interrupted',uncertain=True)
        with self.assertRaisesRegex(ValueError,'Calendar interrupted'):
            booking.reschedule_connected(self.n,self.original['revision'],self.fields,self.provider)
        self.assertEqual(self.lead()['call_start_utc'],self.original['call_start_utc'])
        self.assertEqual(self.lead()['revision'],self.original['revision'])
        with self.assertRaisesRegex(ValueError,'pending meeting reschedule'):
            appointments.send(self.n,self.original['booking_version'],sender=Mock())
        with self.assertRaisesRegex(ValueError,'pending meeting reschedule'):
            booking.correct_email(self.n,self.original['booking_version'],'other@example.com',providers=Mock(),sender=Mock())
        with self.assertRaisesRegex(ValueError,'unfinished'):
            booking.reschedule_connected(self.n,self.original['revision'],{**self.fields,'call_time':'12:00'},self.provider)
        self.provider.reschedule_calendar.side_effect=None
        self.assertTrue(booking.reschedule_connected(self.n,self.original['revision'],self.fields,self.provider))
        self.provider.reschedule_zoom.assert_called_once()
        self.assertEqual(self.provider.reschedule_calendar.call_count,2)
        self.assertEqual(self.lead()['booking_version'],self.original['booking_version']+1)

    def test_busy_preflight_allows_a_different_target_and_never_mutates(self):
        self.provider.check_reschedule.side_effect=ValueError('The closer is busy at that time.')
        with self.assertRaisesRegex(ValueError,'busy'):
            booking.reschedule_connected(self.n,self.original['revision'],self.fields,self.provider)
        self.provider.reschedule_zoom.assert_not_called()
        self.provider.reschedule_calendar.assert_not_called()
        self.provider.check_reschedule.side_effect=None
        self.assertTrue(booking.reschedule_connected(self.n,self.original['revision'],{**self.fields,'call_time':'12:00'},self.provider))

    def test_stale_or_invalid_edits_do_not_reach_provider(self):
        with self.assertRaises(store.Conflict):
            booking.reschedule_connected(self.n,self.original['revision']-1,self.fields,self.provider)
        with self.assertRaisesRegex(ValueError,'recipient'):
            booking.reschedule_connected(self.n,self.original['revision'],{**self.fields,'email':'other@example.com'},self.provider)
        self.provider.check_reschedule.assert_not_called()
        self.provider.reschedule_zoom.assert_not_called()
        self.assertEqual(self.lead()['revision'],self.original['revision'])

    def test_concurrent_save_and_email_are_blocked_during_provider_update(self):
        def during_zoom(*args):
            with self.assertRaisesRegex(ValueError,'pending meeting reschedule'):
                store.update_lead(self.n,self.original['revision'],**{**self.fields,'need':'Concurrent edit'})
            with self.assertRaisesRegex(ValueError,'pending meeting reschedule'):
                appointments.send(self.n,self.original['booking_version'],sender=Mock())
            with self.assertRaisesRegex(ValueError,'already processing'):
                booking.reschedule_connected(self.n,self.original['revision'],self.fields,self.provider)
        self.provider.reschedule_zoom.side_effect=during_zoom
        booking.reschedule_connected(self.n,self.original['revision'],self.fields,self.provider)
        self.assertEqual(self.lead()['need'],'')

    def test_provider_patch_payloads_preserve_link_attendees_and_security(self):
        provider=booking.Providers()
        provider.google_token='unit-test-token'
        target={**self.details,'start':'2030-12-05T16:00:00+00:00','end':'2030-12-05T16:30:00+00:00','duration':30}
        with patch.object(booking,'request_json',return_value={'access_token':'test'}) as json_request,patch.object(booking,'request_empty') as empty_request:
            provider.reschedule_zoom(target,'123456789')
            payload=empty_request.call_args.kwargs['json']
            self.assertEqual(payload,{'start_time':target['start'],'duration':30,'timezone':'UTC'})
            self.assertEqual(empty_request.call_args.args[1],'https://api.zoom.us/v2/meetings/123456789')
            provider.reschedule_calendar(target,'event1')
            self.assertEqual(json_request.call_args.kwargs['json'],{'start':{'dateTime':target['start']},'end':{'dateTime':target['end']}})
            self.assertEqual(json_request.call_args.kwargs['params'],{'sendUpdates':'all'})
        with patch.object(booking.requests,'request',return_value=Mock(status_code=204)) as request:
            booking.request_empty('PATCH','https://api.zoom.us/v2/meetings/123456789')
            request.return_value.json.assert_not_called()

    def test_existing_calendar_event_is_excluded_from_availability(self):
        provider=booking.Providers();provider.google_token='unit-test-token'
        with patch.object(booking,'request_json',side_effect=[{'id':'event1'},{'items':[{'id':'event1'},{'id':'free','transparency':'transparent'}]}]):
            provider.check_reschedule(self.details,'event1')
        with patch.object(booking,'request_json',side_effect=[{'id':'event1'},{'items':[{'id':'other'}]}]):
            with self.assertRaisesRegex(ValueError,'busy'):
                provider.check_reschedule(self.details,'event1')

    def test_lost_calendar_response_does_not_send_duplicate_invitation_update(self):
        provider=booking.Providers();provider.google_token='unit-test-token'
        target={**self.details,'start':'2030-12-05T16:00:00+00:00','end':'2030-12-05T16:30:00+00:00'}
        event={'start':{'dateTime':'2030-12-05T11:00:00-05:00'},'end':{'dateTime':'2030-12-05T11:30:00-05:00'}}
        with patch.object(booking,'request_json',return_value=event) as request:
            provider.reschedule_calendar(target,'event1')
            self.assertEqual(request.call_count,1)
            self.assertEqual(request.call_args.args[0],'GET')

    def test_existing_save_route_updates_providers_and_exposes_new_confirmation(self):
        import crm_web
        client=crm_web.app.test_client()
        with client.session_transaction() as session:session['csrf']='unit-test-csrf'
        with patch.object(booking,'Providers',return_value=self.provider),patch('tools.email_sender.send_email') as sender:
            response=client.patch('/api/leads/'+str(self.n),json={**self.fields,'revision':self.original['revision']},headers={'X-CSRF-Token':'unit-test-csrf'})
            self.assertEqual(response.status_code,200,response.get_json())
            self.assertTrue(response.get_json()['rescheduled'])
            sender.assert_not_called()
        response=client.get('/api/leads/'+str(self.n)+'/appointment-email')
        self.assertEqual(response.status_code,200,response.get_json())
        self.assertIn('Dec 5 at 11:00 AM Eastern',response.get_json()['subject'])


if __name__=='__main__':unittest.main()
