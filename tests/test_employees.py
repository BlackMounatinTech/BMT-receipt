"""Recruiting persistence, conflict protection and independence from the sales CRM."""
import concurrent.futures
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

import crm_employees as employees
import crm_store as store


class EmployeeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'BMT_DATA_DIR': self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def candidate(self, **changes):
        payload = dict(name='Alex Example', role='setter', stage='Sourced', channel='Skool',
                       profile_url='https://www.skool.com/@alex', email='alex@example.test',
                       location='Vancouver, BC', experience='Two years of outbound calls',
                       availability='Weekdays', compensation='Discuss in screening',
                       next_step='Review experience', notes='Potential fit for contractor outreach.')
        payload.update(changes)
        return employees.create(payload)

    def activity(self, candidate, kind='outreach', text='The exact message already sent.', **changes):
        payload = dict(revision=candidate['revision'], kind=kind, text=text)
        payload.update(changes)
        return employees.add_activity(candidate['id'], payload)

    def test_candidate_create_partial_edit_and_reopen_persist_full_profile_and_history(self):
        candidate = self.candidate()
        self.assertEqual(candidate['revision'], 0)
        self.assertEqual(candidate['role'], 'setter')
        self.assertEqual(len(candidate['activities']), 1)
        self.assertEqual(candidate['activities'][0]['kind'], 'note')
        edited = employees.update(candidate['id'], dict(revision=0, stage='Screening',
                                  next_step='Arrange a 20-minute interview', notes='Has relevant experience.'))
        self.assertEqual(edited['revision'], 1)
        self.assertEqual(edited['email'], candidate['email'])
        self.assertEqual(edited['profile_url'], candidate['profile_url'])
        self.assertEqual(edited['experience'], candidate['experience'])
        history = '\n'.join(item['text'] for item in edited['activities'])
        self.assertIn('Sourced → Screening', history)
        self.assertIn('Has relevant experience.', history)
        self.assertIn('Arrange a 20-minute interview', history)
        self.assertEqual(employees.get(candidate['id']), edited)
        snapshot = employees.snapshot()
        self.assertEqual(snapshot['candidates'][0]['stage'], 'Screening')
        self.assertNotIn('activities', snapshot['candidates'][0])
        self.assertEqual(set(snapshot['templates']), {'setter', 'closer'})
        self.assertIsNone(employees.get(99999))

    def test_required_fields_enums_lengths_and_profile_urls_validate_before_creation(self):
        invalid = [dict(name=''), dict(role='sales lead'), dict(stage='Won'), dict(channel='Email'),
                   dict(profile_url='javascript:alert(1)'), dict(profile_url='ftp://example.com'),
                   dict(profile_url='https://user:secret@example.com/profile'),
                   dict(profile_url='https://example.com/bad path'), dict(profile_url='https://example.com:invalid'),
                   dict(email='not-an-address'), dict(name='X'*201), dict(notes='X'*12001),
                   dict(availability=None)]
        for changes in invalid:
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    self.candidate(**changes)
                self.assertEqual(employees.snapshot()['candidates'], [])
        for missing in ('name', 'role', 'stage'):
            payload = dict(name='Alex', role='closer', stage='Sourced')
            del payload[missing]
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                employees.create(payload)
        self.assertEqual(self.candidate(profile_url='http://example.com/profile')['profile_url'], 'http://example.com/profile')

    def test_invalid_or_stale_update_is_atomic_and_nonproceeding_is_retained(self):
        candidate = self.candidate()
        for payload in [dict(revision=True, stage='Hired'), dict(revision=0, stage='Deleted'),
                        dict(revision=0, name='', notes='Must not partially save')]:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                employees.update(candidate['id'], payload)
            self.assertEqual(employees.get(candidate['id']), candidate)
        changed = employees.update(candidate['id'], dict(revision=0, stage='Not proceeding'))
        self.assertEqual(changed['stage'], 'Not proceeding')
        self.assertEqual(len(employees.snapshot()['candidates']), 1)
        self.assertEqual(changed['notes'], candidate['notes'])
        with self.assertRaises(store.Conflict):
            employees.update(candidate['id'], dict(revision=0, stage='Hired'))
        self.assertEqual(employees.get(candidate['id']), changed)
        with self.assertRaises(LookupError):
            employees.update(99999, dict(revision=0, name='Missing'))

    def test_simultaneous_edits_allow_one_revision_and_reject_the_other(self):
        candidate = self.candidate()
        barrier = threading.Barrier(2)
        def save(label):
            barrier.wait()
            try:
                return employees.update(candidate['id'], dict(revision=0, next_step=label))
            except store.Conflict:
                return 'conflict'
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(save, ['First edit', 'Second edit']))
        self.assertEqual(results.count('conflict'), 1)
        current = employees.get(candidate['id'])
        self.assertEqual(current['revision'], 1)
        self.assertIn(current['next_step'], ['First edit', 'Second edit'])
        self.assertEqual(len(current['activities']), 2)

    def test_actual_sent_outreach_and_reply_advance_only_the_early_stages(self):
        candidate = self.candidate()
        sent = self.activity(candidate, occurred_at='2030-01-02T09:00:00-07:00', channel='Instagram')
        self.assertEqual((sent['stage'], sent['revision']), ('Contacted', 1))
        self.assertEqual(sent['activities'][0]['occurred_at'], '2030-01-02T16:00:00+00:00')
        self.assertEqual(sent['activities'][0]['channel'], 'Instagram')
        self.assertEqual(sent['latest_message'], 'The exact message already sent.')
        replied = self.activity(sent, kind='reply', text='Yes, can you tell me about the role?',
                                occurred_at='2030-01-02T17:00:00Z')
        self.assertEqual(replied['stage'], 'Replied')
        self.assertEqual(replied['last_activity_at'], '2030-01-02T17:00:00+00:00')
        self.assertEqual(replied['latest_message'], 'Yes, can you tell me about the role?')
        noted = self.activity(replied, kind='note', text='Review sales experience.',
                              occurred_at='2030-01-02T18:00:00Z')
        self.assertEqual(noted['stage'], 'Replied')
        self.assertEqual(noted['last_activity_at'], '2030-01-02T18:00:00+00:00')
        self.assertEqual(noted['latest_message'], replied['latest_message'])
        for stage in ('Screening', 'Interview booked', 'Trial', 'Hired', 'Not proceeding'):
            current = employees.get(candidate['id'])
            advanced = employees.update(candidate['id'], dict(revision=current['revision'], stage=stage))
            for kind in ('outreach', 'reply'):
                advanced = self.activity(advanced, kind=kind)
                self.assertEqual(advanced['stage'], stage)
        direct_reply = self.activity(self.candidate(name='New respondent'), kind='reply')
        self.assertEqual(direct_reply['stage'], 'Replied')

    def test_activity_retries_are_idempotent_even_with_stale_revision_or_a_later_profile_edit(self):
        candidate = self.candidate()
        payload = dict(revision=0, kind='outreach', text='Already sent this exact DM.', idempotency_key='client-click-1')
        first = employees.add_activity(candidate['id'], payload)
        after_edit = employees.update(candidate['id'], dict(revision=1, channel='LinkedIn'))
        repeated = employees.add_activity(candidate['id'], payload)
        self.assertEqual(repeated, after_edit)
        self.assertEqual(len([item for item in repeated['activities'] if item['kind']=='outreach']), 1)
        self.assertEqual(first['activities'][0]['channel'], 'Skool')
        with self.assertRaises(store.Conflict):
            employees.add_activity(candidate['id'], {**payload, 'text':'A different message.'})
        self.assertEqual(employees.get(candidate['id']), after_edit)
        another = self.candidate(name='Another person')
        self.assertEqual(employees.add_activity(another['id'], payload)['revision'], 1)

    def test_duplicate_concurrent_activity_has_one_record_and_one_revision(self):
        candidate = self.candidate()
        barrier = threading.Barrier(2)
        def save(_):
            barrier.wait()
            return self.activity(candidate, idempotency_key='same-client-action')
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(save, range(2)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0]['revision'], 1)
        self.assertEqual(len([item for item in results[0]['activities'] if item['kind']=='outreach']), 1)

    def test_activity_validation_stale_revision_and_timezone_fail_without_partial_write(self):
        candidate = self.candidate()
        invalid = [dict(text=''), dict(kind='draft'), dict(channel='Email'),
                   dict(occurred_at='2030-01-02T09:00:00'), dict(occurred_at='bad date'),
                   dict(idempotency_key=[]), dict(revision=True), dict(text='X'*12001)]
        for changes in invalid:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.activity(candidate, **changes)
            self.assertEqual(employees.get(candidate['id']), candidate)
        sent = self.activity(candidate)
        with self.assertRaises(store.Conflict):
            self.activity(candidate)
        self.assertEqual(employees.get(candidate['id']), sent)
        with self.assertRaises(LookupError):
            employees.add_activity(99999, dict(revision=0, kind='note', text='Missing candidate'))

    def test_templates_are_editable_persistent_and_do_not_create_messages(self):
        before = employees.snapshot()
        text = 'Hi, are you open to discussing a setter role at BMT?'
        templates = employees.save_template('setter', dict(text=text))
        self.assertEqual(templates['setter'], text)
        self.assertEqual(templates['closer'], before['templates']['closer'])
        self.assertEqual(employees.snapshot()['templates'], templates)
        self.assertEqual(employees.snapshot()['candidates'], [])
        for role, payload in [('manager',dict(text='Hi')), ('setter',dict(text='')), ('closer',dict(text='X'*12001))]:
            with self.subTest(role=role), self.assertRaises(ValueError):
                employees.save_template(role, payload)
        self.assertEqual(employees.snapshot()['templates'], templates)

    def test_recruiting_never_creates_or_changes_sales_leads_notes_calls_or_outreach(self):
        sales_id = store.add_lead('Actual contractor', contact='Pat', phone='5550100', stage='Prospect')
        sales_before = store.list_leads()
        with store.connect() as con:
            notes_before = [dict(row) for row in con.execute('SELECT * FROM crm_notes')]
            outreach_before = [dict(row) for row in con.execute('SELECT * FROM crm_outreach_events')]
        candidate = self.candidate()
        current = self.activity(candidate)
        current = self.activity(current, kind='reply', text='Available to discuss the role.')
        employees.update(candidate['id'], dict(revision=current['revision'], role='closer', stage='Interview booked'))
        employees.save_template('closer', dict(text='Closer recruiting message.'))
        self.assertEqual(store.list_leads(), sales_before)
        self.assertEqual(store.get_lead(sales_id)['company'], 'Actual contractor')
        with store.connect() as con:
            self.assertEqual([dict(row) for row in con.execute('SELECT * FROM crm_notes')], notes_before)
            self.assertEqual([dict(row) for row in con.execute('SELECT * FROM crm_outreach_events')], outreach_before)
            self.assertFalse(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='crm_call_events'").fetchone())


if __name__ == '__main__':
    unittest.main()
