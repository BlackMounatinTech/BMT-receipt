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


class PhoneBookingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict(os.environ, {'BMT_DATA_DIR':directory.name})
        env.start()
        self.addCleanup(env.stop)
        self.host = dict(id='michael',name='Michael',email='m@example.com',calendar_id='m@example.com')
        self.lead_id = store.add_lead('Example Patios','John','8005550100','john@example.com',location='Plano, TX')
        self.request = dict(revision=0,contact='John',email='john@example.com',date='2030-12-05',
                            time='09:00',zone='Central',host_id='michael',phone='4695550100',
                            booking_project='Cedar patio covers',booking_area='Plano')
        self.provider = Mock()
        self.provider.calendar.return_value = ('event1','https://calendar.google.com/event1')
        self.sender = Mock(return_value={'ok':True})

    def book(self, *, zoom_ready=True):
        with patch.object(booking,'connection_status',return_value={'ready':True,'zoom_ready':zoom_ready}),patch.object(booking,'hosts',return_value=[self.host]),patch.object(booking,'Providers',return_value=self.provider),patch('tools.email_sender.send_email',self.sender):
            return booking.create(self.lead_id,self.request)

    def fields(self):
        lead = store.get_lead(self.lead_id)
        return {name:lead[name] for name in ('company','contact','phone','email','need','status','call_date','call_time','call_zone')}

    def test_phone_call_uses_direct_number_and_records_new_time_on_original_invite(self):
        job = self.book()
        self.assertEqual(job['state'],'complete')
        self.provider.zoom.assert_not_called()
        lead = store.get_lead(self.lead_id)
        self.assertEqual((lead['phone'],lead['booking_phone'],lead['booking_project'],lead['booking_area']),
                         ('8005550100','4695550100','Cedar patio covers','Plano'))
        self.assertEqual(job['start'],'2030-12-05T15:00:00+00:00')
        fields=dict(self.fields(),call_time='10:15',booking_phone='9725550199')
        with patch.object(booking,'Providers',return_value=self.provider):
            self.assertTrue(booking.reschedule_connected(self.lead_id,lead['revision'],fields))
        details,event_id,zoom_url=self.provider.move_calendar_event.call_args.args
        self.assertIsNone(zoom_url)
        self.assertEqual((details['start'],details['phone'],event_id),('2030-12-05T16:15:00+00:00','9725550199','event1'))
        new=store.get_lead(self.lead_id)
        self.assertEqual((new['booking_mode'],new['booking_phone'],new['booking_version']),('phone','9725550199',2))
        self.assertIsNone(new['confirmation_sent_at'])
        self.assertIsNone(new['reminder_sent_at'])
        self.sender.assert_called_once()

    def test_stale_booking_photo_is_rejected_before_external_calls(self):
        self.request['booking_photo_id'] = 'a'*32
        with self.assertRaisesRegex(store.Conflict, 'photo changed'):
            self.book()
        self.provider.calendar.assert_not_called()
        self.sender.assert_not_called()
        self.assertEqual(store.get_lead(self.lead_id)['status'], 'New')

    def test_company_location_controls_the_invitation_time(self):
        self.request['zone'] = 'Eastern'
        with self.assertRaisesRegex(store.Conflict, 'time zone'):
            self.book()
        self.provider.calendar.assert_not_called()
        self.sender.assert_not_called()
        del self.request['zone']
        self.assertEqual(self.book()['start'], '2030-12-05T15:00:00+00:00')
        self.assertEqual(store.get_lead(self.lead_id)['call_zone'], 'Central')

    def test_unknown_company_zone_prevents_an_invitation_even_with_a_submitted_zone(self):
        with store.connect() as con:
            con.execute("UPDATE crm_leads SET location='' WHERE id=?", (self.lead_id,))
        with self.assertRaisesRegex(ValueError, 'Gather Information'):
            self.book()
        self.provider.calendar.assert_not_called()
        self.sender.assert_not_called()

    def test_booking_keeps_meeting_and_team_notes_internal(self):
        self.request.update(booking_photo_id='', note='Internal team detail',
                            meeting_notes='Private discovery detail')
        self.assertEqual(self.book()['state'], 'complete')
        with store.connect() as con:
            notes = [row[0] for row in con.execute('SELECT text FROM crm_notes WHERE lead_id=?',(self.lead_id,))]
        details = self.provider.calendar.call_args.args[0]
        calendar = booking.Providers.event_contact(details, '')
        for phrase in ('Internal team detail','Private discovery detail'):
            self.assertTrue(any(phrase in note for note in notes))
            self.assertNotIn(phrase, calendar['description'])
            self.assertNotIn(phrase, self.sender.call_args.args[2] + self.sender.call_args.kwargs['body_html'])

    def test_interrupted_calendar_patch_blocks_stale_delivery_and_recovers_same_invitation(self):
        self.book()
        lead = store.get_lead(self.lead_id)
        fields = dict(self.fields(),booking_phone='9725550199')
        self.provider.move_calendar_event.side_effect=[booking.ProviderError('Connection interrupted',uncertain=True),None]
        with patch.object(booking,'Providers',return_value=self.provider):
            with self.assertRaisesRegex(ValueError,'interrupted'):
                booking.reschedule_connected(self.lead_id,lead['revision'],fields)
            with self.assertRaisesRegex(ValueError,'pending'):
                appointments.send(self.lead_id,lead['booking_version'],'reminder',self.sender)
            with self.assertRaisesRegex(ValueError,'pending'):
                booking.reschedule_connected(self.lead_id,lead['revision'],dict(fields,call_time='11:00'))
            self.assertTrue(booking.reschedule_connected(self.lead_id,lead['revision'],fields))
        self.assertEqual(store.get_lead(self.lead_id)['booking_phone'],'9725550199')
        self.assertEqual(self.provider.calendar.call_count,1)
        self.sender.assert_called_once()

    def test_calendar_creation_contains_phone_details_and_no_video(self):
        job=self.book()
        details=json.loads(booking.get_job(job['id'])['payload'])
        provider=booking.Providers()
        provider.google_token='test'
        with patch.object(booking.requests,'get',return_value=Mock(status_code=404)),patch.object(provider,'free'),patch.object(booking,'request_json',return_value={'htmlLink':'url'}) as request:
            provider.calendar(details,job['id'],None)
        body=request.call_args.kwargs['json']
        self.assertIn('4695550100',body['location'])
        self.assertIn('Michael will call John',body['description'])
        self.assertNotIn('Zoom',str(body))
        self.assertIsNone(body['conferenceData'])

    def test_reschedule_checks_remote_calendar_and_is_idempotent_after_lost_response(self):
        job=self.book()
        details=json.loads(booking.get_job(job['id'])['payload'])
        provider=booking.Providers()
        provider.google_token='test'
        wanted=dict(details,start='2030-12-05T16:00:00+00:00',end='2030-12-05T16:30:00+00:00')
        original={key:{'dateTime':details[key]} for key in ('start','end')}
        with patch.object(booking,'request_json',side_effect=[original,{'items':[{'id':'different'}]}]) as request:
            with self.assertRaisesRegex(ValueError,'busy'):
                provider.move_calendar_event(wanted,'event1',None)
            self.assertEqual([c.args[0] for c in request.call_args_list],['GET','GET'])
        with patch.object(booking,'request_json',side_effect=[original,{'items':[{'id':'event1'}]},{}]) as request:
            provider.move_calendar_event(wanted,'event1',None)
            self.assertEqual(request.call_args.args[0],'PATCH')
            self.assertEqual(request.call_args.kwargs['params'],{'sendUpdates':'all'})
            updated=request.call_args.kwargs['json']
        with patch.object(booking,'request_json',return_value=updated) as request:
            provider.move_calendar_event(wanted,'event1',None)
            request.assert_called_once()

    def test_phone_requires_valid_callback_and_works_without_zoom_credentials(self):
        self.request['phone']='please call'
        with self.assertRaisesRegex(ValueError,'callback'):
            self.book()
        self.provider.calendar.assert_not_called()
        with patch.dict(os.environ,{'BMT_BOOKING_HOSTS':json.dumps([self.host]),'GOOGLE_CALENDAR_CLIENT_ID':'test',
            'GOOGLE_CALENDAR_CLIENT_SECRET':'test','GOOGLE_CALENDAR_REFRESH_TOKEN':'test'},clear=True),patch('tools.email_sender.is_configured',return_value=True):
            status=booking.connection_status()
            self.assertTrue(status['ready'])
            self.assertFalse(status['zoom_ready'])

    def test_selected_zoom_saves_original_link_without_requiring_a_number(self):
        self.request.update(booking_mode='zoom',phone='')
        self.provider.zoom.return_value = ('z123','https://example.zoom.us/j/123')
        job = self.book()
        self.assertEqual(job['state'], 'complete')
        self.assertEqual(job['booking_mode'], 'zoom')
        self.provider.zoom.assert_called_once()
        details, job_id, link = self.provider.calendar.call_args.args
        self.assertEqual((job_id, link), (job['id'], 'https://example.zoom.us/j/123'))
        self.assertEqual(details['start'], '2030-12-05T15:00:00+00:00')
        lead = store.get_lead(self.lead_id)
        self.assertEqual((lead['booking_mode'],lead['booking_phone'],lead['booking_ad_preview']), ('zoom','',1))
        self.assertEqual((lead['zoom_url'],lead['booking_area'],lead['booking_project']), (link,'Plano','Cedar patio covers'))
        updated = dict(self.fields(),call_time='10:15')
        with patch.object(booking,'Providers',return_value=self.provider):
            self.assertTrue(booking.reschedule_connected(self.lead_id,lead['revision'],updated))
        details, event_id, saved_link = self.provider.move_calendar_event.call_args.args
        self.assertEqual((details['start'],event_id,saved_link), ('2030-12-05T16:15:00+00:00','event1',link))
        self.assertEqual(store.get_lead(self.lead_id)['booking_ad_preview'], 1)
        self.assertEqual(self.sender.call_count, 1)

    def test_selected_zoom_calendar_has_only_the_join_link_and_retries_reuse_it(self):
        self.request['booking_mode'] = 'zoom'
        url = 'https://example.zoom.us/j/123'
        self.provider.zoom.return_value = ('z123', url)
        self.provider.calendar.side_effect = [booking.ProviderError('Calendar unavailable'), ('event1','calendar-url')]
        first = self.book()
        self.assertEqual((first['state'],first['zoom_url']), ('failed',url))
        self.sender.assert_not_called()
        final = booking.resume(first['id'],self.provider,self.sender)
        self.assertEqual(final['state'], 'complete')
        self.provider.zoom.assert_called_once()
        self.sender.assert_called_once()
        details = json.loads(booking.get_job(first['id'])['payload'])
        provider = booking.Providers()
        provider.google_token='test'
        with patch.object(booking.requests,'get',return_value=Mock(status_code=404)),patch.object(provider,'free'),patch.object(booking,'request_json',return_value={}) as request:
            provider.calendar(details,first['id'],url)
        invitation=request.call_args.kwargs['json']
        self.assertIn('Zoom',invitation['summary'])
        self.assertEqual(invitation['location'],url)
        self.assertIn(url,invitation['description'])
        self.assertIsNone(invitation['conferenceData'])
        self.assertNotIn('4695550100',str(invitation))

    def test_format_and_mode_specific_requirements_are_checked_before_booking(self):
        for invalid in ('','video',None):
            self.request['booking_mode']=invalid
            with self.assertRaisesRegex(ValueError,'Phone or Zoom'):
                self.book()
        self.request['booking_mode']='zoom'
        with self.assertRaisesRegex(ValueError,'Connect Zoom'):
            self.book(zoom_ready=False)
        self.provider.zoom.assert_not_called()
        self.provider.calendar.assert_not_called()
        self.request['booking_mode']='phone'
        self.assertEqual(self.book(zoom_ready=False)['state'],'complete')


if __name__=='__main__':unittest.main()
