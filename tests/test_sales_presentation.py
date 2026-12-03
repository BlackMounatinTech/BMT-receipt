import io,json,os,tempfile,unittest
from decimal import Decimal
from unittest.mock import patch
from pypdf import PdfReader
import crm_store as store,crm_web,crm_sales_call as sales
from crm_sales_presentation import SLIDE_COUNT,PROOF,PROJECT_SLIDES

class SalesPresentationTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name});self.env.start();self.client=crm_web.app.test_client()
 def tearDown(self):self.env.stop();self.tmp.cleanup()
 def test_base_deck_contains_actual_proof_without_biography_prices_or_private_identifiers(self):
  r=self.client.get('/api/sales-presentation?download=1');self.assertEqual(r.status_code,200);p=PdfReader(io.BytesIO(r.data));self.assertEqual(len(p.pages),SLIDE_COUNT)
  text=' '.join(' '.join(x.extract_text() for x in p.pages).split())
  for value in ['Actual Meta advertisements','189.54','20 conversations','August 19-31, 2026','9.48','Project creative','Seasonal creative']:
   self.assertIn(value,text)
  for value in ['Home Depot','shovel and a rake','Why I built Black Mountain Technologies','MONTHLY MANAGEMENT','$3,000 USD','$1,500 USD','464696935640358','Robert Eastwood','2.59 million','237','Quoted value by year','$25,000+']:
   self.assertNotIn(value,text)
  for name in ['Complete Courtenay backyard transformation','Tiered retaining wall and patio','Institute infrastructure upgrade','BEFORE / EXCAVATION','AFTER']:
   self.assertIn(name,text)
  self.assertEqual(text.count('Multi-five-figure job secured through Meta ads'),3)
  self.assertIn('three of dozens of jobs',text);self.assertNotIn('Lock block retaining wall',text)
  self.assertEqual(len(p.pages[0].images),2)
  for index,project in enumerate(PROJECT_SLIDES,1):
   self.assertIn(project['name'],p.pages[index].extract_text())
   self.assertIn(project['before_label'],p.pages[index].extract_text())
   self.assertIn('AFTER',p.pages[index].extract_text())
   self.assertEqual(len(p.pages[index].images),2)
  self.assertIn('Metrics apply to the Messenger example only',p.pages[0].extract_text())
  self.assertIn('Your work. The same advertising approach.',p.pages[4].extract_text())
  for index,page in enumerate(p.pages):self.assertIn(f'{index+1:02} / 05',page.extract_text())
  page=self.client.get('/');self.assertIn(b'After screen sharing: what we handle and the guarantee',page.data);self.assertIn(b'Open presentation webpage',page.data)
 def test_quoted_history_reconciles_and_revenue_is_not_inferred(self):
  self.assertEqual(sum(Decimal(r['total']) for r in PROOF['annual']),Decimal(PROOF['quoted_total']))
  self.assertEqual(sum(r['records'] for r in PROOF['annual']),PROOF['quote_records'])
  self.assertEqual(PROOF['quote_dates'],['2023-04-27','2026-11-05'])
  self.assertEqual(PROOF['ad_example']['qualified_count'],'unverified')
  from PIL import Image
  from crm_sales_presentation import ASSETS
  with Image.open(ASSETS/'bmdw-spring-ad-preview.png') as image:
   self.assertEqual(image.size,(636,654))  # Excerpt excludes the surrounding account dashboard.
 def test_selected_company_summary_uses_answers_not_private_call_notes(self):
  r=sales.ryan_test_prospect();lid=r['lead_id']
  sales.save(lid,{'revision':r['revision'],'data':r['data'],'answers':{'trade':'Concrete','ideal_jobs':'Stamped patios','capacity':'Two jobs per month','service_area':'Sacramento'}})
  with store.connect() as c:c.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',(lid,'Michael','PRIVATE INTERNAL OBJECTION NOTES',store.now()))
  result=self.client.get(f'/api/leads/{lid}/sales-presentation?download=1');self.assertEqual(result.status_code,200)
  pdf=PdfReader(io.BytesIO(result.data));self.assertEqual(len(pdf.pages),SLIDE_COUNT)
  text=pdf.pages[4].extract_text()
  for value in ['Cedar Ridge Concrete','Stamped patios','Sacramento','FICTIONAL']:self.assertIn(value,text)
  self.assertNotIn('PRIVATE INTERNAL OBJECTION',text)
 def test_green_questions_checkpoints_follow_ads_projects_and_prospect_example(self):
  from crm_sales_presentation import GREEN
  r=sales.ryan_test_prospect();expected=tuple(int(GREEN[i:i+2],16)/255 for i in (1,3,5))
  for route in ['/api/sales-presentation?download=1',f"/api/leads/{r['lead_id']}/sales-presentation?download=1"]:
   response=self.client.get(route);self.assertEqual(response.status_code,200)
   raw=response.data;response.close();pdf=PdfReader(io.BytesIO(raw));self.assertEqual(len(pdf.pages),SLIDE_COUNT)
   for index,page in enumerate(pdf.pages):
    question_spans=[];fill=None
    def operand(operator,args,cm,tm):
     nonlocal fill
     if operator==b'rg':fill=tuple(float(x) for x in args)
    def text(value,cm,tm,font,size):
     if value.strip() in ('Questions','Do you have any questions about that?'):
      question_spans.append((value.strip(),fill,float(cm[4])+float(tm[4]),720-float(cm[5])-float(tm[5])))
    page.extract_text(visitor_operand_before=operand,visitor_text=text)
    if index in (0,3,4):
     self.assertEqual([value[0] for value in question_spans],['Questions','Do you have any questions about that?'])
     for _,color,x,y in question_spans:
      self.assertTrue(all(abs(a-b)<0.00001 for a,b in zip(color,expected)));self.assertGreaterEqual(x,64);self.assertGreater(y,640);self.assertLess(y,680)
    else:self.assertEqual(question_spans,[])
 def test_cold_lead_cannot_be_used_for_company_deck(self):
  lid=store.add_lead('Cold company',phone='5555550100');self.assertEqual(self.client.get(f'/api/leads/{lid}/sales-presentation?download=1').status_code,400)
 def test_long_answers_do_not_add_slides(self):
  r=sales.ryan_test_prospect();sales.save(r['lead_id'],{'revision':r['revision'],'data':r['data'],'answers':{'trade':'Concrete','ideal_jobs':'Long project description '*150,'capacity':'Four projects monthly'}})
  response=self.client.get(f"/api/leads/{r['lead_id']}/sales-presentation?download=1")
  pdf=PdfReader(io.BytesIO(response.data));self.assertEqual(len(pdf.pages),SLIDE_COUNT);self.assertIn('Confirm the agreed scope',pdf.pages[4].extract_text())
