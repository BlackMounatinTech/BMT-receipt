import os
import unittest
from unittest.mock import patch

import crm_appointments
import crm_booking_email


class BookingEmailCopyTests(unittest.TestCase):
    def setUp(self):
        self.lead = dict(contact='John Doe', company='John & Sons', email='john@example.com',
                         booking_mode='zoom', zoom_url='https://example.zoom.us/j/123',
                         status='Call booked', call_start_utc='2030-01-02T14:00:00+00:00',
                         call_zone='Eastern')

    def test_default_confirmation_includes_approved_vsl(self):
        with patch.dict(os.environ):
            os.environ.pop('BMT_BOOKING_VIDEO_URL', None)
            result = crm_appointments.preview(self.lead)
        self.assertIn(crm_booking_email.VIDEO_URL, result['body'])
        self.assertIn('Watch the quick overview', result['html'])

    @patch.dict(os.environ, {'BMT_BOOKING_VIDEO_URL': 'https://bmt-receipt.onrender.com/booking-overview'})
    def test_legacy_host_override_uses_the_branded_page(self):
        result = crm_appointments.preview(self.lead)
        self.assertIn('https://blackmountaintech.ca/booking-overview/', result['body'])
        self.assertNotIn('bmt-receipt.onrender.com/booking-overview', result['html'])

    @patch.dict(os.environ, {'BMT_BOOKING_VIDEO_URL': 'https://example.com/watch?v=1&source=email'})
    def test_both_zoom_confirmation_paths_use_approved_copy(self):
        results = []
        for ad_preview in (False, True):
            results.append(crm_appointments.preview(dict(self.lead, booking_ad_preview=ad_preview),
                                                    for_delivery=True))
        self.assertEqual(results[0], results[1])
        result = results[0]
        self.assertEqual(result['subject'], 'Black Mountain Technologies - Zoom call')
        for text in ('9:00 AM (Eastern time)', 'Watch the quick overview →',
                     'See you then,\n\nMichael MacKrell\nBlack Mountain Technologies\n',
                     'michael@blackmountaintechnologies.ca\n250-254-2377\nblackmountaintech.ca'):
            self.assertIn(text, result['body'])
        self.assertNotIn('On our call,', result['body'])
        self.assertIn('explaining what we’ll go over on the Zoom call.', result['body'])
        self.assertIn('v=1&amp;source=email', result['html'])
        self.assertEqual(result['inline_images'], [])
        self.assertNotIn('<strong>', result['html'])
        self.assertNotIn('<img', result['html'])

    @patch.dict(os.environ, {'BMT_BOOKING_VIDEO_URL': ''})
    def test_unrecorded_video_never_sends_a_placeholder_or_promised_link(self):
        result = crm_appointments.preview(self.lead)
        self.assertNotIn('video', result['body'])
        self.assertNotIn('Watch the quick overview', result['html'])
        self.assertIn(self.lead['zoom_url'], result['body'])
        self.assertNotIn('[', result['body'])

    @patch.dict(os.environ, {'BMT_BOOKING_VIDEO_URL': 'javascript:alert(1)'})
    def test_invalid_video_url_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'https://'):
            crm_appointments.preview(self.lead)


if __name__ == '__main__':
    unittest.main()
