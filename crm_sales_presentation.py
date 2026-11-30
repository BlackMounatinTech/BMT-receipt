"""Eight-slide, website-themed sales PDF with prospect-owned photos and explicit examples."""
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
SLIDE_COUNT=8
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

def founder_slide():
 s=Slide(1);s.t("I'm Michael MacKrell.",64,99,1152,42,bold=True)
 s.t('Vancouver Island  /  Black Mountain Dirt Works',64,163,1152,22,MUTED)
 s.t('I started with a shovel and a rake.',64,252,555,29,BLUE,True)
 s.t('Three and a half years ago, I started my own contracting company with literally nothing. I went to Home Depot and bought a shovel and a rake.',64,315,555,22,MUTED)
 s.t('Fast forward to now: Black Mountain Dirt Works has been extremely successful. The majority of our work and success has come from learning how to run targeted Meta ads well.',64,456,555,22,MUTED)
 s.image(str(ASSETS/'bmdw-story-excavation.jpg'),674,242,542,262,cover=True)
 s.image(str(ASSETS/'bmdw-google-profile.png'),674,530,542,124)
 s.t('Google Business Profile / Checked November 29, 2026',674,658,542,11,MUTED)
 return s.done()

def advantage_slide():
 s=Slide(2);s.t('Advertising gave us a different advantage.',64,91,1152,38,bold=True)
 s.t("Most contractors don't know how to run Meta ads well. Great advertising can give you a real advantage in your service area.",64,153,1152,20,MUTED)
 s.t('BEFORE',64,207,280,12,BLUE,True);s.t('AFTER',366,207,280,12,BLUE,True)
 for x,y,name in [(64,231,'before-wide'),(366,231,'after-wide'),(64,436,'before-patio'),(366,436,'after-patio')]:
  s.image(str(ASSETS/('bmdw-backyard-'+name+'.jpg')),x,y,280,186)
 s.t('Courtenay backyard renovation / Two views of the same project',64,635,582,12,MUTED)
 s.t('Website and Instagram project post / November 10, 2026',64,655,582,11,MUTED)
 for y,title,body in [(230,'Choose the work you want',"While competitors took any job they could get, I used targeted ads to pursue the projects I actually wanted."),(365,'Build the portfolio faster',"That helped us build our portfolio quickly, competing with companies with ten times our equipment and capital."),(500,'Build your reputation',"The advantage reaches the whole company: the projects you attract, the work you showcase and the reputation you build.")]:
  s.t(title,690,y,526,24,bold=True);s.t(body,690,y+40,526,19,MUTED)
 s.t("That is what led to Black Mountain Technologies.",690,637,526,18,BLUE)
 return s.done()


def why_bmt_slide():
 s=Slide(3);s.t('Why I built Black Mountain Technologies.',64,99,1152,38,bold=True)
 s.t('Another division of Black Mountain. Our advertising arm.',64,160,1152,23,MUTED)
 columns=[
  (64,'Winter on Vancouver Island',"We can get three or four months of almost constant rain, with some snow mixed in. Instead of doing nothing through winter, I decided to build another company to help other contractors advertise and keep me busy."),
  (477,'An approach we have repeated',"We have replicated our targeted advertising success at Black Mountain Dirt Works time and time again over the last couple of years. We decided to offer that experience to other companies through Black Mountain Technologies."),
  (890,"I've actually run the jobs", "I'm not just somebody who sits behind a computer all day. I've been up at 4 a.m. to pour concrete, scheduled equipment to be on site and made sure dump trucks kept moving. I understand construction from actually being in it. That matters when helping other contractors advertise.")]
 for x,title,body in columns:
  s.line(x,253,x+326,253,LIGHT,3);s.t(title,x,278,326,23,bold=True,max_h=70);s.t(body,x,363,326,19,MUTED,max_h=220)
 s.t("Anyways, here's how the advertising works.",64,608,1152,23,BLUE)
 s.questions()
 return s.done()


def process_slide():
 s=Slide(4);s.t('Great work. More of the right enquiries.',64,99,1150,40,bold=True)
 s.t('Facebook and Instagram advertising built around the jobs you want to quote.',64,165,1120,23,MUTED)
 xs=[64,370,676,982]
 for i,(x,title,body) in enumerate(zip(xs,['Pick the project','Show your work','Capture the enquiry','You quote and close'],['Choose your ideal service\nand the area you serve.','Turn your project photos\ninto a focused ad.','A short form collects the\nproject and contact details.','Your team follows up,\nquotes and wins the job.'])):
  s.box(x,284,230,122);s.t(str(i+1),x+25,309,180,48,BLUE,True);s.t(title,x,439,240,23,bold=True);s.t(body,x,488,235,19,MUTED)
  if i<3:
   s.line(x+247,345,x+286,345,BLUE,2);s.line(x+279,340,x+286,345,BLUE,2);s.line(x+279,350,x+286,345,BLUE,2)
 s.t('We build and manage the ads. You handle the estimates and the sale.',64,615,1152,22,BLUE)
 return s.done()

