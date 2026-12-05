"""Advertising evidence, presentation webpage, and optional PDF export."""
from io import BytesIO
from pathlib import Path
from decimal import Decimal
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
PROJECT_SLIDES=(
 dict(name='Institute infrastructure upgrade',before='bmdw-institute-before-matched.jpg',after='bmdw-institute-after-matched.jpg',before_label='BEFORE / EXCAVATION',after_label='AFTER / WALL INSTALLED',source='https://blackmountaindirtworks.net/project-institute.html',orientation='portrait',description='The same courtyard, from excavation to the installed retaining wall and backfill.',after_caption='Retaining wall installed and backfilled. Landscaping and paving are not yet complete in this view.'),
 dict(name='Complete Courtenay backyard transformation',before='bmdw-backyard-before-patio.jpg',after='bmdw-backyard-after-patio.jpg',before_label='BEFORE',source='https://blackmountaindirtworks.net/#most-recent-job',description='The view back toward the house: the original yard beside the finished lawn, garden and concrete patio.'),
 dict(name='Tiered retaining wall and patio',before='bmdw-tiered-before.jpg',after='bmdw-tiered-after.jpg',before_label='BEFORE / EXCAVATION',source='https://blackmountaindirtworks.net/project-tiered-retaining-wall.html'),
)
INK='#20242A';MUTED='#69727B';BLUE='#478FC8';GREEN='#267044';PALE='#F5F8FA';LIGHT='#ACD8FB';LINE='#E9EFF3'
INSTITUTE_PHOTOS=(
 dict(file='bmdw-institute-block-lift.jpg',caption='Moving concrete retaining blocks',width=1600,height=1200),
 dict(file='bmdw-institute-wall-progress.jpg',caption='Retaining wall installation',width=1600,height=1200),
)
WEB_ASSETS={p[k] for p in PROJECT_SLIDES for k in ('before','after')}|{p['file'] for p in INSTITUTE_PHOTOS}|{
 'bmt-logo-mountains.png','bmdw-messenger-creative.png','bmdw-spring-ad-preview.png','bmdw-actual-ad.png',
 'bmdw-institute-before.mp4','bmdw-institute-after.mp4',
}

def web_presentation(lead_id=None):
 """Return only client-facing content, with no mutation or private call notes."""
 from crm_presentation_data import eligible,read
 r=eligible(lead_id) if lead_id is not None else {}
 data=read(lead_id) if lead_id is not None else {}
 company=r.get('practice_company') or r.get('company') or 'Your company'
 # A prospect's concept can only use that prospect's stored image endpoint.
 # BMDW evidence images belong in the earlier proof sections, never here.
 photo_path=rf'/api/leads/{lead_id}/presentation-photos/[a-f0-9]{{32}}'
 photos=[p for p in data.get('photos',[]) if p.get('creative_ready') and re.fullmatch(photo_path,str(p.get('url','')))]
 selected=photos[0] if photos else None
 facts=r.get('data',{})
 service=(selected or {}).get('service') or (str(facts.get('services','')).split(',')[0]) or 'Your next project'
 area=facts.get('service_areas') or r.get('location') or 'Your service area'
 known_areas=[part.strip() for part in re.split(r'[,;\n]',str(area)) if part.strip()][:30]
 area=', '.join(part.strip() for part in str(area).split(',')[:3])[:140]
 services=str(facts.get('services','')).lower()
 trade='Excavation' if any(word in services for word in ('excavat','grading','site prep')) else 'Concrete' if 'concrete' in services else 'Landscaping' if 'landscap' in services else 'Carpentry' if any(word in services for word in ('deck','fence','carpentry')) else ''
 campaign_context=dict(leadId=lead_id,company=company,trade=trade,service=service,area=area,knownAreas=known_areas,job_value='',capacity='',inquiry='Project, location, budget and contact details.')
 projects=[]
 for i,p in enumerate(PROJECT_SLIDES):
  project={**p,'anchor':('institute','courtenay','retaining-wall')[i],
   'before_url':'/sales-presentation/assets/'+p['before'],
   'after_url':'/sales-presentation/assets/'+p['after'],
   'description':p.get('description','From excavation to a completed retaining wall and patio, shown side by side.')}
  if i==0:project['gallery']=[{**p,'url':'/sales-presentation/assets/'+p['file']} for p in INSTITUTE_PHOTOS]
  projects.append(project)
 annual=[row for row in PROOF['annual'] if row['year'] in (2025,2026)]
 total=sum((Decimal(row['total']) for row in annual),Decimal(0))
 quotes=dict(total=str(total),monthly=f'{total/24:.2f}',records=sum(row['records'] for row in annual),
  total_display=f'${total/Decimal(1000000):.2f}M',monthly_display=f'${total/24/1000:.0f}K')
 # Provenance files and internal CRM fields are deliberately not serialized.
 return dict(lead_id=lead_id,company=company,service=service,area=area,
  photo=selected,projects=projects,quote_summary=quotes,campaign_context=campaign_context,proof=PROOF,
  pdf_url=f'/api/leads/{lead_id}/sales-presentation?download=1' if lead_id is not None else '/api/sales-presentation?download=1',
  practice=bool(r.get('lead',{}).get('is_test')))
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

