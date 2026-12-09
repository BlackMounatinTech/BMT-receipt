from datetime import date
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import crm_booked_research as research
import crm_calling
import crm_email_sequence as sequence
import crm_outreach_system as social
import crm_store as store


class EmailSequenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, BMT_DATA_DIR=temp.name)
        env.start()
        self.addCleanup(env.stop)

    def lead(self, name='Sample Patio', email='crew@sample.test', location='Plano, TX', **kwargs):
        return store.add_lead(name, contact='Jules', email=email, location=location, stage='Cold', **kwargs)

    def report(self, con, lead_id, location='Plano, TX', *, active_ad=False, areas=None, observation='PRIVATE evidence summary'):
        research.schema(con)
        company = dict(location=location, services=['Stamped patios'], service_areas=['Plano'] if areas is None else areas,
                       sources=[dict(url='https://sample.test/our-work', observation=observation)])
        ads = dict(status='running' if active_ad else 'none_found', ad_ids=['1001'] if active_ad else [],
                   source_url='https://www.facebook.com/ads/library/?id=1001', notes='PRIVATE ad research')
        con.execute("""INSERT INTO crm_booked_research
            (id,lead_id,state,requested_at,finished_at,report,baseline) VALUES (?,?,'complete',?,?,?,'{}')""",
                    (str(lead_id), lead_id, store.now(), store.now(), json.dumps(dict(company=company, ads=ads))))

    def test_called_lead_with_evidence_is_prepared_and_never_enrolled_by_preview(self):
        lid = self.lead()
        with store.connect() as con:
            self.report(con, lid)
            crm_calling.schema(con)
            crm_calling.record_event(con, 'prior-attempt', lid, 'No answer', store.now())
            con.execute("UPDATE crm_leads SET status='Contacted', website='https://sample.test' WHERE id=?", (lid,))
            before = con.total_changes
            candidate = sequence.prepare_candidate(con, lid)
            self.assertEqual(candidate, sequence.prepare_candidates(con)[0])
            self.assertEqual(con.total_changes, before)
        self.assertEqual(candidate['email_verification'], 'pending')
        self.assertTrue(candidate['email_domain_matches_website'])
        self.assertEqual(candidate['source_url'], 'https://sample.test/our-work')
        self.assertEqual(candidate['evidence_kind'], 'Company research')
        for text in ('stamped patios', 'Plano', 'CA$1,520.11', 'CA$388,917.18', '27 quotes', sequence.SITE, sequence.DIRT_WORKS_SITE):
            self.assertIn(text, candidate['body'])
        self.assertNotIn('PRIVATE', candidate['body'])
        self.assertNotIn('one of your Meta ads', candidate['body'])
        self.assertEqual([s['delay_days'] for s in candidate['steps']], [0, 3, 4, 5])
        self.assertEqual(len({s['body'] for s in candidate['steps']}), 4)

    def test_requires_matching_us_research_and_single_mailbox(self):
        canada = self.lead('Sample Toronto', 'crew@toronto.test', 'Toronto, ON')
        no_evidence = self.lead('No proof', 'sales@unresearched.test')
        invalid_email = self.lead('Invalid email', 'hi@bad.test,other@bad.test')
        no_area = self.lead('Unknown service area', 'crew@unknown.test')
        known = self.lead('Another Patio Co', 'crew@provider.test')
        with store.connect() as con:
            self.report(con, canada, 'Toronto, Ontario, Canada')
            self.report(con, invalid_email)
            self.report(con, no_area, areas=[])
            self.report(con, known, 'Plano, Texas, United States', active_ad=True)
            self.assertIsNone(sequence.prepare_candidate(con, no_evidence))
            drafts = sequence.prepare_candidates(con, followup_count=5)
        self.assertEqual([r['lead_id'] for r in drafts], [known])
        self.assertFalse(drafts[0]['email_domain_matches_website'])
        self.assertEqual(drafts[0]['evidence_kind'], 'Meta ad')
        self.assertEqual(len(drafts[0]['steps']), 6)

    def test_duplicate_active_customer_explicit_stop_and_previous_sequence_are_excluded(self):
        booked = self.lead('Won account', 'sales@won.test')
        duplicate = self.lead('Won alias', 'crew@won.test')
        paused = self.lead('Paused', 'contact@paused.test')
        unsubscribed = self.lead('Unsubscribed', 'office@unsubscribed.test')
        eligible = self.lead('Follow-up company', 'info@follow.test')
        with store.connect() as con:
            con.execute("UPDATE crm_leads SET status='Won' WHERE id=?", (booked,))
            con.execute("UPDATE crm_leads SET website='https://won.test' WHERE id IN (?,?)", (booked, duplicate))
            con.execute("UPDATE crm_leads SET status='Follow-up' WHERE id=?", (eligible,))
            for lid in (duplicate, paused, unsubscribed, eligible):
                self.report(con, lid)
            drafts = sequence.prepare_candidates(con, excluded_lead_ids={paused}, excluded_emails={'OFFICE@UNSUBSCRIBED.TEST'})
        self.assertEqual([d['lead_id'] for d in drafts], [eligible])

    def test_legacy_marketing_optout_controls_aliases_but_phone_only_does_not(self):
        blocked = self.lead('Office-only','no@office.test')
        alias = self.lead('Office alias','alias@office.test')
        invited = self.lead('Email invited','yes@email.test')
        with store.connect() as con:
            for lid in (blocked,alias,invited):
                self.report(con,lid)
            con.execute("UPDATE crm_leads SET website='https://office.test' WHERE id IN (?,?)",(blocked,alias))
            con.execute("INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)",
                        (blocked,'Michael','Owner asked us: please do not email this company again.',store.now()))
            con.execute("UPDATE crm_leads SET need=? WHERE id=?",
                        ('Do not contact by phone. Email me the details instead.',invited))
            self.assertEqual([d['lead_id'] for d in sequence.prepare_candidates(con)],[invited])
            self.assertEqual(sequence.eligible_contacts(con,[blocked,alias,invited]),{invited:'yes@email.test'})

    def test_due_dates_count_calendar_days_and_stop_on_reply_or_sequence_completion(self):
        friday = date(2026, 12, 11)
        self.assertEqual(sequence.next_followup_date(friday, 0), date(2026, 12, 14))
        self.assertEqual(sequence.next_followup_date('2026-12-11', 1), date(2026, 12, 15))
        self.assertIsNone(sequence.next_followup_date(friday, 0, stopped=True))
        self.assertIsNone(sequence.next_followup_date(friday, 3))
        self.assertEqual(sequence.next_followup_date(friday, 3, 4), date(2026, 12, 18))
        with self.assertRaises(ValueError):
            sequence.next_followup_date(friday, 1, 6)

    def test_revalidating_saved_batch_checks_company_identity_and_current_exclusions(self):
        first = self.lead()
        duplicate = self.lead('Same firm', 'office@sample.test')
        other = self.lead('Separate firm', 'crew@another.test')
        with store.connect() as con:
            for lid in (first, duplicate, other):
                self.report(con, lid)
            con.execute("UPDATE crm_leads SET website='https://sample.test' WHERE id IN (?,?)", (first, duplicate))
            self.assertEqual(sequence.prepare_candidates(con, only_ids=[duplicate]), [])
            current = sequence.prepare_candidates(con, only_ids=[first, other], excluded_emails=['crew@sample.test'])
            self.assertEqual([d['lead_id'] for d in current], [other])

    def test_address_provenance_and_configured_footer_on_every_step(self):
        lid = self.lead()
        with store.connect() as con, patch.dict(os.environ, BMT_OUTREACH_POSTAL_ADDRESS='PO Box 101, Sample Town'):
            self.report(con, lid, observation='Contact address on page: crew@sample.test for quotes')
            draft = sequence.prepare_candidate(con, lid)
            self.assertEqual(draft['email_source_url'], 'https://sample.test/our-work')
            self.assertEqual(draft['email_verification'], 'pending')
            for step in draft['steps']:
                self.assertIn('PO Box 101, Sample Town', step['body'])
                self.assertIn('unsubscribe', step['body'])

    def test_a_human_social_reply_suppresses_email_for_same_lead(self):
        lid = self.lead()
        with store.connect() as con:
            self.report(con, lid)
            social.schema(con)
            src = 'https://www.facebook.com/ads/library/?id=444'
            qualified = json.dumps(dict(country='USA', us_state='TX', review_result='pass'))
            review = json.dumps(dict(grounded=True, observation='I saw the driveway in your ad',
                                     approach='I’d add the towns you serve'))
            con.execute("""INSERT INTO crm_ai_prospects
                (id,identity,lead_id,company,location,trade,channel,profile_url,website,phone,email,ad_url,issue,improvement,
                scale_evidence,evidence,checked_at,message,state,created_at,source_type,message_review,qualification)
                VALUES ('social','sample.test',?,'Sample Patio','Plano, TX','Concrete','Facebook','https://www.facebook.com/sample',
                'https://sample.test','','crew@sample.test',?,'','','','',?,'','sent',?,'ad_issue',?,?)""",
                (lid, src, store.now(), store.now(), review, qualified))
            draft = sequence.prepare_candidate(con, lid)
            self.assertEqual(draft['source_url'], src)
            self.assertIn('towns you serve', draft['body'])
            con.execute("INSERT INTO crm_ai_replies VALUES ('reply','social',?,'Thanks','Question','https://fb.com/sample','')", (store.now(),))
            self.assertIsNone(sequence.prepare_candidate(con, lid))


if __name__ == '__main__':
    unittest.main()
