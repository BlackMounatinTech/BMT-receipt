"""Screen-share PDF: vetted base pages plus a selected company's discovery summary."""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
from pypdf import PdfReader,PdfWriter

BASE=Path(__file__).with_name('sales_assets')/'BMT Advertising Sales Presentation.pdf'

def personalized(lead_id):
    from crm_sales_call import read,is_sales_test
    record=read(lead_id);lead=record['lead']
    if not is_sales_test(lead) and (lead['status'] not in ('Call booked','Won') or not lead['call_start_utc']):
        raise ValueError('Choose a booked prospect for a company presentation.')
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.colors import HexColor
    a=record['answers'];facts=record['data']
    company=record.get('practice_company') or record['company']
    fields=[('Projects you want more of',a.get('ideal_jobs') or 'Confirm together during discovery.'),
        ('Service area',a.get('service_area') or facts.get('service_areas') or 'Confirm together during discovery.'),
        ('Additional monthly capacity',a.get('capacity') or 'Confirm together during discovery.')]
    out=BytesIO();doc=SimpleDocTemplate(out,pagesize=(1280,720),leftMargin=60,rightMargin=60,topMargin=58,bottomMargin=65)
    head=ParagraphStyle('heading',fontName='Helvetica-Bold',fontSize=34,leading=42,textColor=HexColor('#192D40'))
    body=ParagraphStyle('body',fontName='Helvetica',fontSize=21,leading=29,textColor=HexColor('#597087'))
    label=ParagraphStyle('label',parent=body,fontName='Helvetica-Bold',fontSize=23,textColor=HexColor('#192D40'),spaceBefore=22,spaceAfter=8)
    small=ParagraphStyle('small',parent=body,fontSize=15,leading=21)
    safe=lambda s:escape(str(s)).replace('\n','<br/>')
    story=[Paragraph('Your campaign: '+safe(company),head),Spacer(1,14),Paragraph('Discussion summary. We confirm these choices together before creating the campaign.',body)]
    if lead['is_test']:story += [Spacer(1,10),Paragraph('FICTIONAL PRACTICE SCENARIO',small)]
    for title,value in fields:story += [Paragraph(title,label),Paragraph(safe(value),body)]
    story += [Spacer(1,27),Paragraph('Next: agree the service, area and qualification rules, then complete the agreement, payment and onboarding.',body)]
    def footer(c,d):
        c.setStrokeColor(HexColor('#DCE7F2'));c.line(60,48,1220,48);c.setFont('Helvetica',12);c.setFillColor(HexColor('#597087'));c.drawString(60,29,'BLACK MOUNTAIN TECHNOLOGIES | blackmountaintech.ca')
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
    writer=PdfWriter();writer.append(PdfReader(BASE));writer.append(PdfReader(BytesIO(out.getvalue())))
    writer.add_metadata({'/Title':'BMT Advertising | '+company,'/Author':'Black Mountain Technologies'})
    result=BytesIO();writer.write(result);result.seek(0);return result
