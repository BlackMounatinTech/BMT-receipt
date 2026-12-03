"""Durable campaign limits and observed-message logs without browser sends."""
import os
import tempfile
import unittest
from unittest.mock import patch

import crm_employees as employees
import crm_setter_automation as auto
import crm_store as store


class SetterAutomationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name});self.env.start()
        self.n=0
    def tearDown(self):self.env.stop();self.tmp.cleanup()
    def call(self,op,**payload):return auto.act(dict(op=op,**payload))
    def enroll(self,channel='Skool',**changes):
        self.n+=1;domain='skool.com' if channel=='Skool' else 'instagram.com'
        c=employees.create(dict(name='Setter '+str(self.n),role='setter',stage='Sourced',channel=channel,profile_url=f'https://www.{domain}/setter{self.n}',next_step='Check message history, then introduce when Chrome free.'))
        p=dict(candidate_id=c['id'],based_in_canada=True,setter_experience_confirmed=True,canada_evidence='Public profile lists Toronto, Canada.',experience_evidence='Profile explicitly says appointment setter and cold calling.',source_url=c['profile_url']);p.update(changes)
        self.call('enroll',**p);return c
    def start_run(self,channel='Skool'):
        auto.act(dict(op='toggle',enabled=True),owner=True)
        r=self.call('claim')
        if not r['run_id']:
            with store.connect() as con:con.execute("UPDATE crm_setter_auto_runs SET started_at='2000-01-01T00:00:00+00:00' WHERE state!='running'")
            r=self.call('claim')
        self.call('channel-ready',run_id=r['run_id'],channel=channel,proof='Observed the signed-in platform and read real threads.')
        return r
    def intent(self,c,r,**changes):
        p=dict(run_id=r['run_id'],candidate_id=c['id'],kind='intro',text='Hi, interested in a paid Canada-based setter trial?',source_url=c['profile_url'],history_checked=True,history_evidence='Read complete recipient history: no previous message.',idempotency_key='intro-'+str(c['id']));p.update(changes)
        return self.call('begin-send',**p)
    def sent(self,a,r):return self.call('send-result',run_id=r['run_id'],attempt_id=a['attempt_id'],state='sent',proof='Verified this exact outgoing message persisted in the correct thread.')

    def test_starts_paused_and_worker_cannot_enable_or_import(self):
        s=auto.snapshot();self.assertFalse(s['enabled']);self.assertFalse(s['worker_connected']);self.assertEqual(s['worker_state'],'paused')
        self.call('heartbeat');self.assertTrue(auto.snapshot()['worker_connected']);self.assertFalse(auto.snapshot()['enabled'])
        with self.assertRaises(ValueError):self.call('claim')
        with self.assertRaises(ValueError):self.call('toggle',enabled=True)
        with self.assertRaises(ValueError):self.call('import-confirmed')
        self.assertNotIn('candidates',s);self.assertNotIn('active_run',s)

    def test_enrollment_requires_canada_based_setter_public_evidence_and_allowed_channel(self):
        for changes in [dict(based_in_canada=False),dict(setter_experience_confirmed=False),dict(canada_evidence=''),dict(source_url='https://example.com/profile')]:
            with self.subTest(changes=changes),self.assertRaises(ValueError):self.enroll(**changes)
        c=employees.create(dict(name='Wrong role',role='closer',stage='Sourced',channel='Skool',profile_url='https://skool.com/closer'))
        with self.assertRaises(ValueError):self.call('enroll',candidate_id=c['id'],based_in_canada=True,setter_experience_confirmed=True,canada_evidence='Canada',experience_evidence='Setter',source_url=c['profile_url'])
        self.assertFalse(store.list_leads())

    def test_claim_has_bounded_lease_and_channel_must_be_verified_for_this_run(self):
        c=self.enroll();auto.act(dict(op='toggle',enabled=True),owner=True);r=self.call('claim')
        self.assertEqual((r['intro_limit'],r['work_minutes'],r['timeout_seconds']),(2,10,720))
        with self.assertRaises(store.Conflict):self.call('claim')
        with self.assertRaises(ValueError):self.intent(c,r)
        self.call('channel-ready',run_id=r['run_id'],channel='Skool',proof='Read the signed-in inbox.')
        a=self.intent(c,r);self.assertTrue(a['send_authorized'])
        duplicate=self.intent(c,r);self.assertTrue(duplicate['duplicate']);self.assertFalse(duplicate['send_authorized'])
        self.assertEqual(len([x for x in employees.get(c['id'])['activities'] if x['kind']=='outreach']),0)
        self.sent(a,r);self.sent(a,r)
        actual=employees.get(c['id']);self.assertEqual(actual['stage'],'Contacted');self.assertIn('Awaiting reply',actual['next_step'])
        self.assertEqual(len([x for x in actual['activities'] if x['kind']=='outreach']),1)
        self.assertEqual(auto.snapshot()['confirmed_outreach_count'],1)

    def test_two_per_run_and_twenty_total_cap_includes_unresolved_delivery(self):
        candidates=[self.enroll() for _ in range(21)]
        r=self.start_run()
        for c in candidates[:2]:self.sent(self.intent(c,r),r)
        with self.assertRaisesRegex(ValueError,'two-introduction'):self.intent(candidates[2],r)
        self.call('finish',run_id=r['run_id'],summary='Two verified introductions.')
        for c in candidates[2:19]:
            auto.act(dict(op='import-confirmed',candidate_id=c['id'],kind='intro',text='Actual manual DM '+str(c['id']),channel='Skool',source_url=c['profile_url'],sent_at='2030-01-01T00:00:00Z',proof='Verified the already-sent exact message in the thread.',idempotency_key='manual-'+str(c['id'])),owner=True)
        r=self.start_run();self.assertEqual(r['intro_limit'],1)
        a=self.intent(candidates[19],r);self.call('send-result',run_id=r['run_id'],attempt_id=a['attempt_id'],state='unconfirmed',proof='UI result unclear; no repeat send attempted.')
        s=auto.snapshot();self.assertEqual((s['confirmed_outreach_count'],s['reserved_count'],s['remaining']),(19,20,0))
        with self.assertRaises(ValueError):self.intent(candidates[20],r)
        self.call('finish',run_id=r['run_id'],summary='Held one uncertain thread for review.')
        auto.act(dict(op='review-delivery',attempt_id=a['attempt_id'],state='retired',proof='Owner retires uncertain thread without resend; reservation retained.',source_url=candidates[19]['profile_url']),owner=True)
        r=self.start_run();self.assertEqual(r['intro_limit'],0);self.assertEqual(r['mode'],'reply_only')

    def test_unconfirmed_or_unfinished_delivery_stays_blocked_without_outreach_claim(self):
        c=self.enroll();r=self.start_run();a=self.intent(c,r)
        self.call('finish',run_id=r['run_id'],summary='Stopped before delivery could be confirmed.')
        self.assertEqual(auto.snapshot()['uncertain_count'],1)
        with self.assertRaises(store.Conflict):auto.act(dict(op='toggle',enabled=True),owner=True)
        with self.assertRaises(ValueError):self.call('claim')
        with self.assertRaises(store.Conflict):self.intent(c,r,idempotency_key='different-intent')
        self.assertFalse([x for x in employees.get(c['id'])['activities'] if x['kind']=='outreach'])
        with self.assertRaises(store.Conflict):auto.act(dict(op='import-confirmed',candidate_id=c['id'],kind='intro',text='Manual copy',source_url=c['profile_url'],proof='A different message',idempotency_key='manual'),owner=True)

    def test_inbound_is_deduplicated_then_reply_marks_thread_and_preserves_later_employee_stages(self):
        c=self.enroll();r=self.start_run();self.sent(self.intent(c,r),r)
        p=dict(run_id=r['run_id'],candidate_id=c['id'],text='Yes, I am based in Canada. What are the hours?',source_url=c['profile_url'],external_key='platform-message-1',classification='Question',proof='Read candidate-authored inbound message.')
        inbound=self.call('inbound',**p);self.assertTrue(self.call('inbound',**p)['duplicate'])
        self.assertEqual(auto.snapshot()['reply_count'],1)
        candidate=employees.get(c['id']);self.assertIn('Respond to',candidate['next_step'])
        candidate=employees.update(c['id'],dict(revision=candidate['revision'],stage='Trial',next_step='Owner custom trial instructions.'))
        a=self.intent(c,r,kind='reply',text='The paid trial is three six-hour days at $30 CAD/hour.',reply_to=inbound['id'],idempotency_key='reply-1')
        self.sent(a,r)
        saved=employees.get(c['id']);self.assertEqual(saved['stage'],'Trial');self.assertEqual(saved['next_step'],'Owner custom trial instructions.')
        self.assertTrue(auto.snapshot(operator=True)['candidates'][0]['messages'][0]['replied_at'])
        with self.assertRaises(ValueError):self.intent(c,r,kind='reply',text='Another reply',idempotency_key='reply-2')

    def test_optout_stops_all_future_outreach_and_echoed_outbound_is_not_a_reply(self):
        c=self.enroll();r=self.start_run();a=self.intent(c,r);self.sent(a,r)
        with self.assertRaises(ValueError):self.call('inbound',run_id=r['run_id'],candidate_id=c['id'],text='Hi, interested in a paid Canada-based setter trial?',source_url=c['profile_url'],external_key='echo',classification='Interested',proof='Must verify speaker.')
        result=self.call('inbound',run_id=r['run_id'],candidate_id=c['id'],text='Please stop contacting me.',source_url=c['profile_url'],external_key='stop',classification='not_interested',proof='Read candidate opt-out.')
        self.assertTrue(result['stopped'])
        with self.assertRaises(ValueError):self.intent(c,r,kind='reply',text='Understood',idempotency_key='after-optout')
        self.assertIn('Do not contact',employees.get(c['id'])['next_step'])

    def test_pause_midlease_blocks_new_sends_but_allows_already_attempted_confirmation(self):
        a=self.enroll();b=self.enroll();r=self.start_run();attempt=self.intent(a,r)
        with self.assertRaises(store.Conflict):self.intent(b,r)
        auto.act(dict(op='toggle',enabled=False),owner=True)
        with self.assertRaises(ValueError):self.intent(b,r)
        self.sent(attempt,r)
        self.call('finish',run_id=r['run_id'],summary='Paused after logging the actual result.')
        self.assertFalse(auto.snapshot()['enabled']);self.assertEqual(auto.snapshot()['confirmed_outreach_count'],1)

    def test_uncertain_delivery_pauses_globally_and_owner_review_does_not_authorize_resend(self):
        a=self.enroll();b=self.enroll();r=self.start_run();attempt=self.intent(a,r)
        self.call('send-result',run_id=r['run_id'],attempt_id=attempt['attempt_id'],state='unconfirmed',proof='No reliable delivery result; stopped.')
        self.assertFalse(auto.snapshot()['enabled'])
        with self.assertRaises(ValueError):self.intent(b,r)
        with self.assertRaises(store.Conflict):auto.act(dict(op='toggle',enabled=True),owner=True)
        self.call('finish',run_id=r['run_id'],summary='Held all outreach for delivery review.')
        with self.assertRaises(ValueError):self.call('review-delivery',attempt_id=attempt['attempt_id'],result='sent',proof='Not owner.')
        result=auto.act(dict(op='review-delivery',attempt_id=attempt['attempt_id'],result='retired',proof='Owner leaves uncertain delivery retired; never resend.'),owner=True)
        self.assertFalse(result['send_authorized']);self.assertEqual(auto.snapshot()['reserved_count'],1)
        self.assertEqual(auto.snapshot()['uncertain_count'],0);self.assertFalse(auto.snapshot()['enabled'])
        auto.act(dict(op='toggle',enabled=True),owner=True)
        self.assertTrue(auto.snapshot()['enabled'])

    def test_server_cadence_and_ten_minute_work_budget_are_enforced(self):
        c=self.enroll();r=self.start_run();self.call('finish',run_id=r['run_id'],summary='Finished a quick check.')
        not_due=self.call('claim');self.assertIsNone(not_due['run_id']);self.assertTrue(not_due['next_check_at'])
        with store.connect() as con:con.execute("UPDATE crm_setter_auto_runs SET started_at='2000-01-01T00:00:00+00:00' WHERE id=?",(r['run_id'],))
        r=self.call('claim');self.assertTrue(r['run_id'])
        self.call('channel-ready',run_id=r['run_id'],channel='Skool',proof='Current platform check.')
        with store.connect() as con:con.execute("UPDATE crm_setter_auto_runs SET started_at='2000-01-01T00:00:00+00:00' WHERE id=?",(r['run_id'],))
        with self.assertRaisesRegex(ValueError,'ten-minute'):self.intent(c,r)
        self.call('finish',run_id=r['run_id'],summary='No sends after work budget.')

    def test_canonical_profile_duplicates_and_unbound_reply_targets_are_rejected(self):
        c=self.enroll()
        duplicate=employees.create(dict(name='Same person duplicate',role='setter',stage='Sourced',channel='Skool',profile_url=c['profile_url'].replace('www.','').upper()+'/?ref=duplicate'))
        with self.assertRaisesRegex(ValueError,'already enrolled'):self.call('enroll',candidate_id=duplicate['id'],based_in_canada=True,setter_experience_confirmed=True,canada_evidence='Toronto',experience_evidence='Setter',source_url=c['profile_url'])
        for alias in ('chat.skool.com','www3.skool.com'):
            self.assertEqual(auto._identity('Skool',c['profile_url']),auto._identity('Skool',c['profile_url'].replace('www.skool.com',alias)))
        self.assertEqual(auto._identity('Instagram','https://instagram.com/a_setter/'),auto._identity('Instagram','https://m.instagram.com/A_SETTER/?ref=profile'))
        r=self.start_run();self.sent(self.intent(c,r),r)
        first=self.call('inbound',run_id=r['run_id'],candidate_id=c['id'],text='What are the hours?',source_url=c['profile_url'],external_key='m1',classification='question',proof='Actual candidate reply.')
        with self.assertRaises(ValueError):self.intent(c,r,kind='reply',text='Six hours a day.',idempotency_key='no-target')
        self.call('inbound',run_id=r['run_id'],candidate_id=c['id'],text='And the rate?',source_url=c['profile_url'],external_key='m2',classification='question',proof='Newer candidate reply.')
        with self.assertRaises(ValueError):self.intent(c,r,kind='reply',text='Six hours a day.',reply_to=first['id'],idempotency_key='old-target')

    def test_optout_during_delivery_remains_stopped_after_uncertainty_and_owner_not_sent_review(self):
        c=self.enroll();r=self.start_run();attempt=self.intent(c,r)
        self.call('inbound',run_id=r['run_id'],candidate_id=c['id'],text='Please stop contacting me.',source_url=c['profile_url'],external_key='stop-in-flight',classification='not_interested',proof='Read the candidate opt-out while checking delivery.')
        self.call('send-result',run_id=r['run_id'],attempt_id=attempt['attempt_id'],state='unconfirmed',proof='Delivery unclear; stopped without resending.')
        self.assertEqual(auto.snapshot(operator=True)['candidates'][0]['state'],'stopped')
        auto.act(dict(op='review-delivery',attempt_id=attempt['attempt_id'],result='not_sent',proof='Owner verified no outgoing message persisted.'),owner=True)
        self.assertEqual(auto.snapshot(operator=True)['candidates'][0]['state'],'stopped')
        result=self.call('enroll',candidate_id=c['id'],based_in_canada=True,setter_experience_confirmed=True,canada_evidence='Toronto, Canada',experience_evidence='Appointment setter',source_url=c['profile_url'])
        self.assertEqual(result['state'],'stopped')
        auto.act(dict(op='toggle',enabled=True),owner=True)
        for kind in ('intro','reply'):
            with self.subTest(kind=kind),self.assertRaises(ValueError):self.intent(c,r,kind=kind,text='Must never be sent.',idempotency_key='after-stop-'+kind)

    def test_attention_and_expired_leases_pause_globally_and_release_no_uncertain_reservation(self):
        c=self.enroll();r=self.start_run();self.intent(c,r)
        self.call('attention',run_id=r['run_id'],reason='Chrome was taken over; stopped all browser actions.')
        s=auto.snapshot();self.assertFalse(s['enabled']);self.assertFalse(s['running']);self.assertEqual(s['uncertain_count'],1)
        self.assertEqual(s['worker_state'],'needs_attention')
        attempt=auto.snapshot(operator=True)['candidates'][0]['attempts'][0]
        auto.act(dict(op='review-delivery',attempt_id=attempt['id'],state='retired',proof='Owner retires unresolved thread, no resend.',source_url=c['profile_url']),owner=True)
        r=self.start_run()
        with store.connect() as con:con.execute("UPDATE crm_setter_auto_runs SET expires_at='2000-01-01T00:00:00+00:00' WHERE id=?",(r['run_id'],))
        with self.assertRaises(ValueError):self.call('claim')
        self.assertFalse(auto.snapshot()['enabled']);self.assertFalse(auto.snapshot()['running'])
        self.assertIn('expired',auto.snapshot()['attention'])


if __name__=='__main__':unittest.main()
