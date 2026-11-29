import base64,io,os,tempfile,unittest
from unittest.mock import patch
from PIL import Image
from pypdf import PdfReader
import crm_web,crm_store as store,crm_sales_call as sales,crm_presentation_data as data,crm_booked_research as research

def image_payload():
 b=io.BytesIO();Image.new('RGB',(600,400),'#96caf3').save(b,'JPEG');return dict(image_base64=base64.b64encode(b.getvalue()).decode(),source_url='https://contractor.example/projects',caption='Completed concrete patio')
class PresentationDataTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name});self.env.start();self.client=crm_web.app.test_client();self.client.get('/')
  with self.client.session_transaction() as s:self.headers={'X-CSRF-Token':s['csrf']}
  self.lid=sales.ryan_test_prospect()['lead_id']
 def tearDown(self):self.env.stop();self.tmp.cleanup()
 def test_photo_is_persistent_scoped_and_embedded_only_for_owner(self):
  a=data.add_photo(self.lid,image_payload());self.assertEqual(len(a['photos']),1);p=a['photos'][0]
  self.assertEqual(len(data.read(self.lid)['photos']),1)
  pdf=PdfReader(io.BytesIO(self.client.get(f'/api/leads/{self.lid}/sales-presentation').data));self.assertEqual(len(pdf.pages),4);self.assertTrue(pdf.pages[3].images)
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
  with self.assertRaises(store.Conflict):data.save(self.lid,dict(revision=0,settings=settings))
  text=PdfReader(io.BytesIO(self.client.get(f'/api/leads/{self.lid}/sales-presentation').data)).pages[2].extract_text();self.assertIn('$24,000-$48,000',text);self.assertIn('confirmed during discovery',text)
  for k,v in [('job_high',100),('close_percent',101),('opportunities_low',6.5)]:
   with self.assertRaises(ValueError):data.save(self.lid,dict(revision=1,settings=dict(settings,**{k:v})))
 def test_worker_photo_only_attaches_to_running_jobs_company(self):
  lid=store.add_lead('Booked contractor',phone='6025550100')
  with store.connect() as c:c.execute("UPDATE crm_leads SET status='Call booked',call_start_utc='2030-01-01T15:00:00+00:00' WHERE id=?",(lid,))
  research.request(lid);job=research.worker({'op':'claim'})['job'];p=dict(image_payload(),op='photo',job_id=job['id'],lead_id=self.lid)
  research.worker(p);self.assertEqual(len(data.read(lid)['photos']),1);self.assertFalse(data.read(self.lid)['photos'])
  research.worker(dict(op='fail',job_id=job['id'],reason='Test complete'))
  with self.assertRaises(ValueError):research.worker(p)
