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

    def test_confirmation_omits_video_even_with_existing_environment_override(self):
        for value in ('', 'https://blackmountaintech.ca/booking-overview/',
                      'https://bmt-receipt.onrender.com/booking-overview',
                      'javascript:alert(1)'):
            with self.subTest(value=value), patch.dict(os.environ, {'BMT_BOOKING_VIDEO_URL': value}):
                result = crm_appointments.preview(self.lead)
                for content in (result['body'], result['html']):
                    self.assertNotIn('video', content.lower())
                    self.assertNotIn('Watch the quick overview', content)
                    self.assertNotIn('booking-overview', content)
                    self.assertIn(self.lead['zoom_url'], content)

    @patch.dict(os.environ, {'BMT_BOOKING_VIDEO_URL': 'https://example.com/watch?v=1&source=email'})
    def test_both_zoom_confirmation_paths_use_approved_copy(self):
        results = []
        for ad_preview in (False, True):
            results.append(crm_appointments.preview(dict(self.lead, booking_ad_preview=ad_preview),
                                                    for_delivery=True))
        self.assertEqual(results[0], results[1])
        result = results[0]
        self.assertEqual(result['subject'], 'Black Mountain Technologies - Zoom call')
        for text in ('9:00 AM (Eastern time)',
                     'See you then,\n\nMichael MacKrell\nBlack Mountain Technologies\n',
                     'michael@blackmountaintechnologies.ca\n250-254-2377\nblackmountaintech.ca'):
            self.assertIn(text, result['body'])
        self.assertNotIn('On our call,', result['body'])
        self.assertNotIn('video', result['body'])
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



if __name__ == '__main__':
    unittest.main()
