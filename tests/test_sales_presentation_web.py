"""The presentation webpage is read-only and shares no private call notes."""
import os
import tempfile
import unittest
from unittest.mock import patch

import crm_sales_call as sales
import crm_store as store
import crm_web


class SalesPresentationWebTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'BMT_DATA_DIR': self.tmp.name})
        self.env.start()
        self.client = crm_web.app.test_client()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_base_presentation_is_html_with_optional_pdf(self):
        response = self.client.get('/sales-presentation')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'text/html')
        self.assertIn(b'Black Mountain', response.data)
        self.assertIn(b'/api/sales-presentation?download=1', response.data)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')

    def test_old_open_links_redirect_to_webpage_and_pdf_requires_explicit_download(self):
        record = sales.ryan_test_prospect()
        lid = record['lead_id']
        before = sales.read(lid)
        for old, page in (('/api/sales-presentation', '/sales-presentation'),
                          (f'/api/leads/{lid}/sales-presentation', f'/sales-presentation/{lid}')):
            with self.subTest(route=old):
                opened = self.client.get(old)
                self.assertEqual(opened.status_code, 302)
                self.assertEqual(opened.headers['Location'], page)
                self.assertEqual(self.client.get(old, follow_redirects=True).mimetype, 'text/html')
                downloaded = self.client.get(old + '?download=1')
                self.assertEqual(downloaded.status_code, 200)
                self.assertEqual(downloaded.mimetype, 'application/pdf')
                self.assertTrue(downloaded.headers['Content-Disposition'].startswith('attachment;'))
                downloaded.close()
        after = sales.read(lid)
        for key in ('revision', 'answers', 'coaching', 'meetings', 'data'):
            self.assertEqual(before[key], after[key], key)
        cold = store.add_lead('Unbooked contractor', phone='5555550100')
        self.assertEqual(self.client.get(f'/api/leads/{cold}/sales-presentation').status_code, 400)
        self.assertEqual(self.client.get('/api/leads/999999/sales-presentation').status_code, 404)

    def test_company_page_does_not_save_a_meeting_or_show_internal_notes(self):
        record = sales.ryan_test_prospect()
        lid = record['lead_id']
        sales.save(lid, {'revision': record['revision'], 'data': record['data'],
                         'answers': {'ideal_jobs': 'Stamped patios', 'service_area': 'Sacramento',
                                     'concerns': 'PRIVATE DISCOVERY NOTES'},
                         'coaching': {'opening': {'notes': 'PRIVATE COACHING NOTES'}}})
        with store.connect() as connection:
            connection.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',
                               (lid, 'Michael', 'PRIVATE INTERNAL CALL HISTORY', store.now()))
        before = sales.read(lid)
        response = self.client.get(f'/sales-presentation/{lid}')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'text/html')
        self.assertIn(b'Cedar Ridge Concrete', response.data)
        self.assertIn(f'/api/leads/{lid}/sales-presentation?download=1'.encode(), response.data)
        for secret in (b'PRIVATE DISCOVERY NOTES', b'PRIVATE COACHING NOTES', b'PRIVATE INTERNAL CALL HISTORY'):
            self.assertNotIn(secret, response.data)
        after = sales.read(lid)
        for key in ('revision', 'answers', 'coaching', 'meetings', 'data'):
            self.assertEqual(before[key], after[key], key)

    def test_only_eligible_company_pages_are_available(self):
        lid = store.add_lead('Cold contractor', phone='5555550100')
        self.assertEqual(self.client.get(f'/sales-presentation/{lid}').status_code, 400)
        self.assertEqual(self.client.get('/sales-presentation/999999').status_code, 404)

    def test_asset_endpoint_serves_curated_images_and_rejects_internal_files(self):
        from crm_sales_presentation import WEB_ASSETS
        self.assertTrue(WEB_ASSETS)
        for filename in WEB_ASSETS:
            with self.subTest(filename=filename):
                response = self.client.get('/sales-presentation/assets/' + filename)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.mimetype.startswith('image/'))
                response.close()
        for filename in ('bmdw-sales-proof-evidence.json', 'bmdw-story-evidence.json',
                         'BMT Advertising Sales Presentation.pdf', '../crm_web.py',
                         '%2e%2e%2fcrm_web.py', 'not-an-asset.jpg'):
            with self.subTest(filename=filename):
                self.assertEqual(self.client.get('/sales-presentation/assets/' + filename).status_code, 404)


if __name__ == '__main__':
    unittest.main()
