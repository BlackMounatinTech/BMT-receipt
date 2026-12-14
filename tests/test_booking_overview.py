import os
import tempfile
import unittest
from unittest.mock import patch


class BookingOverviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(os.environ, {'BMT_DATA_DIR': self.temp.name})
        env.start()
        self.addCleanup(env.stop)
        import crm_web
        self.client = crm_web.app.test_client()

    def test_public_player_and_seekable_video(self):
        page = self.client.get('/booking-overview')
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'controls playsinline', page.data)
        self.assertIn(b'booking-overview-20261214.mp4', page.data)
        self.assertNotIn(b'crm.js', page.data)
        video = self.client.get('/booking-overview/assets/booking-overview-20261214.mp4',
                                headers={'Range': 'bytes=0-127'})
        self.assertEqual(video.status_code, 206)
        self.assertEqual(len(video.data), 128)
        self.assertIn('video/mp4', video.content_type)
        self.assertIn('immutable', video.headers['Cache-Control'])
        self.assertIn(b'ftyp', video.data)

    def test_private_files_not_served(self):
        self.assertEqual(self.client.get('/booking-overview/assets/crm_store.py').status_code, 404)
        self.assertEqual(self.client.get('/booking-overview/assets/evidence.json').status_code, 404)
