"""Five-slide advertising proof and prospect-specific campaign preview."""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
import re,json
from pypdf import PdfReader,PdfWriter
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
ASSETS=Path(__file__).with_name('sales_assets')
BASE=ASSETS/'BMT Advertising Sales Presentation.pdf'
PROOF=json.loads((ASSETS/'bmdw-sales-proof-evidence.json').read_text())
W,H=1280,720
SLIDE_COUNT=5
INK='#20242A';MUTED='#69727B';BLUE='#478FC8';GREEN='#267044';PALE='#F5F8FA';LIGHT='#ACD8FB';LINE='#E9EFF3'
class Slide:
 def __init__(self,n,practice=False):
  self.out=BytesIO();self.c=canvas.Canvas(self.out,pagesize=(W,H));self.c.setFillColor(HexColor('#FFFFFF'));self.c.rect(0,0,W,H,fill=1,stroke=0)
  self.t('BLACK MOUNTAIN TECHNOLOGIES',64,32,920,12,MUTED,True)
  if practice:self.t('FICTIONAL PRACTICE SCENARIO',930,33,290,11,MUTED)
  self.t('blackmountaintech.ca',64,686,900,12,MUTED);self.t(f'{n:02} / {SLIDE_COUNT:02}',1154,686,75,12,MUTED)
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
 def questions(self):
  self.t('Questions',64,650,120,18,GREEN,True)
  self.t('Do you have any questions about that?',195,650,1021,18,GREEN)
 def done(self):self.c.save();self.out.seek(0);return self.out

def short(v,limit=160):
 v=' '.join(str(v).split())
 if len(v)<=limit:return v
 first=re.split(r'(?<=[.!?])\s',v)[0]
 return first if len(first)<=limit else 'Confirm the agreed scope from our discovery conversation.'

def results_slide():
 s=Slide(1);s.t('Our contracting company’s track record',64,91,1152,38,bold=True)
 s.t('Black Mountain Dirt Works / April 2023 - November 2026 / CAD',64,150,1152,21,MUTED)
 s.t('CAD $2.59 million',64,219,1152,52,BLUE,True)
 s.t('in recorded quotes sent to prospective customers',64,291,1152,23)
 s.t('Quoted value by year / CAD',64,375,550,15,MUTED)
 values=PROOF['annual'];maximum=max(float(v['total']) for v in values)
 for i,v in enumerate(values):
  x=76+i*132;value=float(v['total']);h=160*value/maximum
  s.box(x,609-h,85,h,LIGHT,3);s.t('$'+format(value/1000,',.0f')+'k',x-8,579-h,110,16,BLUE,True);s.t(v['year'],x,620,95,15,MUTED)
 s.t('237',724,373,460,43,BLUE,True);s.t('sent quote records',724,433,460,19,MUTED)
 s.t('25-35%',724,493,460,36,BLUE,True);s.t('typical quote win rate, estimated by Michael',724,547,460,18,MUTED)
 s.t('Meta ads brought in the enquiries. Our team quoted and delivered the work.',724,591,460,19,max_h=52)
 s.t('Recovered quote records, excluding self quotes. Alternative scopes may be separate records. Quoted value is not closed revenue. Meta origin and typical win rate are owner-reported.',64,653,1152,11,MUTED,max_h=29)
 return s.done()

def proof_slide():
 s=Slide(2);s.t('Our advertisements and the response',64,91,1152,38,bold=True)
 s.t('Actual Black Mountain Dirt Works advertisements',64,150,1152,21,MUTED)
 s.t('Messenger ad creative',64,200,300,18,bold=True);s.image(str(ASSETS/'bmdw-messenger-creative.png'),64,238,300,370)
 s.t('Another historical creative',416,200,300,18,bold=True);s.image(str(ASSETS/'bmdw-spring-ad-preview.png'),416,238,300,370)
 s.t('Messenger example / August 19-31, 2026',778,201,438,18,MUTED)
 for top,value,label in [(270,'$189.54 CAD','ad spend'),(377,'20','messaging conversations'),(484,'$9.48 CAD','per conversation')]:
  s.t(value,778,top,438,35,BLUE,True);s.t(label,778,top+49,438,18,MUTED)
 s.t('We check scope, location and budget before an enquiry becomes a quote opportunity.',778,579,438,17,MUTED,max_h=60)
 s.t('Metrics apply to the Messenger example only. Conversations are not verified qualified leads or sales. No performance figures are assigned to the second creative.',64,624,1152,11,MUTED,max_h=20)
 s.questions();return s.done()

def projects_slide():
 s=Slide(3);s.t('Projects that came through our advertising',64,91,1152,38,bold=True)
 s.t('Our work at Black Mountain Dirt Works',64,150,1152,21,MUTED)
 for x,title,name in [(64,'Complete Courtenay backyard transformation','bmdw-backyard-after-wide.jpg'),(674,'Institute infrastructure upgrade','bmdw-institute.jpg')]:
  s.t(title,x,209,542,24,bold=True,max_h=64);s.image(str(ASSETS/name),x,293,542,280)
  s.t('$25,000+ CAD project',x,598,542,22,BLUE,True)
 s.t('Project origins and approximate values confirmed by Michael.',64,653,1152,11,MUTED)
 return s.done()