def proof_slide():
 s=Slide(5);s.t('The ad. The spend. The response.',64,91,1152,39,bold=True)
 s.t('Black Mountain Dirt Works, our own excavation and landscaping company.',64,148,1152,21,MUTED)
 s.image(str(ASSETS/'bmdw-actual-ad.png'),64,205,290,415)
 s.t('Actual results / August 19-31, 2026 / 13 days / CAD',410,218,790,18,MUTED)
 for x,val,label in [(410,'$189.54','ad spend'),(696,'20','messaging conversations'),(982,'$9.48','per conversation')]:
  s.t(val,x,260,235,40,BLUE,True);s.t(label,x,318,235,17,MUTED)
 s.line(410,359,1216,359)
 s.t('Qualify before you go to site.',410,374,790,25,bold=True)
 s.t('Not every conversation is a qualified lead. We screen for project fit before arranging a site visit.',410,420,790,20,MUTED)
 s.t("Other enquiries may be misclicks, price shoppers or projects that don't fit.",410,477,790,17,MUTED)
 for y,question in [(520,'1. What work do you need? Can you share the scope or measurements?'),(555,'2. Have you set a budget for a project of this scope?'),(590,'3. Where is the project, and when would you like it done?')]:
  s.t(question,410,y,790,19)
 s.t('Meta-reported conversations. The number that qualified has not been verified. These historical figures are not a forecast.',64,624,1152,11,MUTED)
 s.questions()

 return s.done()

def creative_slide(company='Your company',service='Your service',area='Your service area',phone='',practice=False,photos=None):
 s=Slide(6,practice);s.t('Your work. The same advertising approach.',64,91,1152,38,bold=True)
 s.t(short(company),64,148,1152,21,MUTED)
 x,y,w,h=64,198,445,445
 if photos:
  s.image(photos[0]['image'],x,y,w,h,cover=True)
  # Native PDF text and translucent bands leave the original photograph intact.
  c=s.c
  for top,height,alpha in [(0,147,.52),(298,147,.62)]:
   c.saveState();c.setFillColor(HexColor('#000000'));c.setFillAlpha(alpha);c.rect(x,H-y-top-height,w,height,fill=1,stroke=0);c.restoreState()
  def overlay(text,top,width,size,color='#FFFFFF',bold=True):
   text=' '.join(str(text).split());font='Helvetica-Bold' if bold else 'Helvetica'
   from reportlab.pdfbase.pdfmetrics import stringWidth
   while stringWidth(text,font,size)>width and size>10:size-=.5
   c.saveState();c.setFillColor(HexColor(color));c.setStrokeColor(HexColor('#182129'));c.setLineWidth(1.1)
   t=c.beginText();t.setFont(font,size);t.setTextRenderMode(2);t.setTextOrigin(x+w/2-stringWidth(text,font,size)/2,H-y-top-size);t.textLine(text);c.drawText(t);c.restoreState()
  overlay(company.upper(),19,w-34,15)
  overlay('Have a project',54,w-30,39)
  overlay("in mind? Let's talk.",101,w-30,37,'#FFD23C')
  overlay(service,309,w-32,23)
  overlay(area,345,w-32,17)
  s.box(x+69,y+382,w-138,46,'#FFD23C',5)
  s.t('CALL OR TEXT' if phone else 'SEND US A MESSAGE',x+85,y+387,w-170,11,'#20242A',True)
  s.t(phone or "Let's talk about your project",x+85,y+402,w-170,19,'#20242A',True,max_h=24)
 else:
  s.box(x,y,w,h);s.t('A high-resolution photo of your work',x+28,y+125,w-56,29,BLUE,True)
  s.t('Gather more information will look for one clear project photo. The creative appears here once a suitable photo is saved.',x+28,y+225,w-56,20,MUTED)
 s.t('The same message, built around you.',575,210,630,27,bold=True)
 s.t('Your project photo becomes the creative. Your company name, service and location replace ours.',575,260,630,22,MUTED)
 for top,label,value in [(365,'SERVICE SHOWN',service),(445,'LOCATION',area)]:
  s.t(label,575,top,630,12,BLUE,True);s.t(short(value,160),575,top+25,630,22,bold=True,max_h=60)
 s.t('People click to request a quote. A short form collects the project details for your team.',575,552,630,21,MUTED)
 source=('Source: '+short(photos[0]['source_url'],110)) if photos else 'No suitable high-resolution photo saved yet.'
 s.t('Illustrative creative, not a live ad. '+source,64,653,1152,11,MUTED)
 return s.done()

