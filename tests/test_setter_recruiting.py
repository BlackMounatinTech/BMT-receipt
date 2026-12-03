"""Setter qualification, real-provider job recovery and hours-based paid trials."""
import concurrent.futures
import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import crm_booking as booking
import crm_employees as employees
import crm_setter_recruiting as recruiting
import crm_store as store

NOW=datetime(2030,1,1,tzinfo=timezone.utc)
START='2030-01-03T00:00:00+00:00'  # January 2, 17:00 Vancouver fixed UTC-7.


class Providers:
    def __init__(self):self.calls=[];self.busy_times=[];self.calendar_fail=False;self.zoom_uncertain=False
    def busy(self,start,end,host):self.calls.append(('busy',start,end));return self.busy_times
    def free(self,details):self.calls.append(('free',details))
    def zoom(self,details):
        self.calls.append(('zoom',details))
        if self.zoom_uncertain:raise booking.ProviderError('Response was lost.',uncertain=True)
        return '123456789','https://zoom.us/j/123456789'
    def calendar(self,details,job_id,zoom_url):
        self.calls.append(('calendar',details,job_id,zoom_url))
        if self.calendar_fail:
            self.calendar_fail=False
            raise booking.ProviderError('Calendar response lost.',uncertain=True)
        return 'bmt'+job_id,'https://calendar.google.com/event?eid=test'


class SetterRecruitingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name});self.env.start()
        self.candidate=employees.create(dict(name='Alex Setter',role='setter',stage='Sourced',channel='Skool',email='alex@example.test'))
    def tearDown(self):self.env.stop();self.tmp.cleanup()
    def workflow(self):return recruiting.candidate_workflow(self.candidate['id'])
    def qualify(self,**answers):
        values=dict(based_in_canada=True,location='Victoria, BC',setter_experience='Two years calling contractors',availability='Available for six-hour trial shifts',trial_terms_accepted=True)
        values.update(answers)
        return recruiting.save_screening(self.candidate['id'],dict(revision=self.workflow()['revision'],answers=values,source_evidence=dict(text='Candidate stated their Canadian location, experience, availability and accepted the CAD trial terms.',url='https://www.skool.com/@alex')))
    def book(self,provider=None,**changes):
        payload=dict(revision=self.workflow()['revision'],start=START,email='alex@example.test',time_agreed=True,idempotency_key='booking-1')
        payload.update(changes)
        return recruiting.book_discovery(self.candidate['id'],payload,provider=provider or Providers(),now=NOW)
    def invite(self):
        self.qualify()
        return recruiting.save_discovery(self.candidate['id'],dict(revision=self.workflow()['revision'],answers=dict(calling_results='Can explain their work',trial_confirmation='Accepted the terms'),decision='invite_trial'))

    def test_settings_and_blank_workflow_persist_without_sales_records_or_guessed_qualification(self):
        first=self.workflow();second=self.workflow();self.assertEqual(first,second)
        self.assertFalse(first['screening']['qualified']);self.assertIsNone(first['discovery']['scheduledAt'])
        settings=recruiting.snapshot()['settings']
        self.assertEqual((settings['hourly'],settings['trialDays'],settings['hoursPerDay'],settings['callsPerDay']),(30,3,6,250))
        self.assertEqual((settings['currency'],settings['trialBudget'],settings['timeZone']),('CAD',540,'Etc/GMT+7'))
        self.assertEqual(settings['channels'],['Instagram','Skool']);self.assertEqual(settings['initialDmTarget'],20)
        with store.connect() as con:
            con.execute("UPDATE crm_setter_recruiting_config SET process_state='paused' WHERE id=1")
        self.assertEqual(recruiting.snapshot()['settings']['processState'],'paused')
        self.assertFalse(store.list_leads())
        self.assertEqual(employees.get(self.candidate['id'])['stage'],'Sourced')

    def test_canada_residency_evidence_and_terms_are_required_without_citizenship_or_auto_rejection(self):
        denied=self.qualify(based_in_canada=False)
        self.assertFalse(denied['screening']['qualified'])
        provider=Providers()
        with self.assertRaisesRegex(ValueError,'Canada-based'):self.book(provider)
        self.assertFalse(provider.calls)
        self.assertEqual(employees.get(self.candidate['id'])['stage'],'Sourced')
        qualified=self.qualify()
        self.assertTrue(qualified['screening']['qualified']);self.assertNotIn('citizenship',json.dumps(qualified['screening']))
        updated=recruiting.save_screening(self.candidate['id'],dict(revision=qualified['revision'],answers=dict(trial_terms_accepted=False)))
        self.assertFalse(updated['screening']['qualified']);self.assertEqual(updated['screening']['answers']['location'],'Victoria, BC')
        with self.assertRaises(ValueError):recruiting.save_discovery(self.candidate['id'],dict(revision=updated['revision'],decision='invite_trial'))
        with self.assertRaises(store.Conflict):recruiting.save_screening(self.candidate['id'],dict(revision=0,answers={}))
        with self.assertRaises(ValueError):recruiting.save_screening(self.candidate['id'],dict(revision=updated['revision'],answers={},source_evidence=dict(text='Claim',url='javascript:bad')))
        closer=employees.create(dict(name='Closer',role='closer',stage='Sourced'))
        with self.assertRaises(ValueError):recruiting.candidate_workflow(closer['id'])

    def test_evening_slots_use_one_remote_range_and_exclude_local_sales_and_recruiting_conflicts(self):
        provider=Providers();provider.busy_times=[('2030-01-03T00:10:00Z','2030-01-03T00:20:00Z')]
        sales=store.add_lead('Booked sales call',phone='5550100')
        with store.connect() as con:con.execute("UPDATE crm_leads SET status='Call booked',call_start_utc='2030-01-03T00:30:00+00:00' WHERE id=?",(sales,))
        self.qualify();self.book(Providers())
        slots=recruiting.available_slots('2030-01-02',provider=provider,now=NOW)
        self.assertEqual(slots['timeZone'],'Etc/GMT+7');self.assertEqual(len(slots['slots']),13)
        times=[slot['localTime'] for slot in slots['slots']]
        for blocked in ('17:00','17:10','17:30','17:40','17:50'):self.assertNotIn(blocked,times)
        self.assertIn('17:20',times);self.assertEqual(times[-1],'19:50')
        self.assertEqual(len(provider.calls),1)
        self.assertEqual(provider.calls[0][1:3],('2030-01-03T00:00:00+00:00','2030-01-03T03:00:00+00:00'))

    def test_booking_requires_candidate_agreement_valid_evening_grid_and_connections(self):
        self.qualify()
        for changes in [dict(time_agreed=False),dict(email='bad'),dict(start='2030-01-02T23:50:00Z'),dict(start='2030-01-03T00:05:00Z'),dict(start='2030-01-03T03:00:00Z')]:
            provider=Providers()
            with self.subTest(changes=changes),self.assertRaises(ValueError):self.book(provider,**changes)
            self.assertFalse(provider.calls)
        with patch.dict(os.environ,{'GOOGLE_CALENDAR_CLIENT_ID':'','GOOGLE_CALENDAR_CLIENT_SECRET':'','GOOGLE_CALENDAR_REFRESH_TOKEN':'','ZOOM_ACCOUNT_ID':'','ZOOM_CLIENT_ID':'','ZOOM_CLIENT_SECRET':''}):
            with self.assertRaisesRegex(ValueError,'not connected'):recruiting.available_slots('2030-01-02',now=NOW)
            with self.assertRaisesRegex(ValueError,'Connect Google'):recruiting.book_discovery(self.candidate['id'],dict(revision=self.workflow()['revision'],start=START,time_agreed=True,idempotency_key='no-connection'),now=NOW)
        self.assertIsNone(self.workflow()['discovery']['scheduledAt'])

    def test_successful_booking_records_real_provider_results_and_retry_sends_nothing_again(self):
        before=self.qualify();provider=Providers();payload=dict(revision=before['revision'],start=START,email='alex@example.test',time_agreed=True,idempotency_key='booking-1')
        booked=recruiting.book_discovery(self.candidate['id'],payload,provider=provider,now=NOW)
        self.assertEqual(booked['discovery']['booking']['state'],'complete');self.assertEqual(booked['discovery']['scheduledAt'],START)
        self.assertEqual(booked['discovery']['zoomUrl'],'https://zoom.us/j/123456789')
        self.assertEqual(booked['candidate_stage'],'Interview booked');self.assertEqual(booked['candidate_revision'],1)
        self.assertIn('2030-01-02 17:00',employees.get(self.candidate['id'])['next_step'])
        self.assertIn('https://zoom.us/j/123456789',employees.get(self.candidate['id'])['next_step'])
        self.assertEqual([call[0] for call in provider.calls],['free','zoom','calendar'])
        self.assertEqual(provider.calls[1][1]['duration'],10)
        self.assertEqual(provider.calls[2][1]['email'],'alex@example.test')
        self.assertEqual(recruiting.book_discovery(self.candidate['id'],payload,provider=provider,now=NOW),booked)
        self.assertEqual(len(provider.calls),3)
        with self.assertRaises(store.Conflict):recruiting.book_discovery(self.candidate['id'],{**payload,'email':'other@example.test'},provider=provider,now=NOW)
        self.assertFalse(store.list_leads())
        with store.connect() as con:self.assertFalse(con.execute('SELECT * FROM crm_notes').fetchall())

    def test_local_reservation_blocks_concurrent_double_booking_before_provider_calls(self):
        self.qualify();entered=threading.Event();release=threading.Event()
        class Blocking(Providers):
            def free(self,details):
                super().free(details);entered.set()
                if not release.wait(5):raise RuntimeError('Test release timed out')
        first=Blocking()
        second_candidate=employees.create(dict(name='Other setter',role='setter',stage='Sourced',email='other@example.test'))
        recruiting.candidate_workflow(second_candidate['id'])
        recruiting.save_screening(second_candidate['id'],dict(revision=0,answers=self.workflow()['screening']['answers'],source_evidence=self.workflow()['screening']['source_evidence']))
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            pending=pool.submit(self.book,first)
            try:
                self.assertTrue(entered.wait(5));other=Providers()
                with self.assertRaisesRegex(ValueError,'reserved'):recruiting.book_discovery(second_candidate['id'],dict(revision=1,start=START,email='other@example.test',time_agreed=True,idempotency_key='other-booking'),provider=other,now=NOW)
                self.assertFalse(other.calls)
            finally:release.set()
            self.assertEqual(pending.result()['discovery']['booking']['state'],'complete')

    def test_uncertain_zoom_outcome_requires_review_and_never_repeats_creation(self):
        self.qualify();provider=Providers();provider.zoom_uncertain=True
        with self.assertRaises(booking.ProviderError):self.book(provider)
        failed=self.workflow();self.assertEqual(failed['discovery']['booking']['state'],'review');self.assertTrue(failed['discovery']['booking']['reviewRequired'])
        self.assertIsNone(failed['discovery']['scheduledAt']);self.assertFalse(failed['discovery']['zoomUrl'])
        with self.assertRaises(store.Conflict):self.book(provider)
        self.assertEqual([call[0] for call in provider.calls],['free','zoom'])
        self.assertNotEqual(employees.get(self.candidate['id'])['stage'],'Interview booked')

    def test_calendar_failure_reuses_zoom_and_deterministic_job_on_retry(self):
        self.qualify();provider=Providers();provider.calendar_fail=True
        with self.assertRaises(booking.ProviderError):self.book(provider)
        failed=self.workflow();self.assertEqual(failed['discovery']['booking']['state'],'failed');self.assertIsNone(failed['discovery']['scheduledAt'])
        completed=self.book(provider)
        self.assertEqual(completed['discovery']['booking']['state'],'complete')
        self.assertEqual([call[0] for call in provider.calls],['free','zoom','calendar','calendar'])
        self.assertEqual(provider.calls[2][2],provider.calls[3][2])

    def test_owner_decision_gates_trial_and_pay_is_worked_hours_not_call_target(self):
        with self.assertRaises(ValueError):recruiting.save_trial(self.candidate['id'],dict(revision=0,days=[]))
        invited=self.invite();self.assertEqual(invited['candidate_stage'],'Trial')
        self.assertIn('three paid trial dates',employees.get(self.candidate['id'])['next_step'])
        days=[dict(day=i,date=f'2030-01-0{i+2}',hours=6,dials=0,notes='Hours worked; dial target not met.') for i in (1,2,3)]
        saved=recruiting.save_trial(self.candidate['id'],dict(revision=invited['revision'],days=days))
        self.assertEqual(saved['trial']['totals']['hours'],18)
        self.assertEqual(saved['trial']['totals']['dials'],0)
        self.assertEqual(saved['trial']['totals']['earnedPay'],540)
        self.assertEqual(saved['trial']['totals']['dialTarget'],750)
        self.assertEqual(saved['candidate_stage'],'Trial')
        self.assertEqual(self.workflow(),saved)
        with self.assertRaises(store.Conflict):recruiting.save_trial(self.candidate['id'],dict(revision=invited['revision'],days=[]))

    def test_owner_decline_updates_stage_and_next_step_without_erasing_screening(self):
        qualified=self.qualify()
        declined=recruiting.save_discovery(self.candidate['id'],dict(revision=qualified['revision'],answers=dict(next_step='Not enough availability for the trial.'),decision='decline'))
        self.assertEqual(declined['candidate_stage'],'Not proceeding')
        self.assertIn('no further outreach',employees.get(self.candidate['id'])['next_step'])
        self.assertTrue(declined['screening']['qualified'])
        self.assertEqual(declined['discovery']['answers']['next_step'],'Not enough availability for the trial.')

    def test_trial_sources_are_separate_without_double_counting_and_invalid_records_roll_back(self):
        invited=self.invite()
        days=[dict(day=1,date='2030-01-03',hours=6,self_reported_dials=200,crm_logged_dials=180,provider_verified_dials=170,verification_evidence='Dialer export row reference',meetings_booked=2),
              dict(day=2,date='2030-01-04',hours=6,self_reported_dials=120,crm_logged_dials=100),dict(day=3,date='2030-01-05',hours=6,dials=50)]
        saved=recruiting.save_trial(self.candidate['id'],dict(revision=invited['revision'],days=days));totals=saved['trial']['totals']
        self.assertEqual((totals['dials'],totals['providerVerifiedDials'],totals['crmLoggedDials'],totals['selfReportedDials']),(320,170,280,370))
        self.assertEqual(totals['meetingsBooked'],2);self.assertEqual(totals['earnedPay'],540)
        self.assertEqual([day['dial_source'] for day in saved['trial']['days']],['provider_verified','crm_logged','self_reported'])
        for bad in [dict(day=1,date='2030-01-03',hours=6.1),dict(day=1,hours=1),dict(day=1,date='2030-01-03',hours=-1),dict(day=1,date='2030-01-03',hours=True),dict(day=1,date='2030-01-03',provider_verified_dials=10)]:
            with self.subTest(bad=bad),self.assertRaises(ValueError):recruiting.save_trial(self.candidate['id'],dict(revision=saved['revision'],days=[bad]))
            self.assertEqual(self.workflow(),saved)


if __name__=='__main__':unittest.main()
