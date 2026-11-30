import io,os,tempfile,unittest
from unittest.mock import patch
from pypdf import PdfReader
import crm_store as store,crm_web,crm_sales_call as sales

class SalesPresentationTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name});self.env.start();self.client=crm_web.app.test_client()
 def tearDown(self):self.env.stop();self.tmp.cleanup()
 def test_base_deck_contains_real_results_without_private_identifiers(self):
  r=self.client.get('/api/sales-presentation');self.assertEqual(r.status_code,200);p=PdfReader(io.BytesIO(r.data));self.assertEqual(len(p.pages),8)
  text=' '.join(' '.join(x.extract_text() for x in p.pages).split())
  for v in ['189.54','20','messaging conversations','The ad. The spend. The response.']:self.assertIn(v,text)
  self.assertIn('Your work. The same advertising approach.',p.pages[5].extract_text());self.assertIn('Potential gross revenue',p.pages[6].extract_text());self.assertIn('$15,000-$30,000 USD',p.pages[6].extract_text())
  for price in ['MONTHLY MANAGEMENT','$3,000 USD','About $50 a day','6-8','3-4']:self.assertNotIn(price,p.pages[6].extract_text())
  for value in ['Michael MacKrell','Vancouver Island','Three and a half years ago','Home Depot','shovel and a rake']:self.assertIn(value,p.pages[0].extract_text())
  self.assertTrue(p.pages[0].images);self.assertEqual(len(p.pages[1].images),4)
  for value in ['Why I built Black Mountain Technologies','advertising arm','three or four months','4 a.m.','dump trucks']:self.assertIn(value,p.pages[2].extract_text())
  self.assertIn('Great work. More of the right enquiries.',p.pages[3].extract_text())
  proof=' '.join(p.pages[4].extract_text().split())
  for value in ['Have you set a budget','scope or measurements','Not every conversation is a qualified lead','number that qualified has not been verified']:self.assertIn(value,proof)
  for value in ['10-15%','2-3 qualified leads']:self.assertNotIn(value,proof)
  closing=' '.join(p.pages[6].extract_text().split())
  for value in ['$30/day','$50/day','Actual spend may be lower','lead quality and cost justify it','bids, ad quality and response likelihood']:self.assertIn(value,closing)
  for value in ['FIRST 30 DAYS FROM LAUNCH','$1,500 USD in ad spend','management fee is separate','refund the management fees paid','Ad spend is not refundable']:self.assertIn(value,closing)
  self.assertIn('Google Business Profile',p.pages[0].extract_text());self.assertNotIn('Four years ago',text)
  for value in ['BEFORE','AFTER','Two views of the same project','November 10, 2026']:self.assertIn(value,p.pages[1].extract_text())
  for index,page in enumerate(p.pages):self.assertIn(f'{index+1:02} / 08',page.extract_text())
  reassurance=' '.join(p.pages[7].extract_text().split())
  for value in ["You don't need to worry",'We handle the advertising.','You quote and do the work.','commitment, not a ceiling','first 30 days from launch','Ad spend is not refundable']:self.assertIn(value,reassurance)
  page=self.client.get('/');self.assertIn(b'Read aloud on the final slide',page.data);self.assertIn(b'Open 8-slide presentation',page.data)
  self.assertNotIn('464696935640358',text);self.assertNotIn('Robert Eastwood',text)
 def test_selected_company_summary_uses_answers_not_private_call_notes(self):
  r=sales.ryan_test_prospect();lid=r['lead_id']
  sales.save(lid,{'revision':r['revision'],'data':r['data'],'answers':{'trade':'Concrete','ideal_jobs':'Stamped patios','capacity':'Two jobs per month','service_area':'Sacramento'}})
  with store.connect() as c:c.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',(lid,'Michael','PRIVATE INTERNAL OBJECTION NOTES',store.now()))
  result=self.client.get(f'/api/leads/{lid}/sales-presentation');self.assertEqual(result.status_code,200)
  pdf=PdfReader(io.BytesIO(result.data));self.assertEqual(len(pdf.pages),8)
  text=pdf.pages[5].extract_text()
  for value in ['Cedar Ridge Concrete','Stamped patios','Sacramento','FICTIONAL']:self.assertIn(value,text)
  self.assertNotIn('PRIVATE INTERNAL OBJECTION',text)
 def test_questions_checkpoints_are_green_at_the_bottom_of_only_slides_three_five_and_eight(self):
  from crm_sales_presentation import GREEN
  r=sales.ryan_test_prospect()
  expected=tuple(int(GREEN[i:i+2],16)/255 for i in (1,3,5))
  for route in ['/api/sales-presentation',f"/api/leads/{r['lead_id']}/sales-presentation"]:
   response=self.client.get(route);self.assertEqual(response.status_code,200)
   raw=response.data;response.close();pdf=PdfReader(io.BytesIO(raw));self.assertEqual(len(pdf.pages),8)
   for index,page in enumerate(pdf.pages):
    question_spans=[];fill=None
    def operand(operator,args,cm,tm):
     nonlocal fill
     if operator==b'rg':fill=tuple(float(x) for x in args)
    def text(value,cm,tm,font,size):
     if value.strip() in ('Questions','Do you have any questions about that?'):
      question_spans.append((value.strip(),fill,float(cm[4])+float(tm[4]),720-float(cm[5])-float(tm[5])))
    page.extract_text(visitor_operand_before=operand,visitor_text=text)
    if index in (2,4,7):
     self.assertEqual([value[0] for value in question_spans],['Questions','Do you have any questions about that?'])
     for _,color,x,y in question_spans:
      self.assertTrue(all(abs(a-b)<0.00001 for a,b in zip(color,expected)))
      self.assertGreaterEqual(x,64);self.assertGreater(y,640);self.assertLess(y,680)
    else:self.assertEqual(question_spans,[])
 def test_cold_lead_cannot_be_used_for_company_deck(self):
  lid=store.add_lead('Cold company',phone='5555550100');self.assertEqual(self.client.get(f'/api/leads/{lid}/sales-presentation').status_code,400)

 def test_long_answers_do_not_add_slides(self):
  r=sales.ryan_test_prospect();sales.save(r['lead_id'],{'revision':r['revision'],'data':r['data'],'answers':{'trade':'Concrete','ideal_jobs':'Long project description '*150,'capacity':'Four projects monthly'}})
  response=self.client.get(f"/api/leads/{r['lead_id']}/sales-presentation")
  pdf=PdfReader(io.BytesIO(response.data));self.assertEqual(len(pdf.pages),8)
  self.assertIn('Confirm the agreed scope',pdf.pages[5].extract_text())
