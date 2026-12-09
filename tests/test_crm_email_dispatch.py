"""Dispatch an isolated CRM queue against an in-memory Instantly provider."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import crm_email_dispatch as dispatch
import crm_email_intake as intake
import crm_email_outreach as outreach
import crm_instantly as instantly
import crm_store as store


def campaign():
    steps = []
    for index, delay in enumerate([3, 4, 5, 0]):
        body = ('{{bmt_followup_%d}}' % index) if index else '{{bmt_intro}}'
        steps.append(dict(type='email', delay=delay, variants=[
            dict(subject='' if index else '{{bmt_subject}}', body='<p>' + body + '</p>')]))
    schedule = dict(timezone='America/Creston', timing={'from':'05:00','to':'07:00'},
                    days={str(i):True for i in range(7)})
    return dict(id='campaign', status=1, sequences=[dict(steps=steps)], daily_limit=225,
                stop_on_reply=True, stop_on_auto_reply=True, campaign_schedule=dict(schedules=[schedule]))


class DispatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enter(patch.dict(os.environ, BMT_DATA_DIR=temp.name, INSTANTLY_API_KEY='fixture',
                              INSTANTLY_CAMPAIGN_ID='campaign', INSTANTLY_STAGING_LIST_ID='list',
                              BMT_OUTREACH_POSTAL_ADDRESS='Sample Office, Canada', INSTANTLY_PAID_VERIFICATION='true',
                              INSTANTLY_AUTO_ENROLL='true'))
        self.now = datetime(2026, 12, 9, 5, 10, tzinfo=outreach.LOCAL)
        self.settings = campaign()
        self.remote, self.destination = {}, {}
        self.jobs, self.posts = {}, []
        self.plan = dict(remaining_sends=5000, contact_slots=1000)
        self.enter(patch.object(instantly, '_read', side_effect=self.read))
        self.enter(patch.object(instantly, 'workspace_allowance', side_effect=lambda now: self.plan))
        self.enter(patch('requests.post', side_effect=self.post))
        self.observe()

    def enter(self, context):
        context.start()
        self.addCleanup(context.stop)

    def observe(self, moment=None, **inventory):
        defaults = dict(status=1, daily_limit=225, stop_on_reply=True, complete=True,
                        mailboxes=[dict(status=1, daily_limit=9) for _ in range(25)])
        with store.connect() as con:
            outreach.schema(con)
            dispatch.schema(con)
            con.execute('INSERT OR REPLACE INTO crm_email_sync VALUES(?,?,NULL,NULL,?)',
                        ('campaign', outreach.iso(moment or self.now), json.dumps(dict(defaults, **inventory))))

    def sample(self, i, planned='2026-12-09'):
        host = f'patio{i}.example.com'
        record = dict(company_name=f'Patio {i}', city='Plano', state='TX', service='Stamped patios',
                      website=f'https://{host}', email=f'crew@{host}', evidence_url=f'https://{host}/work',
                      email_source_url=f'https://{host}/contact',
                      outreach_angle='I’d show your stamped patio finish and name the towns you serve.')
        self.assertEqual(intake.import_batch(dict(planned_date=planned, rows=[record]))['imported'], 1)
        return record['email']

    def read(self, path, params, key, **kwargs):
        self.assertEqual(key, 'fixture')
        if path == '/campaigns/campaign':
            return self.settings
        if path == '/leads/list':
            data = self.remote if params.get('list_id') == 'list' else self.destination
            return dict(items=[data[e] for e in params['contacts'] if e in data])
        if path.startswith('/background-jobs/'):
            return self.jobs[path.rsplit('/', 1)[-1]]
        self.fail(path)

    def post(self, url, **kwargs):
        payload = kwargs['json']
        self.posts.append((url, payload))
        if url.endswith('/leads/add'):
            self.assertEqual(payload['list_id'], 'list')
            self.assertNotIn('campaign_id', payload)
            lead = payload['leads'][0]
            email = lead['email']
            self.remote[email] = dict(email=email, id='id-'+email, list_id='list', status=1,
                                      verification_status=1, payload=lead['custom_variables'])
            return Mock(status_code=200, json=lambda: dict(status='success', total_sent=1, leads_uploaded=1,
                        created_leads=[dict(email=email, id='id-'+email, index=0)]))
        if url.endswith('/leads/move'):
            outbound = 'to_campaign_id' in payload
            self.assertTrue(payload['check_duplicates'])
            if outbound:
                self.assertTrue(payload['check_duplicates_in_campaigns'])
            else:
                self.assertEqual((payload['campaign'],payload['to_list_id']),('campaign','list'))
            self.assertFalse(payload['copy_leads'] or payload['reset_interest_status'])
            job_id = str(len(self.jobs)+1)
            emails = []
            source, target = (self.remote,self.destination) if outbound else (self.destination,self.remote)
            for email, row in source.copy().items():
                if row['id'] in payload['ids']:
                    target[email] = dict(row,campaign='campaign' if outbound else None,list_id=None if outbound else 'list')
                    del source[email]
                    emails.append(email)
            job = dict(id=job_id,type='move-leads',status='success',data=dict(moved_lead_emails=emails))
            self.jobs[job_id] = job
            return Mock(status_code=200,json=lambda:job)
        self.fail(url)

    def stage(self):
        outreach.prepare_drafts()
        outreach.stage_drafts()
        while outreach.process_staged(self.now):
            pass

    def test_simultaneous_prepare_reports_only_newly_persisted_records(self):
        from concurrent.futures import ThreadPoolExecutor
        for index in range(8):
            self.sample(index)
        with ThreadPoolExecutor(max_workers=4) as workers:
            counts = list(workers.map(lambda _: outreach.prepare_drafts(2), range(6)))
        with store.connect() as con:
            actual = con.execute('SELECT count(*) FROM crm_email_drafts').fetchone()[0]
        self.assertEqual((sum(counts),actual),(8,8))

    def test_independent_credit_and_delivery_gates(self):
        email = self.sample(0)
        with patch.dict(os.environ, INSTANTLY_PAID_VERIFICATION='', INSTANTLY_AUTO_ENROLL=''):
            self.assertFalse(outreach.staging_available())
            self.assertEqual(dispatch.run_once(self.now)['status'], 'disabled')
            self.assertFalse(outreach.process_staged())
            with self.assertRaisesRegex(ValueError, 'credit-based'):
                outreach.stage_drafts()
        self.assertEqual(self.posts, [])
        self.stage()
        self.posts.clear()
        with patch.dict(os.environ, INSTANTLY_PAID_VERIFICATION=''):
            self.assertEqual(dispatch.run_once(self.now)['submitted'], 1)
        self.assertEqual(set(self.destination), {email})
        self.assertEqual(len(self.posts), 1)
        self.assertTrue(self.posts[0][0].endswith('/leads/move'))

    def test_batch_dates_early_window_and_idempotent_job_replay(self):
        due, future = self.sample(1), self.sample(2,'2026-12-10')
        self.stage()
        early = self.now.replace(hour=4)
        self.observe(early)
        self.assertEqual(dispatch.run_once(early)['submitted'], 0)
        self.assertFalse(self.destination)
        self.observe()
        self.assertEqual(dispatch.run_once(self.now)['submitted'], 1)
        self.assertEqual(dispatch.run_once(self.now)['status'], 'waiting')
        self.assertEqual(set(self.destination), {due})
        self.assertIn(future, self.remote)
        self.assertEqual(dispatch.run_once(self.now+timedelta(minutes=6))['submitted'], 0)
        with store.connect() as con:
            self.assertEqual(dispatch.overview(con)['counts'], {'enrolled':1})
        next_day = self.now+timedelta(days=1)
        self.observe(next_day)
        self.assertEqual(dispatch.run_once(next_day)['submitted'], 1)
        self.assertEqual(set(self.destination), {due, future})
        self.assertEqual(len([p for u,p in self.posts if u.endswith('/leads/move')]), 2)

    def test_current_suppression_verification_and_changed_copy(self):
        good, opted_out, invalid, changed = [self.sample(i) for i in range(4)]
        self.stage()
        with store.connect() as con:
            con.execute('INSERT INTO crm_email_stops VALUES(?,?)',(opted_out,'unsubscribe'))
        self.remote[invalid]['verification_status'] = -3
        self.remote[changed]['payload']['bmt_intro'] = 'A different draft'
        self.assertEqual(dispatch.run_once(self.now)['submitted'], 1)
        self.assertEqual(set(self.destination), {good})
        with store.connect() as con:
            states = dict(con.execute('SELECT email,state FROM crm_email_moves'))
            self.assertEqual([states[e] for e in (opted_out,invalid,changed)], ['suppressed','skipped','copy_changed'])

    def test_phone_booking_after_the_intro_withdraws_only_that_campaign_lead(self):
        address, other = self.sample(1), self.sample(2)
        self.stage()
        self.assertEqual(dispatch.run_once(self.now)['submitted'],2)
        with store.connect() as con:
            con.execute("UPDATE crm_leads SET status='Call booked' WHERE email=?",(address,))
            outreach.ingest(con,'campaign',[dict(id='sent',kind='initial',step=0,email=address,
                            occurred_at=outreach.iso(self.now),campaign_id='campaign')])
        second = self.now + timedelta(minutes=6)
        self.assertEqual(dispatch.run_once(second)['status'],'waiting')
        self.assertNotIn(address,self.destination)
        self.assertIn(address,self.remote)
        self.assertIn(other,self.destination)
        self.assertEqual(dispatch.run_once(second+timedelta(minutes=6))['status'],'ready')
        with store.connect() as con:
            self.assertEqual(dispatch.overview(con)['counts'],{'withdrawn':1,'enrolled':1})
        self.assertEqual(outreach.snapshot(now=second)['reserved_followups'],0)

    def test_lost_staging_acknowledgement_uses_readback_and_never_verifies_twice(self):
        address=self.sample(1)
        outreach.prepare_drafts()
        outreach.stage_drafts()
        import crm_instantly_enrollment as staging
        stage=staging.stage_draft
        def accepted_then_lost(draft):
            stage(draft)
            return {'status':'uncertain','detail':'Connection dropped.'}
        with patch.object(staging,'stage_draft',side_effect=accepted_then_lost):
            self.assertTrue(outreach.process_staged(self.now))
        with store.connect() as con:
            self.assertEqual(con.execute('SELECT state FROM crm_email_staging').fetchone()[0],'pending')
        self.assertTrue(outreach.process_staged(self.now+timedelta(minutes=31)))
        with store.connect() as con:
            self.assertEqual(con.execute('SELECT state FROM crm_email_staging WHERE email=?',(address,)).fetchone()[0],'accepted')
        self.assertEqual(len([p for u,p in self.posts if u.endswith('/leads/add')]),1)

    def test_opaque_steps_resolve_against_the_exact_approved_copy(self):
        address=self.sample(1)
        self.stage()
        self.assertEqual(dispatch.run_once(self.now)['submitted'],1)
        draft=self.destination[address]['payload']
        with store.connect() as con:
            values=dict(campaign_id='campaign',email=address,kind='sent_unknown',step=None,
                        occurred_at=outreach.iso(self.now),mailbox='sender@example.test')
            for uid,body in [('one',draft['bmt_intro']),('two',draft['bmt_followup_1']),('unknown','A different email')]:
                outreach.ingest(con,'campaign',[dict(values,id=uid,body=body)])
            self.assertEqual(dict(con.execute('SELECT id,kind FROM crm_email_events')),
                             {'one':'initial','two':'followup','unknown':'sent_unknown'})

    def test_provider_accepted_then_response_lost(self):
        address=self.sample(1)
        self.stage()
        move = dispatch._move
        def accepted_then_lost(*args):
            move(*args)
            raise instantly.InstantlyError('Indeterminate result.')
        with patch.object(dispatch,'_move',side_effect=accepted_then_lost):
            self.assertEqual(dispatch.run_once(self.now)['status'], 'waiting')
        self.assertIn(address,self.destination)
        self.assertEqual(dispatch.run_once(self.now+timedelta(minutes=6))['submitted'],0)
        with store.connect() as con:
            self.assertEqual(dispatch.overview(con)['counts'],{'enrolled':1})
        self.assertEqual(len([p for u,p in self.posts if u.endswith('/leads/move')]),1)

    def test_missing_limits_calendar_or_reply_stops_hold_enrollment(self):
        self.sample(1)
        setters = [lambda:self.settings.update(status=0), lambda:self.settings.update(stop_on_reply=False),
                   lambda:self.settings.update(stop_on_auto_reply=False),
                   lambda:self.settings['sequences'][0]['steps'][0]['variants'][0].update(body='Hi {{firstName}}'),
                   lambda:self.settings['campaign_schedule']['schedules'][0].update(timezone='America/Los_Angeles'),
                   lambda:self.observe(complete=False),lambda:self.plan.update(remaining_sends=0),
                   lambda:self.plan.update(contact_slots=0)]
        for index, setter in enumerate(setters):
            with self.subTest(index=index):
                self.settings = campaign()
                self.observe()
                self.plan.update(remaining_sends=5000,contact_slots=1000)
                setter()
                with store.connect() as con:
                    con.execute('DELETE FROM crm_email_dispatch_runs')
                self.assertEqual(dispatch.run_once(self.now)['submitted'],0)
                self.assertFalse(self.posts)

    def test_all_steps_reserved_against_monthly_and_contact_limits(self):
        with store.connect() as con:
            snapshot=dict(available_new=9,followup_count=3,reserved_followups=20)
            budget=dict(remaining_sends=32,contact_slots=8)
            self.assertEqual(dispatch._capacity(con,'campaign',snapshot,budget),3)
            con.execute("INSERT INTO crm_email_moves VALUES('list','one@example.test','campaign','1','submitted','job',?)",
                        (outreach.iso(self.now),))
            self.assertEqual(dispatch._capacity(con,'campaign',snapshot,budget),2)
            budget.update(contact_slots=1)
            self.assertEqual(dispatch._capacity(con,'campaign',snapshot,budget),0)