def project_details_slide():
 s=Slide(4);s.t('Tiered retaining wall and patio',64,91,1152,38,bold=True)
 s.t('$25,000+ CAD project / Black Mountain Dirt Works',64,150,1152,23,BLUE)
 for x,label,name in [(64,'BEFORE / EXCAVATION','bmdw-tiered-before.jpg'),(674,'AFTER','bmdw-tiered-after.jpg')]:
  s.t(label,x,223,542,13,BLUE,True);s.image(str(ASSETS/name),x,258,542,342)
 s.t('Matching views of the same home, before the walls and patio and after completion.',64,618,1152,18,MUTED)
 s.questions();return s.done()

def creative_slide(company='Your company',service='Your service',area='Your service area',phone='',practice=False,photos=None):
 s=Slide(5,practice);s.t('Your work. The same advertising approach.',64,91,1152,38,bold=True)
 s.t(short(company),64,148,1152,21,MUTED)
 x,y,w,h=64,198,420,420
 if photos:
  s.image(photos[0]['image'],x,y,w,h,cover=True)
  # Native PDF text and translucent bands leave the original photograph intact.
  c=s.c
  for top,height,alpha in [(0,140,.52),(280,140,.62)]:
   c.saveState();c.setFillColor(HexColor('#000000'));c.setFillAlpha(alpha);c.rect(x,H-y-top-height,w,height,fill=1,stroke=0);c.restoreState()
  def overlay(text,top,width,size,color='#FFFFFF',bold=True):
   text=' '.join(str(text).split());font='Helvetica-Bold' if bold else 'Helvetica'
   from reportlab.pdfbase.pdfmetrics import stringWidth
   while stringWidth(text,font,size)>width and size>10:size-=.5
   c.saveState();c.setFillColor(HexColor(color));c.setStrokeColor(HexColor('#182129'));c.setLineWidth(1.1)
   t=c.beginText();t.setFont(font,size);t.setTextRenderMode(2);t.setTextOrigin(x+w/2-stringWidth(text,font,size)/2,H-y-top-size);t.textLine(text);c.drawText(t);c.restoreState()
  overlay(company.upper(),19,w-34,15)
  overlay('Have a project',50,w-30,37)
  overlay("in mind? Let's talk.",94,w-30,35,'#FFD23C')
  overlay(service,289,w-32,23)
  overlay(area,323,w-32,17)
  s.box(x+58,y+360,w-116,44,'#FFD23C',5)
  s.t('CALL OR TEXT' if phone else 'SEND US A MESSAGE',x+74,y+365,w-148,11,'#20242A',True)
  s.t(phone or "Let's talk about your project",x+74,y+380,w-148,18,'#20242A',True,max_h=24)
 else:
  s.box(x,y,w,h);s.t('A high-resolution photo of your work',x+28,y+125,w-56,29,BLUE,True)
  s.t('Gather more information will look for one clear project photo. The creative appears here once a suitable photo is saved.',x+28,y+225,w-56,20,MUTED)
 s.t('The same message, built around you.',575,210,630,27,bold=True)
 s.t('Your project photo becomes the creative. Your company name, service and location replace ours.',575,260,630,22,MUTED)
 for top,label,value in [(365,'SERVICE SHOWN',service),(445,'LOCATION',area)]:
  s.t(label,575,top,630,12,BLUE,True);s.t(short(value,160),575,top+25,630,22,bold=True,max_h=60)
 s.t('We build the ad, target your service area and qualify enquiries through a short form. Your team follows up, quotes and closes the work.',575,552,630,20,MUTED,max_h=78)
 source=('Source: '+short(photos[0]['source_url'],110)) if photos else 'No suitable high-resolution photo saved yet.'
 s.t('Illustrative creative, not a live ad. '+source,64,626,1152,10,MUTED,max_h=18)
 s.questions();return s.done()

def build(record=None,data=None):
 from crm_presentation_data import photo
 writer=PdfWriter();r=record or {};a=r.get('answers',{});facts=r.get('data',{});company=r.get('practice_company') or r.get('company','Your company')
 assets=[]
 for p in (data or {}).get('photos',[]):
  if p.get('creative_ready'):
   assets.append(dict(image=photo(r['lead_id'],p['id']),source_url=p['source_url'],service=p.get('service','')));break
 trade=a.get('trade','')
 if not trade:
  services=str(facts.get('services','')).lower()
  trade='Excavation' if 'excavat' in services else 'Concrete' if 'concrete' in services else 'Landscaping' if 'landscap' in services else 'Carpentry' if any(x in services for x in ('deck','fence','carpentry')) else ''
 service=(assets[0].get('service') if assets else '') or a.get('ideal_jobs') or {'Concrete':'Concrete projects','Excavation':'Excavation','Landscaping':'Landscaping','Carpentry':'Decks and fences'}.get(trade,'Your project service')
 area=a.get('service_area') or r.get('location') or facts.get('service_areas') or 'Your service area'
 phone=r.get('phone') or ''
 digits=re.sub(r'\D','',phone)
 if len(digits)==11 and digits.startswith('1'):digits=digits[1:]
 if len(digits)==10:phone=f'{digits[:3]}-{digits[3:6]}-{digits[6:]}'
 practice=bool(r.get('lead',{}).get('is_test'))
 pages=[results_slide(),proof_slide(),projects_slide(),project_details_slide(),creative_slide(company,short(service,160),short(area,160),phone,practice,assets)]
 for p in pages:writer.add_page(PdfReader(p).pages[0])
 writer.add_metadata({'/Title':'BMT Advertising | '+company,'/Author':'Black Mountain Technologies'});out=BytesIO();writer.write(out);out.seek(0);return out

def personalized(lead_id):
 from crm_presentation_data import eligible,read
 return build(eligible(lead_id),read(lead_id))
