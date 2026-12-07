"""The presentation webpage is read-only and shares no private call notes."""
import os
import json
import re
import tempfile
import unittest
from decimal import Decimal
from html.parser import HTMLParser
from unittest.mock import patch

import crm_sales_call as sales
import crm_store as store
import crm_web


class PresentationMarkup(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.text = []
        self.elements = []
        self.in_main = False
        self.sections = []
        self.videos = []
        self.video = None
        self.scenarios = []
        self.scenario = None
        self.scripts = {}
        self.script_id = None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.elements.append((tag, attrs))
        if tag == 'article' and 'close-scenario' in attrs.get('class', '').split():
            self.scenario = {'elements': [], 'text': []}
            self.scenarios.append(self.scenario)
        if self.scenario is not None:
            self.scenario['elements'].append((tag, attrs))
        if tag == 'script' and attrs.get('id'):
            self.script_id = attrs['id']
            self.scripts[self.script_id] = ''
        if tag == 'main':
            self.in_main = True
        if self.in_main and tag == 'section':
            self.sections.append(attrs.get('id'))
        if tag == 'video':
            self.video = {'attrs': attrs, 'sources': []}
            self.videos.append(self.video)
        if tag == 'source' and self.video is not None:
            self.video['sources'].append(attrs)

    def handle_endtag(self, tag):
        if tag == 'main':
            self.in_main = False
        if tag == 'video':
            self.video = None
        if tag == 'article':
            self.scenario = None
        if tag == 'script':
            self.script_id = None

    def handle_data(self, data):
        if data.strip():
            self.text.append(data.strip())
            if self.scenario is not None:
                self.scenario['text'].append(data.strip())
        if self.script_id is not None:
            self.scripts[self.script_id] += data

    @property
    def visible_text(self):
        return ' '.join(' '.join(self.text).split())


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

    def test_asset_endpoint_serves_curated_media_and_rejects_internal_files(self):
        from crm_sales_presentation import WEB_ASSETS
        self.assertTrue(WEB_ASSETS)
        for filename in WEB_ASSETS:
            with self.subTest(filename=filename):
                response = self.client.get('/sales-presentation/assets/' + filename)
                self.assertEqual(response.status_code, 200)
                if filename.endswith('.mp4'):
                    self.assertEqual(response.mimetype, 'video/mp4')
                else:
                    self.assertTrue(response.mimetype.startswith('image/'))
                response.close()
        for filename in ('bmdw-sales-proof-evidence.json', 'bmdw-story-evidence.json',
                         'BMT Advertising Sales Presentation.pdf', '../crm_web.py',
                         '%2e%2e%2fcrm_web.py', 'not-an-asset.jpg'):
            with self.subTest(filename=filename):
                self.assertEqual(self.client.get('/sales-presentation/assets/' + filename).status_code, 404)

    def test_call_presentation_starts_with_one_campaign_result_without_marketing_fluff(self):
        response = self.client.get('/sales-presentation')
        self.assertEqual(response.status_code, 200)
        page = PresentationMarkup(response.get_data(as_text=True))
        text = page.visible_text
        self.assertEqual(page.sections[0], 'results')
        self.assertIn('Ads that start the conversation.', text)
        for phrase in ('Real projects. Real advertising.', 'Good work.',
                       'Seen by the right people.', 'Different campaigns.',
                       'Website traffic', 'A closer look at the data'):
            self.assertNotIn(phrase.lower(), text.lower())
        self.assertFalse(any('hero' in attrs.get('class', '').split()
                             for _, attrs in page.elements))
        for metric in ('$189.54', '$9.48', '14,510', '101'):
            self.assertEqual(sum(metric == item for item in page.text), 1, metric)
        self.assertEqual(sum(item == '20' for item in page.text), 1)
        self.assertFalse(re.search(r'\b3\s*[–-]\s*5\s+(?:jobs|sales)\b', text))
        self.assertFalse(re.search(r'\bthree\s+to\s+five\s+(?:jobs|sales)\b', text, re.I))

    def test_institute_shows_the_two_selected_block_work_photos_in_order(self):
        from crm_sales_presentation import INSTITUTE_PHOTOS
        response = self.client.get('/sales-presentation')
        html = response.get_data(as_text=True)
        institute = html[html.index('id="institute"'):html.index('id="courtenay"')]
        page = PresentationMarkup(institute)
        self.assertFalse(page.videos)
        images = [attrs for tag, attrs in page.elements if tag == 'img']
        enlarge = [attrs for tag, attrs in page.elements if tag == 'a' and 'href' in attrs]
        self.assertEqual(len(images), 2)
        self.assertEqual(len(enlarge), 2)
        self.assertEqual([image['src'].rsplit('/', 1)[-1] for image in images],
                         ['bmdw-institute-block-lift.jpg', 'bmdw-institute-wall-progress.jpg'])
        self.assertNotIn('bmdw-institute-trench-work.jpg', institute)
        expected = {'/sales-presentation/assets/' + photo['file'] for photo in INSTITUTE_PHOTOS}
        self.assertEqual({image['src'] for image in images}, expected)
        self.assertEqual({button['href'] for button in enlarge}, expected)
        self.assertNotIn('BEFORE', page.visible_text)
        self.assertNotIn('AFTER', page.visible_text)
        for photo, image in zip(INSTITUTE_PHOTOS, images):
            self.assertTrue(image['alt'])
            self.assertIn('retaining', page.visible_text)
            self.assertEqual(int(image['width']), photo['width'])
            self.assertEqual(int(image['height']), photo['height'])
            media = self.client.get(image['src'])
            self.assertEqual(media.status_code, 200)
            self.assertEqual(media.mimetype, 'image/jpeg')
            media.close()

    def test_quote_results_show_the_correct_two_year_value_without_calling_it_revenue(self):
        from crm_sales_presentation import PROOF
        annual = [row for row in PROOF['annual'] if row['year'] in (2025, 2026)]
        self.assertEqual(sum(Decimal(row['total']) for row in annual), Decimal('1662724.46'))
        self.assertEqual(sum(row['records'] for row in annual), 131)
        response = self.client.get('/sales-presentation')
        page = PresentationMarkup(response.get_data(as_text=True))
        text = page.visible_text
        self.assertEqual(page.sections, ['results', 'projects', 'your-campaign', 'numbers'])
        self.assertIn('sent 131 quotes worth $1,662,724 CAD', text)
        self.assertIn('from January 2025 through November 5, 2026', text)
        self.assertIn('three multi-five-figure jobs', text)

    def test_campaign_compares_gross_jobs_to_both_costs_in_each_period(self):
        page = PresentationMarkup(self.client.get('/sales-presentation').get_data(as_text=True))
        ids = {attrs['id']: attrs for _, attrs in page.elements if 'id' in attrs}
        for marker in ('job-range', 'gross-range', 'launch-ad', 'launch-all',
                       'later-ad', 'later-all', 'later-cost', 'later-ad-budget', 'contribution'):
            self.assertIn(marker, ids)
        self.assertIn('hidden', ids['numbers-detail'])
        self.assertNotIn('hidden', ids['numbers-blank'])
        self.assertEqual([attrs['value'] for tag, attrs in page.elements if tag == 'option'],
                         [str(count) for count in range(7)])
        for term in ('What a win is worth.', 'First 30 days', 'Later 30-day period',
                     'Gross job value ÷ ad spend', 'Gross job value ÷ total cost', '$4,500',
                     'before job costs, overhead and taxes', 'Actual sales depend on your team closing'):
            self.assertIn(term, page.visible_text)

    def test_campaign_uses_current_context_and_does_not_restore_legacy_example_numbers(self):
        import crm_presentation_data as presentation_data
        record = sales.ryan_test_prospect()
        lid = record['lead_id']
        legacy = presentation_data.read(lid)
        presentation_data.save(lid, {
            'revision': legacy['revision'],
            'settings': {**legacy['settings'], 'job_low': 987654, 'job_high': 998877,
                         'basis': 'confirmed'},
        })
        before = presentation_data.read(lid)
        response = self.client.get(f'/sales-presentation/{lid}')
        self.assertEqual(response.status_code, 200)
        page = PresentationMarkup(response.get_data(as_text=True))
        context = json.loads(page.scripts['campaign-context'])
        self.assertEqual(context['leadId'], lid)
        self.assertEqual(context['job_value'], '')
        self.assertNotIn('settings', context)
        self.assertNotIn('job_low', context)
        self.assertNotIn('job_high', context)
        self.assertIn('Add a typical job value in the worksheet', page.visible_text)
        self.assertNotIn('987654', response.get_data(as_text=True))
        self.assertNotIn('998877', response.get_data(as_text=True))
        self.assertEqual(presentation_data.read(lid), before, 'Viewing cards must not mutate saved legacy data')

    def test_prospect_ad_uses_only_its_own_saved_photo_endpoint(self):
        from crm_sales_presentation import web_presentation
        own = {'creative_ready': True, 'url': '/api/leads/1931/presentation-photos/' + 'b' * 32,
               'caption': 'Their graded driveway', 'service': 'Driveway grading'}
        foreign = {'creative_ready': True, 'url': '/api/leads/1932/presentation-photos/' + 'a' * 32}
        bmdw = {'creative_ready': True, 'url': '/sales-presentation/assets/bmdw-messenger-creative.png'}
        record = {'company': 'Their Grading Co.', 'data': {}}
        with patch('crm_presentation_data.eligible', return_value=record), patch('crm_presentation_data.read', return_value={'photos': [bmdw, foreign, own]}):
            self.assertEqual(web_presentation(1931)['photo'], own)
        with patch('crm_presentation_data.eligible', return_value=record), patch('crm_presentation_data.read', return_value={'photos': [bmdw, foreign]}):
            self.assertIsNone(web_presentation(1931)['photo'])

    def test_monthly_guarantee_matches_all_five_qualification_pillars(self):
        page = PresentationMarkup(self.client.get('/sales-presentation').get_data(as_text=True))
        text = page.visible_text
        for phrase in ('every active, funded 30-day period', 'service area', 'wants a project you offer',
                       'unique new homeowner or authorized decision-maker', 'Their budget and timing',
                       'refund any management fee paid for that period', 'waive any unpaid balance',
                       'within 10 business days after it ends', 'Your team quotes and closes the work.'):
            self.assertIn(phrase, text)

    def test_phone_and_only_explicit_saved_scenario_fields_are_embedded(self):
        from crm_sales_presentation import web_presentation
        record = {'company':'Their Company','phone':'19845550102','answers':{
            'job_low':'8000','job_high':'20000','job_count':'2','job_contribution':'3000',
            'renewal_budget':'1050','concerns':'private comment','project_value':'private free text'}}
        with patch('crm_presentation_data.eligible',return_value=record), patch('crm_presentation_data.read',return_value={'photos':[]}):
            result = web_presentation(23)
        self.assertEqual(result['phone'], '(984) 555-0102')
        context = result['campaign_context']
        self.assertEqual((context['low'],context['high'],context['count'],context['adSpend'],context['contribution']),
                         ('8000','20000','2','1050','3000'))
        self.assertNotIn('private',json.dumps(context))

    def test_responsive_approved_layout_is_served(self):
        page = PresentationMarkup(self.client.get('/sales-presentation').get_data(as_text=True))
        stylesheet = next(attrs['href'] for tag,attrs in page.elements if tag == 'link' and attrs.get('rel') == 'stylesheet')
        res = self.client.get(stylesheet)
        self.assertEqual(res.status_code,200)
        css = res.get_data(as_text=True)
        res.close()
        for selector in ('.proof-layout', '.campaign-layout', '.cost-grid', '.illustration', '.pair'):
            self.assertIn(selector, css)
        self.assertIn('@media (max-width: 720px)', css)
        self.assertIn('grid-template-columns: 1fr', css)


if __name__ == '__main__':
    unittest.main()
