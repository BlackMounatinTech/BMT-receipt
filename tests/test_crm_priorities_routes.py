import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import crm_store as store
import crm_web


class PriorityRoutesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'BMT_DATA_DIR': self.tmp.name})
        self.env.start()
        self.client = crm_web.app.test_client()
        self.page = self.client.get('/')
        with self.client.session_transaction() as session:
            self.headers = {'X-CSRF-Token': session['csrf']}

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_tracker_loads_without_sending_or_changing_leads(self):
        before = store.list_leads()
        with patch('crm_priorities_sync.deliver') as sender:
            response = self.client.get('/api/priorities')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['metrics']['paying_clients'], 0)
        self.assertIn('notes_sync', response.json)
        self.assertEqual(set(response.json['periods']), {'today','tomorrow','week','month'})
        self.assertIn('id="vision-priorities"', self.page.text)
        self.assertIn('/crm-assets/priorities.js?', self.page.text)
        self.assertEqual(store.list_leads(), before)
        sender.assert_not_called()

    def test_full_roadmap_and_download_share_the_published_cash_scenario(self):
        from datetime import datetime, timezone
        with patch('crm_priorities._now', return_value=datetime(2026, 12, 2, 16, tzinfo=timezone.utc)):
            data = self.client.get('/api/priorities').json
        months = data['roadmap']['months']
        self.assertEqual(len(months), 14)
        self.assertEqual(months[1]['target_clients'], 25)
        self.assertEqual(months[10]['target_clients'], 1000)
        self.assertEqual(months[1]['financial']['execution_dials'], 3120)
        self.assertEqual(data['periods']['month']['roadmap_target_calls'], 2875)
        tomorrow = data['periods']['tomorrow']
        self.assertEqual(tomorrow['target_calls'], tomorrow['min_calls'])
        self.assertGreaterEqual(tomorrow['min_calls'], 150)
        self.assertGreaterEqual(tomorrow['min_calls'], tomorrow['required_calls'])
        self.assertGreaterEqual(tomorrow['min_calls'], tomorrow['roadmap_target_calls'])
        self.assertEqual(tomorrow['max_calls'] - tomorrow['min_calls'], 150)
        self.assertEqual(tomorrow['founder_capacity_calls'], 250)
        self.assertEqual(tomorrow['workload']['available_hours'], 14)
        self.assertEqual(tomorrow['workload']['scheduled_meetings'], 0)
        self.assertEqual(tomorrow['workload']['meetings_hours'], 0)
        self.assertEqual([task['key'] for task in tomorrow['tasks']], ['call_goal', 'priority_action'])
        action = tomorrow['tasks'][1]
        self.assertEqual(set(action), {'key', 'text'})
        self.assertTrue(action['text'].strip())
        goal = tomorrow['tasks'][0]
        self.assertEqual(goal['selected_option'], 'minimum')
        self.assertEqual([option['key'] for option in goal['options']],
                         ['minimum', 'standard', 'maximum'])
        self.assertEqual([option['calls'] for option in goal['options']],
                         [tomorrow['min_calls'], tomorrow['standard_calls'], tomorrow['max_calls']])
        for option in goal['options']:
            expected = option['calls'] * data['assumptions']['booking_rate']
            self.assertLessEqual(option['bookings_low'], expected)
            self.assertGreaterEqual(option['bookings_high'], expected)
            self.assertLessEqual(option['bookings_high'] - option['bookings_low'], 1)
        self.assertAlmostEqual(data['roadmap']['financial_metadata']['minimum_opening_cash'], 14001.442636986296)
        download = self.client.get('/crm-assets/downloads/BMT-Exit-Roadmap.xlsx')
        self.assertEqual(download.status_code, 200)
        self.assertTrue(download.data.startswith(b'PK'))
        self.assertIn('id="vision-roadmap-data"', self.page.text)

    def test_settings_require_csrf_and_reject_stale_revisions(self):
        initial = self.client.get('/api/priorities').json
        payload = {'revision': initial['revision'], 'settings': {'daily_focus': 'Find a qualified closer'}}
        self.assertEqual(self.client.post('/api/priorities/settings', json=payload).status_code, 403)
        saved = self.client.post('/api/priorities/settings', json=payload, headers=self.headers)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json['settings']['daily_focus'], 'Find a qualified closer')
        self.assertEqual(saved.json['periods']['today']['tasks'][1],
                         {'key': 'priority_action', 'text': 'Find a qualified closer'})
        self.assertEqual(self.client.post('/api/priorities/settings', json=payload, headers=self.headers).status_code, 409)
        invalid = {'revision': saved.json['revision'], 'settings': {'enabled': 'false'}}
        self.assertEqual(self.client.post('/api/priorities/settings', json=invalid, headers=self.headers).status_code, 400)

    def test_manual_sync_is_explicit_and_csrf_protected(self):
        with patch('crm_priorities_sync.run_due') as run:
            self.assertEqual(self.client.post('/api/priorities/sync',json={}).status_code,403)
            self.assertEqual(self.client.post('/api/priorities/sync',json=[],headers=self.headers).status_code,400)
            run.assert_not_called()
            response = self.client.post('/api/priorities/sync',json={},headers=self.headers)
            self.assertEqual(response.status_code,200)
            run.assert_called_once_with(force=True)


if __name__ == '__main__':
    unittest.main()
