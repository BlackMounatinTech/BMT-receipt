"""Four-slide, website-themed sales PDF with prospect-owned photos and explicit examples."""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
import re
from pypdf import PdfReader,PdfWriter
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
ASSETS=Path(__file__).with_name('sales_assets')
BASE=ASSETS/'BMT Advertising Sales Presentation.pdf'
W,H=1280,720
INK='#20242A';MUTED='#69727B';BLUE='#478FC8';PALE='#F5F8FA';LIGHT='#ACD8FB';LINE='#E9EFF3'
class Slide:
 def __init__(self,n,practice=False):
  self.out=BytesIO();self.c=canvas.Canvas(self.out,pagesize=(W,H));self.c.setFillColor(HexColor('#FFFFFF'));self.c.rect(0,0,W,H,fill=1,stroke=0)
  self.t('BLACK MOUNTAIN TECHNOLOGIES',64,32,920,12,MUTED,True)
  if practice:self.t('FICTIONAL PRACTICE SCENARIO',930,33,290,11,MUTED)
  self.t('blackmountaintech.ca',64,686,900,12,MUTED);self.t(f'{n:02} / 04',1154,686,75,12,MUTED)
 def t(self,text,x,y,w,size=21,color=INK,bold=False,max_h=700):
  text=str(text);p=Paragraph(escape(text).replace('\n','<br/>'),ParagraphStyle('p',fontName='Helvetica-Bold' if bold else 'Helvetica',fontSize=size,leading=size*1.28,textColor=HexColor(color)))
  _,h=p.wrap(w,700)
  while h>max_h and size>11:
   size-=1;p=Paragraph(escape(text).replace('\n','<br/>'),ParagraphStyle('p',fontName='Helvetica-Bold' if bold else 'Helvetica',fontSize=size,leading=size*1.25,textColor=HexColor(color)));_,h=p.wrap(w,700)
  p.drawOn(self.c,x,H-y-h)
 def box(self,x,y,w,h,color=PALE,r=8):
  self.c.setFillColor(HexColor(color));self.c.roundRect(x,H-y-h,w,h,r,fill=1,stroke=0)
 def line(self,x,y,x2,y2,color=LINE,width=1):
  self.c.setStrokeColor(HexColor(color));self.c.setLineWidth(width);self.c.line(x,H-y,x2,H-y2)
 def image(self,source,x,y,w,h,cover=False):
  image=ImageReader(source);iw,ih=image.getSize();scale=(max if cover else min)(w/iw,h/ih);dw,dh=iw*scale,ih*scale
  self.c.saveState();p=self.c.beginPath();p.rect(x,H-y-h,w,h);self.c.clipPath(p,stroke=0,fill=0);self.c.drawImage(image,x+(w-dw)/2,H-y-h+(h-dh)/2,width=dw,height=dh,mask='auto');self.c.restoreState()
 def done(self):self.c.save();self.out.seek(0);return self.out

def short(v,limit=160):
 v=' '.join(str(v).split())
 if len(v)<=limit:return v
 first=re.split(r'(?<=[.!?])\s',v)[0]
 return first if len(first)<=limit else 'Confirm the agreed scope from our discovery conversation.'

def process_slide():
 s=Slide(1);s.t('Great work. More of the right enquiries.',64,99,1150,40,bold=True)
 s.t('Facebook and Instagram advertising built around the jobs you want to quote.',64,165,1120,23,MUTED)
 xs=[64,370,676,982]
 for i,(x,title,body) in enumerate(zip(xs,['Pick the project','Show your work','Capture the enquiry','You quote and close'],['Choose your ideal service\nand the area you serve.','Turn your project photos\ninto a focused ad.','A short form collects the\nproject and contact details.','Your team follows up,\nquotes and wins the job.'])):
  s.box(x,284,230,122);s.t(str(i+1),x+25,309,180,48,BLUE,True);s.t(title,x,439,240,23,bold=True);s.t(body,x,488,235,19,MUTED)
  if i<3:
   s.line(x+247,345,x+286,345,BLUE,2);s.line(x+279,340,x+286,345,BLUE,2);s.line(x+279,350,x+286,345,BLUE,2)
 s.t('We build and manage the ads. You handle the estimates and the sale.',64,615,1152,22,BLUE)
 return s.done()

def proof_slide():
 s=Slide(2);s.t('The ad. The spend. The response.',64,91,1152,39,bold=True)
 s.t('Black Mountain Dirt Works, our own excavation and landscaping company.',64,148,1152,21,MUTED)
 s.image(str(ASSETS/'bmdw-actual-ad.png'),64,205,290,435)
 s.t('A documented campaign',410,216,790,23,bold=True)
 s.t('August 19-31, 2026  /  13 calendar days  /  CAD',410,257,790,19,MUTED)
 for x,val,label in [(410,'$189.54','ad spend'),(696,'20','messaging conversations'),(982,'$9.48','per conversation')]:
  s.t(val,x,321,235,42,BLUE,True);s.t(label,x,381,235,17,MUTED)
 s.line(410,431,1216,431)
 s.t('Real campaign, real conversations.',410,461,790,25,bold=True)
 s.t('People responded through Messenger. We would build your campaign around the service you want to sell, with a form to qualify enquiries before your team follows up.',410,508,780,21,MUTED)
 s.t('Actual Meta ad preview. Conversation counts are not verified qualified leads or closed jobs. This campaign is a historical example, not a forecast.',64,649,1152,12,MUTED)
 return s.done()

