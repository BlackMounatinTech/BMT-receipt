import os
import unittest
from unittest.mock import Mock, patch

import requests

import crm_instantly as adapter


START = '2026-12-08T12:00:00Z'
END = '2026-12-08T12:15:00Z'


def row(uid, kind, **values):
    return dict({'id': uid, 'ue_type': kind, 'campaign_id': 'campaign-a',
                 'timestamp_created': START, 'eaccount': 'Sender@example.com',
                 'from_address_email': 'lead@example.net', 'subject': 'Driveway ad',
                 'body': {'text': 'Reply'}}, **values)


def response(data):
    return Mock(status_code=200, headers={}, json=Mock(return_value=data))


class InstantlySyncTests(unittest.TestCase):
    def setUp(self):
        config = patch.dict(os.environ, {'INSTANTLY_API_KEY': 'unit-test-key',
                                         'INSTANTLY_CAMPAIGN_ID': 'campaign-a'})
        config.start()
        self.addCleanup(config.stop)

    @patch('crm_instantly.time.sleep')
    @patch('crm_instantly.requests.get')
    def test_reads_whole_threads_by_creation_time_with_cursor_and_stable_ids(self, get, sleep):
        get.side_effect = [
            response({'items': [row('sent', 1, lead='Boss@example.com', step='1')],
                      'next_starting_after': 'cursor-from-provider'}),
            response({'items': [row('human', 2, timestamp_email='2026-12-01T05:00:00Z',
                                    body={'html': '<div>Hi <b>Michael</b><br>Call me.</div>'}),
                                row('auto', 2, is_auto_reply=1), row('follow', 1, step='4'),
                                row('unknown', 1, step='step-123'), row('scheduled', 4),
                                row('foreign', 2, campaign_id='unrelated'), row('manual', 3)]})]
        page_a, page_b = list(adapter.iter_campaign_pages(START, END))
        self.assertEqual([(e['id'], e['kind'], e['step']) for e in page_a + page_b], [
            ('sent', 'initial', 0), ('human', 'reply', None), ('auto', 'auto_reply', None),
            ('follow', 'followup', 3), ('unknown', 'sent_unknown', None), ('manual', 'manual', None)])
        self.assertEqual(page_a[0]['email'], 'boss@example.com')
        self.assertEqual(page_b[0]['email'], 'lead@example.net')
        self.assertEqual(page_b[0]['body'], 'Hi Michael\nCall me.')
        self.assertEqual(page_b[0]['occurred_at'], '2026-12-01T05:00:00Z')
        opts = get.call_args_list[0].kwargs
        self.assertEqual(opts['params']['min_timestamp_created'], '2026-12-08T11:59:59Z')
        self.assertEqual(opts['params']['latest_of_thread'], 'false')
        self.assertEqual(opts['params']['campaign_id'], 'campaign-a')
        self.assertFalse(opts['allow_redirects'])
        self.assertEqual(get.call_args.kwargs['params']['starting_after'], 'cursor-from-provider')
        sleep.assert_called_once()

    @patch('crm_instantly.time.sleep')
    @patch('crm_instantly.requests.get')
    def test_cursor_loops_and_bad_pages_do_not_signal_success(self, get, sleep):
        get.return_value = response({'items': [], 'next_starting_after': 'loop'})
        with self.assertRaisesRegex(adapter.InstantlyError, 'cursor'):
            list(adapter.iter_campaign_pages(START, END))
        get.return_value = response({'next_starting_after': None})
        with self.assertRaisesRegex(adapter.InstantlyError, 'page'):
            list(adapter.iter_campaign_pages(START, END))

    @patch('crm_instantly.requests.get')
    def test_no_key_no_network_and_sanitized_provider_error_paths(self, get):
        with patch.dict(os.environ, {'INSTANTLY_CAMPAIGN_ID': ''}):
            self.assertFalse(adapter.configured())
            with self.assertRaises(adapter.InstantlyError):
                list(adapter.iter_campaign_pages(START, END))
        get.assert_not_called()
        get.return_value = Mock(status_code=429, headers={'Retry-After': '121'}, text='sensitive detail')
        with self.assertRaises(adapter.InstantlyError) as caught:
            list(adapter.iter_campaign_pages(START, END))
        self.assertEqual(caught.exception.retry_after, 121)
        get.return_value = Mock(status_code=403, text='sensitive detail')
        with self.assertRaisesRegex(adapter.InstantlyError, 'read access') as caught:
            list(adapter.iter_campaign_pages(START, END))
        self.assertNotIn('sensitive', str(caught.exception))
        get.side_effect = requests.ConnectionError('sensitive detail')
        with self.assertRaisesRegex(adapter.InstantlyError, 'reached') as caught:
            list(adapter.iter_campaign_pages(START, END))
        self.assertNotIn('sensitive', str(caught.exception))

    @patch('crm_instantly.requests.get')
    def test_delivery_reports_only_assigned_accounts_and_detects_partial_inventory(self, get):
        get.side_effect = [
            response({'id': 'campaign-a', 'daily_limit': 225, 'status': 1, 'stop_on_reply': True,
                      'timestamp_created': START, 'campaign_schedule': {'schedules': [{'timezone':'America/Vancouver'}]},
                      'email_list': ['own@example.com', 'missing@example.com'], 'email_tag_list': ['a']}),
            response({'items': [{'email': 'own@example.com', 'daily_limit': 9, 'status': 1, 'warmup_status': 1},
                                {'email': 'other@example.com', 'daily_limit': 80},
                                {'email': 'tagged@example.com', 'tags': [{'id': 'a'}]}]})]
        result = adapter.delivery_summary()
        self.assertFalse(result['complete'])
        self.assertEqual(result['daily_limit'], 225)
        self.assertEqual([m['email'] for m in result['mailboxes']], ['own@example.com', 'tagged@example.com'])
        self.assertEqual(result['mailboxes'][0]['warmup_status'], 1)
        self.assertEqual(result['created_at'], START)
        self.assertEqual(result['campaign_schedule']['schedules'][0]['timezone'], 'America/Vancouver')

    def test_html_history_is_removed_from_a_received_message(self):
        body={'html':'<p>Call me.</p><div class="gmail_quote"><div>Previous: Unsubscribe.</div></div>'}
        result=adapter._normalize(row('reply',2,body=body),'campaign-a')
        self.assertEqual(result['body'],'Call me.')

    @patch('crm_instantly.requests.get')
    def test_workspace_usage_is_all_campaigns_and_budget_is_conservative(self,get):
        plan={'plan_name':'Growth','product_id':'pid_g_v2','total_lead_limit':1000,'current_lead_count':440}
        get.side_effect=[response(dict(subscriptions=dict(outreach=plan))),
                         response([dict(date='2026-12-08',sent=4570,new_leads_contacted=900)])]
        result=adapter.workspace_allowance(END)
        self.assertEqual((result['contact_slots'],result['remaining_sends']),(560,430))
        query=get.call_args.kwargs['params']
        self.assertNotIn('campaign_id',query)
        self.assertEqual(query['start_date'],'2026-11-07T12:15:00Z')
        get.side_effect=[response(dict(subscriptions=dict(outreach=dict(plan,product_id='unrecognized'))))]
        with self.assertRaisesRegex(adapter.InstantlyError,'allowance'):
            adapter.workspace_allowance(END)

    @patch('crm_instantly.requests.post')
    def test_status_sweeps_are_scoped_pageable_and_idempotent(self, post):
        bounced = {'id':'lead-1', 'email':'Office@example.org', 'status':-1,
                   'campaign':'campaign-a', 'timestamp_updated': START}
        unsubscribed = dict(bounced, status=-2)
        post.side_effect = [response({'items':[bounced], 'next_starting_after':'lead-1'}),
                            response({'items':[dict(bounced, campaign='elsewhere')]}),
                            response({'items':[unsubscribed]}),
                            response({'items':[dict(bounced, timestamp_updated=END)]}),
                            response({'items':[unsubscribed]})]
        first = [event for page in adapter.iter_stop_pages() for event in page]
        second = [event for page in adapter.iter_stop_pages() for event in page]
        self.assertEqual([e['id'] for e in first], [e['id'] for e in second])
        self.assertNotEqual(first[0]['id'], first[1]['id'])
        self.assertEqual([e['kind'] for e in first], ['bounce','unsubscribe'])
        self.assertEqual(first[0]['email'], 'office@example.org')
        self.assertEqual(post.call_args_list[1].kwargs['json']['starting_after'], 'lead-1')
        self.assertEqual(post.call_args_list[2].kwargs['json']['filter'], 'FILTER_VAL_UNSUBSCRIBED')
        for call in post.call_args_list:
            self.assertEqual(call.args[0], adapter.API + '/leads/list')
            self.assertEqual(call.kwargs['json']['campaign'], 'campaign-a')

    @patch('crm_instantly.requests.get')
    def test_daily_reports_cut_across_utc_midnight_and_dst_boundary(self, get):
        # Spring-forward Vancouver calendar day is 23 hours long, spans two UTC dates.
        get.return_value = response([{'date': '2026-03-08', 'sent': 200, 'new_leads_contacted': 75},
                                     {'date': '2026-03-09', 'sent': 25, 'new_leads_contacted': 10}])
        window = ('2026-03-08T00:00:00-08:00', '2026-03-09T00:00:00-07:00')
        self.assertEqual(adapter.delivery_counts(*window), {'total': 225, 'initial': 85, 'followup': 140})
        params = get.call_args.kwargs['params']
        self.assertEqual(params['start_date'], '2026-03-08T08:00:00Z')
        self.assertEqual(params['end_date'], '2026-03-09T06:59:59.999999Z')
        get.return_value = response([{'date': '2026-03-07', 'sent': 5, 'new_leads_contacted': 3}])
        self.assertIsNone(adapter.delivery_counts(*window))
        get.return_value = response([{'date': '2026-03-08', 'sent': 5, 'new_leads_contacted': 6}])
        self.assertIsNone(adapter.delivery_counts(*window))
        get.return_value = Mock(status_code=403)
        self.assertIsNone(adapter.delivery_counts(*window))
