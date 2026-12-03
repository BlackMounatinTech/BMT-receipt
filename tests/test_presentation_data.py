import base64,io,json,os,tempfile,unittest
from unittest.mock import patch
from PIL import Image
from pypdf import PdfReader
import crm_web,crm_store as store,crm_sales_call as sales,crm_presentation_data as data,crm_booked_research as research

def image_payload():
 b=io.BytesIO();Image.new('RGB',(1200,900),'#96caf3').save(b,'JPEG');return dict(image_base64=base64.b64encode(b.getvalue()).decode(),source_url='https://contractor.example/projects',caption='Completed concrete patio',service='Concrete patios')
class PresentationDataTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name});self.env.start();self.client=crm_web.app.test_client();self.client.get('/')
  with self.client.session_transaction() as s:self.headers={'X-CSRF-Token':s['csrf']}
  self.lid=sales.ryan_test_prospect()['lead_id']
 def tearDown(self):self.env.stop();self.tmp.cleanup()
 def test_photo_is_persistent_scoped_and_embedded_only_for_owner(self):
  a=data.add_photo(self.lid,image_payload());self.assertEqual(len(a['photos']),1);p=a['photos'][0]
  self.assertEqual(len(data.read(self.lid)['photos']),1)
  pdf=PdfReader(io.BytesIO(self.client.get(f'/api/leads/{self.lid}/sales-presentation?download=1').data));self.assertEqual(len(pdf.pages),5);self.assertTrue(pdf.pages[4].images)
  other=sales.test_prospect()['lead_id'];self.assertEqual(self.client.get(f'/api/leads/{other}/presentation-photos/{p["id"]}').status_code,404)
  self.assertFalse(data.read(other)['photos'])
  data.remove_photo(self.lid,p['id']);self.assertFalse(data.read(self.lid)['photos']);self.assertEqual(self.client.get(p['url']).status_code,404)
 def test_invalid_and_tiny_images_rejected_and_csrf_enforced(self):
  p=image_payload();p['image_base64']='not an image'
  with self.assertRaises(ValueError):data.add_photo(self.lid,p)
  p=image_payload();p['source_url']='javascript:alert(1)'
  with self.assertRaises(ValueError):data.add_photo(self.lid,p)
  self.assertEqual(self.client.post(f'/api/leads/{self.lid}/presentation-photos',json=image_payload()).status_code,403)
 def test_example_math_and_conflict(self):
  r=data.read(self.lid);settings=dict(r['settings'],job_low=8000,job_high=12000,basis='confirmed')
  data.save(self.lid,dict(revision=0,settings=settings))
  with store.connect() as c:c.execute('UPDATE crm_presentation_settings SET settings=? WHERE lead_id=?',(json.dumps(dict(settings,opportunities_high=8,close_percent=50)),self.lid))
  self.assertEqual(data.read(self.lid)['settings']['opportunities_high'],6)
  self.assertAlmostEqual(data.read(self.lid)['settings']['close_percent'],100/3)
  with self.assertRaises(store.Conflict):data.save(self.lid,dict(revision=0,settings=settings))
  saved=data.read(self.lid)['settings'];self.assertEqual((saved['job_low'],saved['job_high'],saved['basis']),(8000,12000,'confirmed'))
  for k,v in [('job_high',100),('close_percent',101),('close_percent',50),('opportunities_low',6.5)]:
   with self.assertRaises(ValueError):data.save(self.lid,dict(revision=1,settings=dict(settings,**{k:v})))
 def test_worker_photo_only_attaches_to_running_jobs_company(self):
  lid=store.add_lead('Booked contractor',phone='6025550100')
  with store.connect() as c:c.execute("UPDATE crm_leads SET status='Call booked',call_start_utc='2030-01-01T15:00:00+00:00' WHERE id=?",(lid,))
  research.request(lid);job=research.worker({'op':'claim'})['job'];p=dict(image_payload(),op='photo',job_id=job['id'],lead_id=self.lid)
  research.worker(p);self.assertEqual(len(data.read(lid)['photos']),1);self.assertFalse(data.read(self.lid)['photos'])
  research.worker(dict(op='fail',job_id=job['id'],reason='Test complete'))
  with self.assertRaises(ValueError):research.worker(p)

 def test_low_resolution_photo_cannot_replace_a_good_one(self):
  data.add_photo(self.lid,image_payload());before=data.read(self.lid)['photos'][0]['id']
  b=io.BytesIO();Image.new('RGB',(600,400),'white').save(b,'JPEG');p=dict(image_payload(),image_base64=base64.b64encode(b.getvalue()).decode())
  with self.assertRaisesRegex(ValueError,'high-resolution'):data.add_photo(self.lid,p)
  self.assertEqual(data.read(self.lid)['photos'][0]['id'],before)
 def test_panorama_retains_usable_resolution_after_processing(self):
  for size in ((3200,800),(800,3200),(2400,1600)):
   with self.subTest(size=size):
    raw=io.BytesIO();Image.new('RGB',size,'blue').save(raw,'JPEG')
    prepared=data.prepare_photo(dict(image_payload(),image_base64=base64.b64encode(raw.getvalue()).decode()))
    width,height=data.dimensions(prepared['image'])
    self.assertTrue(data.high_resolution(width,height));self.assertLessEqual(width*height,30000000);self.assertLessEqual(len(prepared['image']),3000000)
 def test_prospect_slide_overlays_the_company_service_location_and_phone(self):
  with store.connect() as c:c.execute("UPDATE crm_leads SET phone='6025550100' WHERE id=?",(self.lid,))
  data.add_photo(self.lid,image_payload());pdf=PdfReader(io.BytesIO(self.client.get(f'/api/leads/{self.lid}/sales-presentation?download=1').data));text=pdf.pages[4].extract_text()
  for value in ['Cedar Ridge Concrete','Have a project',"in mind? Let's talk.",'Concrete patios','Sacramento, California','602-555-0100']:self.assertIn(value,text)
  for value in ['250-254-2377','Campbell River','Black Mountain Dirt Works']:self.assertNotIn(value,text)
  self.assertIn('qualify enquiries through a short form',' '.join(pdf.pages[4].extract_text().split()))
  for price in ['MONTHLY MANAGEMENT','$3,000 USD','About $50 a day','6-8','3-4']:self.assertNotIn(price,pdf.pages[4].extract_text())
 def test_worker_replaces_only_its_company_photo_and_keeps_one_selected(self):
  lid=store.add_lead('Research contractor',phone='6025550100')
  with store.connect() as c:c.execute("UPDATE crm_leads SET status='Call booked',call_start_utc='2030-01-01T15:00:00+00:00' WHERE id=?",(lid,))
  old=data.add_photo(lid,image_payload())['photos'][0]['id'];data.add_photo(self.lid,image_payload());research.request(lid);job=research.worker({'op':'claim'})['job']
  b=io.BytesIO();Image.new('RGB',(1200,900),'green').save(b,'JPEG');p=dict(image_payload(),op='photo',job_id=job['id'],image_base64=base64.b64encode(b.getvalue()).decode(),service='Driveway grading')
  result=research.worker(p);photos=data.read(lid)['photos'];self.assertEqual(len(photos),1);self.assertEqual(photos[0]['id'],result['photo_id']);self.assertNotEqual(photos[0]['id'],old);self.assertTrue(photos[0]['creative_ready']);self.assertEqual(photos[0]['service'],'Driveway grading');self.assertEqual(len(data.read(self.lid)['photos']),1)

 def test_legacy_thumbnail_is_not_used_as_a_high_resolution_creative(self):
  pid=data.add_photo(self.lid,image_payload())['photos'][0]['id'];b=io.BytesIO();Image.new('RGB',(300,400),'gray').save(b,'JPEG')
  with store.connect() as c:c.execute('UPDATE crm_presentation_photos SET image=? WHERE id=?',(b.getvalue(),pid))
  self.assertFalse(data.read(self.lid)['photos'][0]['creative_ready'])
  pdf=PdfReader(io.BytesIO(self.client.get(f'/api/leads/{self.lid}/sales-presentation?download=1').data));self.assertFalse(pdf.pages[4].images);self.assertIn('No suitable high-resolution photo',pdf.pages[4].extract_text())
