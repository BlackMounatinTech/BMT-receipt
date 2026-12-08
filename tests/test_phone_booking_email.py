import io
import json
import os
import re
import tempfile
import unittest
from email import policy
from email.parser import BytesParser
from unittest.mock import patch

from PIL import Image

import crm_phone_email as phone_email
import crm_presentation_data as presentation
import crm_sales_call
import crm_store as store
from tools.email_sender import _build_email_message


class PhoneBookingEmailTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, {'BMT_DATA_DIR': temp.name})
        env.start()
        self.addCleanup(env.stop)
        self.lid = store.add_lead('Royal Patio DFW', contact='John Doe', phone='2145550111',
                                  email='john@example.com', location='Dallas, TX')
        self.other = store.add_lead('Another company', phone='2145550110')
        self.lead = dict(id=self.lid, contact='John Doe', company='Royal Patio DFW',
                         booking_phone='4695550100', phone='2145550111', location='Dallas, TX',
                         email='john@example.com')
        self.stamp = 'Friday, December 11, 2026 at 9:00 AM (Central time)'

    def photo(self, con, lead_id, service):
        out = io.BytesIO()
        Image.new('RGB', (1200, 900), 'blue').save(out, 'JPEG')
        return presentation.insert_photo(con, lead_id, dict(service=service, image=out.getvalue(),
                     source_url='https://example.com/portfolio', caption='Saved project'))

    def test_preview_and_delivery_use_saved_owner_image_and_public_facts(self):
        with store.connect() as con:
            crm_sales_call.schema(con)
            con.execute('INSERT INTO crm_sales_call_facts VALUES(?,?,?,?,?,?)',
                        (self.lid, json.dumps(dict(services='Stamped concrete, pergolas', service_areas='Dallas',
                                                  sources='private research note')), 1, store.now(),
                         json.dumps(dict(ideal_jobs='Driveways; the owner has private objections')), '{}'))
            photo_id = self.photo(con, self.lid, 'Patio covers')
            other_photo = self.photo(con, self.other, 'Driveways')
            self.lead.update(booking_project='larger patio cover projects', booking_area='Plano')
            preview = phone_email.phone_message(self.lead, self.stamp, con=con)
            delivery = phone_email.phone_message(self.lead, self.stamp, con=con, for_delivery=True)
        self.assertNotIn('inline_images', preview)
        self.assertIn(photo_id, preview['html'])
        self.assertNotIn(other_photo, preview['html'])
        self.assertIn('patio cover in Plano', delivery['body'])
        self.assertIn('Thinking about covering your patio?', delivery['body'])
        self.assertIn('(469) 555-0100', delivery['body'])
        self.assertIn(self.stamp, delivery['body'])
        for element in ('CA$1,520.11', '27 quotes totaling CA$388,917.18', 'March 22 through May 20, 2026',
                        '2,500 door hangers', 'Winters on Vancouver Island', 'Black Mountain Technologies'):
            self.assertIn(element, delivery['body'])
            self.assertIn(element, delivery['html'])
        for removed in ('CA$189.54', '#results', 'Messenger conversations', 'nearly a million', '<strong>', '<b>'):
            self.assertNotIn(removed, delivery['body'] + delivery['html'])
        for link in (phone_email.DIRT_WORKS_SITE, phone_email.SITE):
            self.assertIn(link, delivery['html'])
            self.assertIn(link, delivery['body'])
        self.assertNotIn('private', delivery['body'])
        self.assertNotIn('/api/', delivery['html'])
        self.assertNotIn('src="/', delivery['html'])
        self.assertNotIn('Zoom', delivery['body'])
        msg = _build_email_message('michael@example.com', delivery['to'], delivery['subject'], delivery['body'],
                                   body_html=delivery['html'], inline_images=delivery['inline_images'])
        parsed = BytesParser(policy=policy.default).parsebytes(msg.as_bytes())
        html = parsed.get_body(preferencelist=('html',)).get_content()
        inline = [p for p in parsed.walk() if p.get_content_type() == 'image/jpeg']
        self.assertEqual(len(inline), 2)
        self.assertEqual({p['Content-ID'][1:-1] for p in inline}, set(re.findall(r'src="cid:([^"]+)"', html)))
        self.assertTrue(all(p.get_content_disposition() == 'inline' for p in inline))
        self.assertIn(phone_email.PROOF, parsed.get_body(preferencelist=('plain',)).get_content())

    def test_booking_uses_the_checked_image_even_after_more_research(self):
        with store.connect() as con:
            chosen = self.photo(con, self.lid, 'Concrete walkways')
            con.execute('UPDATE crm_presentation_photos SET active=0 WHERE id=?', (chosen,))
            newer = self.photo(con, self.lid, 'Walkways')
            self.lead.update(booking_photo_id=chosen, booking_project='Concrete walkways')
            message = phone_email.booking_message(self.lead, self.stamp, con=con, for_delivery=True)
            self.assertIn('project-'+chosen, message['html'])
            self.assertNotIn('project-'+newer, message['html'])
            self.lead['booking_photo_id'] = ''
            without = phone_email.booking_message(self.lead, self.stamp, con=con, for_delivery=True)
            self.assertEqual([item[1] for item in without['inline_images']], ['dirt-works-ad.jpg'])

    def test_missing_or_unrelated_photos_still_deliver_concept(self):
        with store.connect() as con:
            foreign_id = self.photo(con, self.other, 'Patios')
            self.photo(con, self.lid, 'Excavation')
            self.lead['booking_project'] = 'patios'
            result = phone_email.phone_message(self.lead, self.stamp, con=con, for_delivery=True)
        self.assertIn('patios. We’re based in Dallas, TX', result['body'])
        self.assertNotIn(foreign_id, result['html'])
        self.assertEqual(len(result['inline_images']), 1)
        self.assertNotIn('project.jpg', str([i[1] for i in result['inline_images']]))
        self.assertIn('Planning a new patio?', result['body'])

    def test_material_alone_does_not_match_and_long_booking_fields_survive(self):
        self.assertFalse(phone_email.same_project('Cedar fences', 'Cedar patio covers'))
        self.assertFalse(phone_email.same_project('custom cedar staircases', 'custom cedar cabinets'))
        project = ('Complete custom advertising display installation for retail stores '
                   'and light industrial warehouses with large outdoor loading docks')
        area = ('Plano, Allen, Richardson, Frisco, McKinney, Fairview, Wylie, Murphy, '
                'and surrounding communities in the North Dallas area')
        self.lead.update(booking_project=project, booking_area=area)
        message = phone_email.phone_message(self.lead, self.stamp)
        self.assertIn(project.lower(), message['body'])
        self.assertIn(area, message['body'])

    def test_reminder_is_standalone_and_light(self):
        result = phone_email.phone_message(self.lead, self.stamp, 'reminder', for_delivery=True)
        self.assertEqual(result['inline_images'], [])
        self.assertNotIn('CA$', result['body'])
        self.assertIn(self.stamp, result['body'])
        self.assertIn('(469) 555-0100', result['body'])
        self.assertNotIn('9:00 AM', result['body'].split('Hey John,')[0])


if __name__ == '__main__':
    unittest.main()
