import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import crm_store as store
import crm_priorities_sync as sync


class PriorityDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'BMT_DATA_DIR': self.tmp.name})
        self.env.start()
        self.now = datetime(2026, 12, 2, 13, tzinfo=timezone.utc)
        self.settings = {'enabled': True, 'push_time': '04:45'}
        self.payload = {'plan_date': '2026-12-02', 'periods': {}}
        module = SimpleNamespace(config=lambda: {'settings': self.settings}, plan=lambda now: self.payload)
        self.module = patch.dict(sys.modules, {'crm_priorities': module})
        self.module.start()
        self.sent = []

    def tearDown(self):
        self.module.stop()
        self.env.stop()
        self.tmp.cleanup()

    def sender(self, payload):
        self.sent.append(payload)
        return {'added': 2, 'updated': 0, 'skipped': 0}

    def test_before_morning_and_paused_do_not_deliver(self):
        early = self.now.replace(hour=11)
        self.assertEqual(sync.run_due(early, sender=self.sender)['state'], 'waiting')
        self.settings['enabled'] = False
        self.assertEqual(sync.run_due(self.now, sender=self.sender)['state'], 'paused')
        self.assertEqual(self.sent, [])
        sync.run_due(self.now, force=True, sender=self.sender)
        self.assertEqual(len(self.sent), 1)

    def test_success_is_persistent_once_per_local_day_with_manual_resync(self):
        result = sync.run_due(self.now, sender=self.sender)
        self.assertEqual(result['state'], 'synced')
        self.assertEqual(result['last_success_at'], self.now.isoformat())
        self.assertEqual(result['result']['added'], 2)
        sync.run_due(self.now + timedelta(hours=1), sender=self.sender)
        self.assertEqual(len(self.sent), 1)
        sync.run_due(self.now + timedelta(hours=2), force=True, sender=self.sender)
        self.assertEqual(len(self.sent), 2)
        sync.run_due(self.now + timedelta(days=1), sender=self.sender)
        self.assertEqual(len(self.sent), 3)

    def test_failure_preserves_last_success_and_waits_before_retry(self):
        sync.run_due(self.now, sender=self.sender)
        tomorrow = self.now + timedelta(days=1)
        def fail(_):
            raise TimeoutError('simulated connection timeout')
        with self.assertLogs(level='ERROR'):
            result = sync.run_due(tomorrow, sender=fail)
        self.assertEqual(result['state'], 'error')
        self.assertEqual(result['last_success_at'], self.now.isoformat())
        sync.run_due(tomorrow + timedelta(minutes=14), sender=self.sender)
        self.assertEqual(len(self.sent), 1)
        result = sync.run_due(tomorrow + timedelta(minutes=15), sender=self.sender)
        self.assertEqual(result['state'], 'synced')
        self.assertIsNone(result['error'])
        self.assertEqual(len(self.sent), 2)

    def test_parallel_and_crashed_runs_use_a_lease(self):
        def reentrant(payload):
            result = sync.run_due(self.now, force=True, sender=self.sender)
            self.assertEqual(result['state'], 'syncing')
            return self.sender(payload)
        sync.run_due(self.now, sender=reentrant)
        self.assertEqual(len(self.sent), 1)
        with store.connect() as con:
            con.execute('UPDATE crm_priorities_sync SET last_success_day=NULL,lease_id=?,lease_until=? WHERE id=1',
                        ('crashed', (self.now + timedelta(minutes=1)).isoformat()))
        sync.run_due(self.now + timedelta(minutes=2), sender=self.sender)
        self.assertEqual(len(self.sent), 2)

    def test_failed_manual_resync_retries_even_after_success_and_before_daily_time(self):
        early = self.now.replace(hour=10)
        sync.run_due(early, force=True, sender=self.sender)
        def fail(_):raise TimeoutError('simulated connection timeout')
        with self.assertLogs(level='ERROR'):
            result = sync.run_due(early + timedelta(minutes=1), force=True, sender=fail)
        self.assertIn('automatic retry', result['error'])
        self.assertEqual(result['next_run_at'], (early + timedelta(minutes=16)).isoformat())
        sync.run_due(early + timedelta(minutes=15), sender=self.sender)
        self.assertEqual(len(self.sent), 1)
        result = sync.run_due(early + timedelta(minutes=16), sender=self.sender)
        self.assertEqual(result['state'], 'synced')
        self.assertEqual(len(self.sent), 2)

    def test_paused_manual_failure_does_not_promise_an_automatic_retry(self):
        self.settings['enabled'] = False
        def fail(_):raise TimeoutError('simulated connection timeout')
        with self.assertLogs(level='ERROR'):
            result = sync.run_due(self.now, force=True, sender=fail)
        self.assertIn('Use Sync now', result['error'])
        self.assertIsNone(result['next_run_at'])
        sync.run_due(self.now + timedelta(hours=1), sender=self.sender)
        self.assertEqual(self.sent, [])

    def test_midnight_and_next_run_use_vancouver_not_utc_day(self):
        local_evening = datetime(2026, 12, 3, 2, tzinfo=timezone.utc)
        sync.run_due(local_evening, sender=self.sender)
        with store.connect() as con:
            day = con.execute('SELECT last_success_day FROM crm_priorities_sync').fetchone()[0]
        self.assertEqual(day, '2026-12-02')
        self.assertIn('2026-12-03T04:45:00', sync.status(local_evening)['next_run_at'])
        with self.assertRaises(ValueError):
            sync.run_due(datetime(2026, 12, 2), sender=self.sender)

    def test_existing_csrf_session_and_exact_payload_are_used_for_notes(self):
        calls = []
        class Session:
            def __enter__(self):return self
            def __exit__(self, *_):pass
            def get(self, url, **kwargs):
                calls.append(('GET', url, kwargs))
                return SimpleNamespace(status_code=200, text='<meta content="test-token" name="csrf">')
            def put(self, url, **kwargs):
                calls.append(('PUT', url, kwargs))
                return SimpleNamespace(status_code=200, json=lambda: {'ok':True,'plan_date':'2026-12-02','added':2,'updated':0,'skipped':0})
        result = sync.deliver(self.payload, Session)
        self.assertEqual(result['added'], 2)
        self.assertEqual(calls[0][1], sync.NOTES_BASE)
        self.assertEqual(calls[1][1], sync.NOTES_BASE + 'api/integrations/bmt-priorities')
        self.assertEqual(calls[1][2]['headers']['X-CSRF-Token'], 'test-token')
        self.assertEqual(calls[1][2]['json'], self.payload)
        self.assertFalse(calls[1][2]['allow_redirects'])

    def test_unconfirmed_remote_writes_are_not_reported_as_success(self):
        class Session:
            def __enter__(self):return self
            def __exit__(self, *_):pass
            def get(self, *args, **kwargs):
                return SimpleNamespace(status_code=200,text='<meta name="csrf" content="test-token">')
            def put(self, *args, **kwargs):
                return SimpleNamespace(status_code=200,json=lambda:{'ok':True,'plan_date':'2026-12-01'})
        with self.assertRaisesRegex(RuntimeError, 'did not confirm'):
            sync.deliver(self.payload, Session)


if __name__ == '__main__':
    unittest.main()