def economics_slide(company='Your company',trade='',job_value='',settings=None,practice=False):
 from crm_presentation_data import DEFAULTS
 a=settings or DEFAULTS;s=Slide(3,practice);s.t('What a few good projects could mean.',64,99,1152,39,bold=True)
 s.t(short(company)+(('  /  '+trade) if trade else ''),64,160,1152,21,MUTED)
 low=a['opportunities_low']*a['close_percent']/100;high=a['opportunities_high']*a['close_percent']/100
 money=lambda n:'$'+format(n,',.0f');num=lambda n:format(n,'g')
 xs=[64,477,890];vals=[f"{num(a['opportunities_low'])}-{num(a['opportunities_high'])}",num(a['close_percent'])+'%',f'{num(low)}-{num(high)}'];labels=['qualified opportunities','assumed close rate','potential jobs']
 for x,v,l in zip(xs,vals,labels):
  s.box(x,247,326,157);s.t(v,x+23,267,280,53,BLUE,True);s.t(l,x+23,347,280,19,MUTED)
 s.t('At '+money(a['job_low'])+'-'+money(a['job_high'])+' USD per job',64,446,700,24,bold=True)
 s.t(money(low*a['job_low'])+'-'+money(high*a['job_high']),64,492,1130,60,BLUE,True)
 s.t('Potential gross work, before costs. Not profit.',69,576,1100,20,MUTED)
 basis='Job values confirmed during discovery; opportunity volume and close rate remain assumptions.' if a['basis']=='confirmed' else 'Illustrative example. Confirm your job values and close rate together during discovery.'
 if job_value:s.t('Your stated job value: '+short(job_value),64,208,1152,16,MUTED)
 s.t(basis+' This is arithmetic, not a prediction or a revenue guarantee.',64,630,1152,13,MUTED)
 return s.done()

def closing_slide(company='Your company',project='The work you want more of',area='Your service area',capacity='',practice=False,photos=None,settings=None):
 from crm_presentation_data import DEFAULTS
 a=settings or DEFAULTS;s=Slide(4,practice);s.t('Picture your work in the ad.',64,92,1152,39,bold=True)
 s.t(short(company),64,150,1152,21,MUTED)
 # Ad preview: actual prospect photo only; never silently substitute another contractor's work.
 s.box(64,208,480,423);s.t(short(company,90),86,223,432,18,bold=True);s.t('Sponsored  /  Concept preview',86,252,432,12,MUTED)
 if photos:s.image(photos[0]['image'],86,285,436,183,cover=True)
 else:
  s.box(86,285,436,183,'#E9EFF3');s.t('Your completed-project photo',110,347,388,23,BLUE,True);s.t('Add photos to this prospect before the meeting.',110,389,388,14,MUTED)
 s.t(short(project,120),86,483,436,21,bold=True,max_h=54)
 s.t(short(area,100),86,538,436,14,MUTED,max_h=36);s.box(86,584,436,31,LIGHT,5);s.t('Request a quote',102,590,400,15,'#15334D',True)
 s.t('A clear next step',604,212,600,24,bold=True)
 s.t('The form asks about their project, location and contact details. Qualified enquiries go to your team to quote.',604,253,600,21,MUTED)
 s.line(604,359,1216,359)
 s.t('$1,500 USD',604,383,600,38,BLUE,True);s.t('Monthly Meta ad budget  /  about $50 a day',604,434,600,18,MUTED)
 s.t('$3,000 USD',604,477,600,31,bold=True);s.t('Monthly management, creative and campaign optimisation',604,520,600,17,MUTED)
 s.t('First 30 days: six qualified leads or management fees paid are refunded. Meta spend is not refundable.',604,569,600,15,MUTED)
 s.t('Concept only. Photos remain associated with this company. '+('Source: '+short(photos[0]['source_url'],100) if photos else 'Add their photos in the CRM to replace the placeholder.'),64,648,1152,11,MUTED)
 return s.done()

def build(record=None,data=None):
 from crm_presentation_data import DEFAULTS,photo
 writer=PdfWriter();r=record or {};a=r.get('answers',{});facts=r.get('data',{});settings=(data or {}).get('settings',DEFAULTS);company=r.get('practice_company') or r.get('company','Your company')
 assets=[]
 for p in (data or {}).get('photos',[])[:1]:assets.append(dict(image=photo(r['lead_id'],p['id']),source_url=p['source_url']))
 pages=[process_slide(),proof_slide(),economics_slide(company,a.get('trade',''),a.get('project_value',''),settings,bool(r.get('lead',{}).get('is_test'))),closing_slide(company,a.get('ideal_jobs') or facts.get('services') or 'The projects you want more of',a.get('service_area') or facts.get('service_areas') or 'Your service area',a.get('capacity',''),bool(r.get('lead',{}).get('is_test')),assets,settings)]
 for p in pages:writer.add_page(PdfReader(p).pages[0])
 writer.add_metadata({'/Title':'BMT Advertising | '+company,'/Author':'Black Mountain Technologies'});out=BytesIO();writer.write(out);out.seek(0);return out

def personalized(lead_id):
 from crm_presentation_data import eligible,read
 return build(eligible(lead_id),read(lead_id))