def economics_slide(company='Your company',trade='',job_value='',settings=None,practice=False):
 from crm_presentation_data import DEFAULTS
 a=settings or DEFAULTS;s=Slide(7,practice);s.t('Six qualified leads. Your team closes the jobs.',64,91,1152,38,bold=True)
 s.t(short(company)+(('  /  '+trade) if trade else ''),64,148,1152,21,MUTED)
 jobs=3
 money=lambda n:'$'+format(n,',.0f')
 for x,value,label in [(64,'6','qualified leads'),(318,'50%','assumed close rate'),(572,'3','potential jobs')]:
  s.box(x,220,224,117);s.t(value,x+18,235,188,42,BLUE,True);s.t(label,x+18,297,188,16,MUTED)
 s.t('At '+money(a['job_low'])+'-'+money(a['job_high'])+' USD per job',64,366,740,22,bold=True)
 s.t(money(jobs*a['job_low'])+'-'+money(jobs*a['job_high'])+' USD',64,409,740,44,BLUE,True)
 s.t('Potential gross revenue. Your team quotes and closes the work.',64,470,740,18,MUTED)
 s.t('Find the right daily budget.',64,516,740,23,BLUE,True)
 s.t('We start around $30/day and test the creative, audience and placements in your service area. We can increase toward $50/day when lead quality and cost justify it. If less spend delivers six qualified leads, we can stay lower.',64,555,740,18,MUTED,max_h=82)
 basis='Job values confirmed during discovery.' if a['basis']=='confirmed' else 'Illustrative job values.'
 s.t(basis+' Revenue assumes a 50% close rate and is not guaranteed. Gross revenue is before costs. Meta auctions also consider bids, ad quality and response likelihood.',64,648,740,11,MUTED)
 s.box(864,220,352,421)
 s.t('FIRST 30 DAYS FROM LAUNCH',888,242,300,12,BLUE,True)
 s.t('Our guarantee',888,276,300,28,bold=True)
 s.t('Six qualified leads with up to $1,500 USD in ad spend over 30 days.',888,326,300,19,MUTED)
 s.t('Actual spend may be lower.',888,415,300,17,MUTED)
 s.t("The management fee is separate. We'll cover it at the end of the meeting.",888,456,300,17,MUTED)
 s.line(888,534,1192,534)
 s.t('If we do not deliver six qualified leads, we refund the management fees paid.',888,550,300,16,MUTED)
 s.t('Ad spend is not refundable.',888,617,300,14,MUTED)

 return s.done()


def reassurance_slide(practice=False):
 s=Slide(8,practice)
 s.t("You don't need to worry about any of this.",64,99,1152,38,bold=True)
 s.t("That's our job. That's what you're paying us to do.",64,162,1152,24,BLUE)
 s.box(64,242,552,238);s.box(664,242,552,238)
 s.t('We handle the advertising.',88,267,504,27,bold=True)
 s.t('The ad creatives, campaign setup, audience, service area, placements and day-to-day budget management. We test and improve the ads so you can focus on your business.',88,324,504,21,MUTED,max_h=138)
 s.t('You quote and do the work.',688,267,504,27,bold=True)
 s.t('We bring you qualified enquiries. Your team follows up, quotes the projects and closes the jobs. You stay focused on doing the work your company is great at.',688,324,504,21,MUTED,max_h=138)
 s.t('Six qualified leads is our commitment, not a ceiling.',64,522,1152,27,BLUE,True)
 s.t("There may be more leads, or we may reach six with less ad spend. We don't promise a higher number or a particular job value. If we miss six in the first 30 days from launch, we refund the management fees paid. Ad spend is not refundable.",64,575,1152,20,MUTED,max_h=90)
 s.questions()
 return s.done()


def build(record=None,data=None):
 from crm_presentation_data import DEFAULTS,photo
 writer=PdfWriter();r=record or {};a=r.get('answers',{});facts=r.get('data',{});settings=(data or {}).get('settings',DEFAULTS);company=r.get('practice_company') or r.get('company','Your company')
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
 pages=[founder_slide(),advantage_slide(),why_bmt_slide(),process_slide(),proof_slide(),creative_slide(company,short(service,160),short(area,160),phone,bool(r.get('lead',{}).get('is_test')),assets),economics_slide(company,trade,a.get('project_value',''),settings,bool(r.get('lead',{}).get('is_test'))),reassurance_slide(bool(r.get('lead',{}).get('is_test')))]
 for p in pages:writer.add_page(PdfReader(p).pages[0])
 writer.add_metadata({'/Title':'BMT Advertising | '+company,'/Author':'Black Mountain Technologies'});out=BytesIO();writer.write(out);out.seek(0);return out

def personalized(lead_id):
 from crm_presentation_data import eligible,read
 return build(eligible(lead_id),read(lead_id))
