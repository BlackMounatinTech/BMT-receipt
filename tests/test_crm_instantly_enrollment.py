import os
import unittest
from unittest.mock import Mock, patch

import requests

import crm_instantly_enrollment as staging


class StagingTests(unittest.TestCase):
    def setUp(self):
        settings = patch.dict(os.environ, {'INSTANTLY_STAGING_LIST_ID': 'approved-drafts-list',
                                            'INSTANTLY_API_KEY': 'unit-test-key', 'INSTANTLY_PAID_VERIFICATION': 'true',
                                            'INSTANTLY_CAMPAIGN_ID': 'a-live-campaign'})
        settings.start()
        self.addCleanup(settings.stop)
        self.draft = {'email': 'Team@example.org', 'subject': 'An idea for your patio ad',
                      'company': 'Example', 'steps': [{'step': i, 'body': 'Letter %d' % i} for i in range(6)]}

    @patch('crm_instantly_enrollment.requests.post')
    def test_stage_only_with_verification_and_idempotency(self, post):
        post.return_value = Mock(status_code=200, json=lambda: {
            'status': 'success', 'total_sent': 1, 'leads_uploaded': 1,
            'created_leads': [{'index': 0, 'id': 'lead-1', 'email': 'team@example.org'}]})
        self.assertEqual(staging.stage_draft(self.draft)['status'], 'uploaded')
        call = post.call_args
        self.assertTrue(call.args[0].endswith('/api/v2/leads/add'))
        payload = call.kwargs['json']
        self.assertNotIn('campaign_id', payload)
        self.assertEqual(payload['list_id'], 'approved-drafts-list')
        self.assertTrue(payload['verify_leads_on_import'] and payload['skip_if_in_workspace'])
        self.assertFalse(call.kwargs['allow_redirects'])
        self.assertEqual(payload['leads'][0]['custom_variables']['bmt_followup_5'], 'Letter 5')
        self.assertEqual(payload['leads'][0]['custom_variables']['bmt_intro'], 'Letter 0')
        staging.stage_draft(self.draft)
        self.assertEqual(post.call_args.kwargs['json']['idempotency_key'], payload['idempotency_key'])
        self.draft['subject'] += '!'
        staging.stage_draft(self.draft)
        self.assertNotEqual(post.call_args.kwargs['json']['idempotency_key'], payload['idempotency_key'])

    @patch('crm_instantly_enrollment.requests.post')
    def test_explicit_skip_and_ambiguous_writes(self, post):
        post.return_value = Mock(status_code=200, json=lambda: {
            'status': 'success', 'total_sent': 1, 'leads_uploaded': 0, 'in_blocklist': 1})
        self.assertEqual(staging.stage_draft(self.draft)['status'], 'skipped')
        post.return_value = Mock(status_code=200, json=lambda: {
            'status': 'success', 'total_sent': 1, 'leads_uploaded': 1,
            'created_leads': [{'index': 0, 'id': 'other', 'email': 'other@example.net'}]})
        self.assertEqual(staging.stage_draft(self.draft)['status'], 'uncertain')
        post.side_effect = requests.Timeout('private error body')
        self.assertEqual(staging.stage_draft(self.draft)['status'], 'uncertain')

    @patch('crm_instantly_enrollment.requests.post')
    def test_incomplete_drafts_or_missing_list_cannot_stage(self, post):
        with patch.dict(os.environ, {'INSTANTLY_STAGING_LIST_ID': ''}):
            self.assertFalse(staging.configured())
            with self.assertRaisesRegex(ValueError, 'staging list'):
                staging.stage_draft(self.draft)
        self.draft['steps'][0]['step'] = 1
        with self.assertRaisesRegex(ValueError, 'in order'):
            staging.stage_draft(self.draft)
        post.assert_not_called()