def proof_slide():
 s=Slide(1);s.t('Actual Meta advertisements',64,80,1152,38,bold=True)
 s.t('Black Mountain Dirt Works',64,137,1152,21,MUTED)
 s.t('Project creative',64,191,300,17,bold=True);s.image(str(ASSETS/'bmdw-messenger-creative.png'),64,224,300,375)
 s.t('Seasonal creative',410,191,318,17,bold=True);s.image(str(ASSETS/'bmdw-spring-ad-preview.png'),410,224,318,375)
 s.t('Messenger example',784,195,432,21,bold=True)
 s.t('August 19-31, 2026',784,230,432,17,MUTED)
 example=PROOF['ad_example']
 s.t(str(example['conversations'])+' conversations',784,277,432,33,BLUE,True)
 s.t('$'+example['cost_per_conversation']+' CAD each',784,327,432,33,BLUE,True)
 s.t('$'+example['spend']+' CAD ad spend',784,380,432,19,MUTED)
 s.t('The approach',784,453,432,23,bold=True)
 s.t('Show real projects in the service area. Give people a clear way to enquire, then check their scope and budget.',784,493,432,21,MUTED,max_h=108)
 s.t('Metrics apply to the Messenger example only. Conversations are enquiries, not verified sales.',64,620,1152,14,MUTED,max_h=22)
 s.questions();return s.done()

def project_slide(number,project):
 s=Slide(number);s.t(project['name'],64,80,1152,36,bold=True)
 s.t('Multi-five-figure job secured through Meta ads',64,137,1152,23,BLUE)
 for x,label,name in [(64,project['before_label'],project['before']),(674,project.get('after_label','AFTER'),project['after'])]:
  s.t(label,x,189,542,16,BLUE,True);s.image(str(ASSETS/name),x,215,542,397)
  s.c.linkURL(project['source'],(x,H-612,x+542,H-215),relative=0,thickness=0)
 if number==4:
  s.t('These are three of dozens of jobs we secured through Meta ads.',64,620,1152,18,MUTED)
  s.questions()
 return s.done()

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
  s.box(x,y,w,h);s.t('Your project photo',x+28,y+125,w-56,29,BLUE,True)
  s.t('An example ad using a photo of your completed work.',x+28,y+225,w-56,20,MUTED)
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
 pages=[proof_slide(),*[project_slide(number,project) for number,project in enumerate(PROJECT_SLIDES,2)],creative_slide(company,short(service,160),short(area,160),phone,practice,assets)]
 for p in pages:writer.add_page(PdfReader(p).pages[0])
 writer.add_metadata({'/Title':'BMT Advertising | '+company,'/Author':'Black Mountain Technologies'});out=BytesIO();writer.write(out);out.seek(0);return out

def personalized(lead_id):
 from crm_presentation_data import eligible,read
 return build(eligible(lead_id),read(lead_id))
