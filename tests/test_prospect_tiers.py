"""Warm prospects retain their history through missed meetings and rebooking."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import crm_store as store
import crm_booking as booking
import crm_appointments as appointments
import crm_followups as followups
import crm_calling as calling
import crm_web


class ProspectTierTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name});self.env.start()
        self.client=crm_web.app.test_client();self.client.get('/')
        with self.client.session_transaction() as session:self.headers={'X-CSRF-Token':session['csrf']}
        self.n=store.add_lead('Drop Tyne Excavation','Caden','5550100','caden@example.test')
        self.url='https://us05web.zoom.us/j/123456789?pwd=same-link'
        lead=self.lead()
        store.update_lead(self.n,lead['revision'],company=lead['company'],contact=lead['contact'],
            phone=lead['phone'],email=lead['email'],need='',status='Call booked',
            call_date='2030-12-03',call_time='08:00',call_zone='Mountain',zoom_url=self.url)
        self.details={'company':'Drop Tyne Excavation','contact':'Caden','email':'caden@example.test',
            'host':{'id':'michael','name':'Michael','calendar_id':'owner@example.test','zoom_user':'owner@example.test'},
            'start':'2030-12-03T15:00:00+00:00','end':'2030-12-03T15:30:00+00:00',
            'date':'2030-12-03','time':'08:00','zone':'Mountain','description':'Meeting'}
        with store.connect() as con:
            booking.schema(con)
            con.execute("INSERT INTO crm_booking_jobs(id,lead_id,payload,state,zoom_id,zoom_url,event_id,event_url,updated_at) VALUES(?,?,?,'complete',?,?,?,?,?)",
                ('job1',self.n,json.dumps(self.details),'123456789',self.url,'event1','https://calendar.google.com/event1',store.now()))
            con.execute('UPDATE crm_leads SET confirmation_sent_at=?,confirmed_at=? WHERE id=?',
                ('2029-01-01T00:00:00+00:00','2029-01-01T00:00:00+00:00',self.n))
        self.before=self.lead()

    def tearDown(self):
        self.env.stop();self.tmp.cleanup()

    def lead(self):
        return next(lead for lead in store.list_leads() if lead['id']==self.n)

    def move(self, **changes):
        payload=dict(revision=self.lead()['revision'],reason='reschedule_pending',prospect_tier=1,follow_up='2030-12-03')
        payload.update(changes)
        return self.client.post(f'/api/leads/{self.n}/meeting-followup',json=payload,headers=self.headers)

    def callback(self, action, **changes):
        lead=self.lead()
        with store.connect() as con:
            calling.schema(con)
            notes=con.execute('SELECT text,version FROM crm_call_notes WHERE lead_id=?',(self.n,)).fetchone()
        payload=dict(action=action,revision=lead['revision'],note_version=notes['version'] if notes else 0,
            notes=notes['text'] if notes else '',follow_up=lead['follow_up'])
        payload.update(changes)
        return self.client.post(f'/api/followups/{self.n}',json=payload,headers=self.headers)

    def test_return_preserves_history_and_link_without_contacting_providers_or_sending(self):
        with patch.object(booking.requests,'request') as network,patch('tools.email_sender.send_email') as sender:
            result=self.move()
            self.assertEqual(result.status_code,200,result.get_json())
            network.assert_not_called();sender.assert_not_called()
        lead=self.lead()
        self.assertEqual((lead['stage'],lead['status'],lead['prospect_tier'],lead['meeting_followup_reason']),
                         ('Prospect','Follow-up',1,'reschedule_pending'))
        self.assertEqual(lead['follow_up'],'2030-12-03')
        self.assertFalse(any(row['id']==self.n for row in self.client.get('/api/followups').json['leads']))
        self.assertEqual(self.lead()['follow_up'],'2030-12-03')
        for key in ('call_date','call_time','call_zone','call_start_utc','zoom_url','booked_at','booking_version','confirmation_sent_at','confirmed_at'):
            self.assertEqual(lead[key],self.before[key],key)
        self.assertEqual(lead['revision'],self.before['revision']+1)
        self.assertIn('awaiting a new time',store.notes_for(self.n)[0]['text'])
        self.assertEqual(booking.get_job('job1')['payload'],json.dumps(self.details))
        sender=Mock()
        appointments.run_reminders(sender=sender,now=datetime(2030,12,2,16,tzinfo=timezone.utc))
        sender.assert_not_called()
        with self.assertRaises(ValueError):appointments.preview(lead)

    def test_tiers_validate_and_persist_when_omitted_from_later_edits(self):
        self.assertEqual(self.before['prospect_tier'],2)
        self.assertEqual(self.move().status_code,200)
        lead=self.lead()
        response=self.client.patch(f'/api/leads/{self.n}',json={**lead,'prospect_tier':'2'},headers=self.headers)
        self.assertEqual(response.status_code,200,response.get_json())
        lead=self.lead();self.assertEqual(lead['prospect_tier'],2)
        lead.pop('prospect_tier')
        self.assertEqual(self.client.patch(f'/api/leads/{self.n}',json=lead,headers=self.headers).status_code,200)
        self.assertEqual(self.lead()['prospect_tier'],2)
        for value in (0,3,True,None,'hot',1.0):
            lead=self.lead()
            result=self.client.patch(f'/api/leads/{self.n}',json={**lead,'prospect_tier':value},headers=self.headers)
            self.assertEqual(result.status_code,400,value)
            self.assertEqual(self.lead()['revision'],lead['revision'])
        created=self.client.post('/api/leads',json={'company':'Keen Builder','phone':'5550200','prospect_tier':'1'},headers=self.headers)
        self.assertEqual(created.status_code,201)
        self.assertEqual(next(row for row in store.list_leads() if row['id']==created.json['id'])['prospect_tier'],1)

    def test_rebook_returned_prospect_uses_same_link_and_new_delivery_version(self):
        self.assertEqual(self.move().status_code,200)
        lead=self.lead()
        with patch.object(booking.requests,'request') as network,patch('tools.email_sender.send_email') as sender:
            response=self.client.patch(f'/api/leads/{self.n}',json={**lead,'status':'Call booked','call_date':'2030-12-05','call_time':'10:00'},headers=self.headers)
            self.assertEqual(response.status_code,200,response.get_json())
            network.assert_not_called();sender.assert_not_called()
        lead=self.lead()
        self.assertEqual(lead['status'],'Call booked')
        self.assertEqual(lead['meeting_followup_reason'],'')
        self.assertEqual(lead['zoom_url'],self.url)
        self.assertEqual(lead['call_start_utc'],'2030-12-05T17:00:00+00:00')
        self.assertEqual(lead['booking_version'],self.before['booking_version']+1)
        self.assertEqual(lead['booked_at'],self.before['booked_at'])
        self.assertIsNone(lead['confirmation_sent_at'])
        self.assertIn('December 5',appointments.preview(lead)['body'])
        self.assertGreaterEqual(len(store.notes_for(self.n)),2)

    def test_followup_calls_and_tier_two_nurturing_work_after_return(self):
        self.assertEqual(self.move().status_code,200)
        self.assertFalse(any(row['id']==self.n for row in followups.rows()))
        result=self.callback('No answer',notes='Called to agree a new time.',follow_up='2030-12-04')
        self.assertEqual(result.status_code,200,result.get_json())
        self.assertEqual(calling.call_counts()['total'],1)
        self.assertEqual(self.lead()['follow_up'],'2030-12-04')
        self.assertFalse(any(row['id']==self.n for row in followups.rows()))
        result=self.callback('nurture');self.assertEqual(result.status_code,200,result.get_json())
        lead=self.lead()
        self.assertEqual((lead['stage'],lead['status'],lead['prospect_tier']),('Prospect','Contacted',2))
        self.assertIsNone(lead['follow_up'])
        self.assertFalse(any(row['id']==self.n for row in followups.rows()))
        self.assertEqual(lead['zoom_url'],self.url)
        self.assertEqual(lead['meeting_followup_reason'],'reschedule_pending')
        self.assertIn('nurturing',store.notes_for(self.n)[0]['text'])
        # A new callback date remains within Active prospects.
        response=self.client.patch(f'/api/leads/{self.n}',json={**lead,'follow_up':'2030-12-05'},headers=self.headers)
        self.assertEqual(response.status_code,200,response.get_json())
        self.assertEqual(self.lead()['status'],'Contacted')
        self.assertEqual(self.lead()['follow_up'],'2030-12-05')
        self.assertFalse(any(row['id']==self.n for row in followups.rows()))
        result=self.callback('save');self.assertEqual(result.status_code,200,result.get_json())
        self.assertEqual(calling.call_counts()['total'],1)
        self.assertEqual(self.lead()['stage'],'Prospect')
        self.assertFalse(any(row['id']==self.n for row in followups.rows()))
        result=self.callback('nurture');self.assertEqual(result.status_code,200,result.get_json())
        lead=self.lead()
        with patch.object(booking.requests,'request') as network:
            result=self.client.patch(f'/api/leads/{self.n}',json={**lead,'status':'Call booked','call_date':'2030-12-06','call_time':'10:00'},headers=self.headers)
            self.assertEqual(result.status_code,200,result.get_json())
            network.assert_not_called()

    def test_stale_invalid_and_inflight_returns_are_rejected_without_changes(self):
        for changed in ({'revision':0},{'reason':'lost'},{'prospect_tier':3},{'prospect_tier':True},{'follow_up':'not-a-date'}):
            result=self.move(**changed)
            self.assertIn(result.status_code,(400,409),result.get_json())
            self.assertEqual(self.lead()['revision'],self.before['revision'])
            self.assertEqual(store.notes_for(self.n),[])
        with store.connect() as con:
            appointments.messages_table(con)
            con.execute("INSERT INTO crm_appointment_messages VALUES(?,?,'confirmation','sending',NULL,?)",(self.n,self.before['booking_version'],store.now()))
        result=self.move()
        self.assertEqual(result.status_code,400)
        self.assertEqual(self.lead()['status'],'Call booked')

    def test_no_show_tier_is_recorded_and_other_bookings_stay_unchanged(self):
        other=store.add_lead('Fernando Grading',phone='5550300')
        before_other=next(row for row in store.list_leads() if row['id']==other)
        result=self.move(reason='no_show',prospect_tier=2)
        self.assertEqual(result.status_code,200,result.get_json())
        self.assertEqual(self.lead()['meeting_followup_reason'],'no_show')
        self.assertEqual(self.lead()['prospect_tier'],2)
        self.assertFalse(any(row['id']==self.n for row in followups.rows()))
        self.assertEqual(next(row for row in store.list_leads() if row['id']==other),before_other)


if __name__=='__main__':unittest.main()
