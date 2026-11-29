"""Four-slide screen-share PDF; the fourth slide adapts to discovery."""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
import re
from pypdf import PdfReader,PdfWriter
BASE=Path(__file__).with_name('sales_assets')/'BMT Advertising Sales Presentation.pdf'

def closing_slide(company='Your company',project='The work you want more of',area='The towns you want to serve',capacity='The extra projects your crew can handle',practice=False):
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Paragraph
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.colors import HexColor
    W,H=1280,720;out=BytesIO();c=canvas.Canvas(out,pagesize=(W,H))
    ink='#142C42';muted='#617789';blue='#4B9DE8'
    def t(text,x,y,w,size=22,color=ink,bold=False):
        p=Paragraph(escape(str(text)),ParagraphStyle('p',fontName='Helvetica-Bold' if bold else 'Helvetica',fontSize=size,leading=size*1.25,textColor=HexColor(color)))
        _,h=p.wrap(w,700);p.drawOn(c,x,H-y-h)
    def short(value):
        value=' '.join(str(value).split())
        if len(value)<=220:return value
        first=re.split(r'(?<=[.!?])\s',value)[0]
        return first if len(first)<=220 else 'Confirm the agreed scope from our discovery conversation.'
    t('BLACK MOUNTAIN TECHNOLOGIES',64,35,1000,13,muted,True)
    t('Your campaign',64,104,1110,46,ink,True)
    t(company,64,166,1110,25,muted)
    if practice:t('FICTIONAL PRACTICE SCENARIO',870,40,340,12,muted)
    for y,title,value in [(248,'THE PROJECT',project),(344,'THE AREA',area),(440,'YOUR CAPACITY',capacity)]:
        c.setStrokeColor(HexColor('#D9E5EE'));c.line(64,H-y-78,1216,H-y-78)
        t(title,64,y,260,13,blue,True);t(short(value),350,y-4,850,23)
    c.setFillColor(HexColor('#142C42'));c.roundRect(64,720-548-72,1152,72,12,fill=1,stroke=0)
    t('$3,000 USD management',88,568,540,25,'#FFFFFF',True)
    t('+ $1,500 USD paid to Meta / 30 days',680,572,515,20,'#D1E6F9')
    t('First 30 days from launch: six qualified leads or management fees paid are refunded. Meta ad spend is not refundable.',64,638,1150,14,muted)
    t('blackmountaintech.ca',64,687,1000,12,muted);t('04 / 04',1152,687,90,12,muted)
    c.save();out.seek(0);return out

def personalized(lead_id):
    from crm_sales_call import read,is_sales_test
    record=read(lead_id);lead=record['lead']
    if not is_sales_test(lead) and (lead['status'] not in ('Call booked','Won') or not lead['call_start_utc']):raise ValueError('Choose a booked prospect for a company presentation.')
    a=record['answers'];facts=record['data'];company=record.get('practice_company') or record['company']
    closing=closing_slide(company,a.get('ideal_jobs') or 'Confirm the projects you want more of.',a.get('service_area') or facts.get('service_areas') or 'Confirm the service area together.',a.get('capacity') or 'Confirm how many extra projects your crew can handle.',bool(lead['is_test']))
    writer=PdfWriter();base=PdfReader(BASE)
    for p in base.pages[:3]:writer.add_page(p)
    writer.add_page(PdfReader(closing).pages[0]);writer.add_metadata({'/Title':'BMT Advertising | '+company,'/Author':'Black Mountain Technologies'})
    result=BytesIO();writer.write(result);result.seek(0);return result
