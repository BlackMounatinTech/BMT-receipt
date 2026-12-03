"""BMT-issued receipts for operator-confirmed Stripe payments."""
from datetime import datetime,timezone
from hashlib import sha256
from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,KeepTogether

# Verified BC Corporate Registry / OrgBook record BC1592763.
ISSUER_NAME='Michael MacKrell'
LEGAL_ENTITY='1592763 B.C. LTD.'
BUSINESS_NUMBER='711275834'
INCORPORATION_NUMBER='BC1592763'
ISSUER_LOCATION='Vancouver, British Columbia, Canada'


def build(lead,data,*,sample=False):
 plan=data.get('payment_plan')
 if plan not in ('50% deposit','Full upfront'):raise ValueError('Choose a valid payment option for the receipt.')
 if not data.get('payment_confirmed') or not data.get('payment_reference'):raise ValueError('Confirm the Stripe payment before creating a receipt.')
 when=datetime.fromisoformat(data['payment_confirmed'].replace('Z','+00:00'))
 if when.tzinfo is None:raise ValueError('The payment confirmation needs its time zone.')
 when=when.astimezone(timezone.utc);amount=1500 if plan=='50% deposit' else 3000
 number='BMT-'+str(lead['id'])+'-'+when.strftime('%Y%m%d')+'-'+sha256((str(lead['id'])+'|'+data['payment_confirmed']+'|'+data['payment_reference']).encode()).hexdigest()[:8].upper()
 out=BytesIO();styles={
  'body':ParagraphStyle('body',fontName='Helvetica',fontSize=11,leading=16,textColor=HexColor('#243448'),spaceAfter=6,wordWrap='CJK'),
  'small':ParagraphStyle('small',fontName='Helvetica',fontSize=9,leading=13,textColor=HexColor('#597086'),spaceAfter=6,wordWrap='CJK'),
  'label':ParagraphStyle('label',fontName='Helvetica-Bold',fontSize=10,leading=14,textColor=HexColor('#597086'),spaceAfter=8),
  'name':ParagraphStyle('name',fontName='Helvetica-Bold',fontSize=15,leading=21,textColor=HexColor('#243448'),spaceAfter=5,wordWrap='CJK'),
  'amount':ParagraphStyle('amount',fontName='Helvetica-Bold',fontSize=30,leading=38,textColor=HexColor('#173e5d')),
  'title':ParagraphStyle('title',fontName='Helvetica-Bold',fontSize=23,leading=30,textColor=HexColor('#243448'),spaceAfter=6),
  'issuer':ParagraphStyle('issuer',fontName='Helvetica',fontSize=9.5,leading=13,textColor=HexColor('#243448'),spaceAfter=2,wordWrap='CJK'),
  'issuer_name':ParagraphStyle('issuer_name',fontName='Helvetica-Bold',fontSize=11,leading=15,textColor=HexColor('#243448'),spaceAfter=3,wordWrap='CJK'),
 }
 def p(value,style='body'):return Paragraph(escape(str(value)),styles[style])
 def decorate(c,doc):
  c.setFillColor(HexColor('#101d31'));c.rect(0,690,612,102,fill=1,stroke=0)
  c.setFillColor(HexColor('#ffffff'));c.setFont('Helvetica-Bold',20);c.drawString(42,748,'BLACK MOUNTAIN')
  c.setFillColor(HexColor('#acd8fb'));c.setFont('Helvetica',12);c.drawString(42,726,'TECHNOLOGIES')
  c.setFillColor(HexColor('#597086'));c.setFont('Helvetica',9);c.drawString(42,39,'michael@blackmountaintechnologies.ca  |  blackmountaintech.ca')
  c.drawRightString(570,39,str(doc.page))
  c.setTitle(('SAMPLE - ' if sample else '')+'BMT payment receipt '+number)
 doc=SimpleDocTemplate(out,pagesize=(612,792),leftMargin=42,rightMargin=42,topMargin=126,bottomMargin=64,invariant=1)
 story=[p('PAYMENT RECEIPT','title'),p(number,'small')]
 if sample:story.append(p('SAMPLE - NOT A PAYMENT RECORD','label'))
 story.append(Spacer(1,10))
 issuer=[p('FROM','label'),p(ISSUER_NAME,'issuer_name'),p('Black Mountain Technologies','issuer'),p(LEGAL_ENTITY,'issuer'),p('CRA business number: '+BUSINESS_NUMBER,'issuer'),p('BC incorporation: '+INCORPORATION_NUMBER,'issuer'),p(ISSUER_LOCATION,'issuer')]
 client=[p('RECEIVED FROM','label'),p(lead.get('company',''),'name')]
 client_name=data.get('receipt_client_name') or lead.get('contact','')
 client_location=data.get('receipt_client_location') or lead.get('location','')
 if client_name:client.append(p(client_name))
 email=data.get('email') or lead.get('email','')
 if email:client.append(p(email,'small'))
 if client_location:client.append(p(client_location))
 parties=Table([[issuer,client]],colWidths=[264,264],hAlign='LEFT',splitInRow=1)
 parties.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),16),('TOPPADDING',(0,0),(-1,-1),0),('BOTTOMPADDING',(0,0),(-1,-1),0)]))
 story.extend([parties,Spacer(1,16)])
 box=Table([[p('AMOUNT RECEIVED','label')],[p('${:,.2f} USD'.format(amount),'amount')]],colWidths=[528])
 box.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),HexColor('#eaf3fb')),('LEFTPADDING',(0,0),(-1,-1),20),('RIGHTPADDING',(0,0),(-1,-1),20),('TOPPADDING',(0,0),(-1,0),16),('BOTTOMPADDING',(0,-1),(-1,-1),16)]))
 story.append(box)
 description='Advertising management - first 30-day period'+(' (50% deposit)' if amount==1500 else '')
 story.extend([Spacer(1,16),p(description,'name'),Spacer(1,8)])
 rows=[[p(label,'small'),p(value)] for label,value in [('Payment option',plan),('Payment method','Stripe'),('Payment confirmed',when.strftime('%B %-d, %Y at %H:%M UTC')),('Payment reference',data['payment_reference'])]]
 detail=Table(rows,colWidths=[140,388],hAlign='LEFT')
 detail.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),12),('TOPPADDING',(0,0),(-1,-1),3),('BOTTOMPADDING',(0,0),(-1,-1),6)]))
 story.extend([detail,Spacer(1,14)])
 balance='Remaining management balance: $1,500.00 USD, due after six qualified leads.' if amount==1500 else 'Management fee paid in full: $3,000.00 USD. Remaining management balance: $0.00 USD.'
 story.append(KeepTogether([p(balance),p('Meta ad spend is paid separately to Meta and is not included in this receipt.','small')]))
 story.extend([Spacer(1,15),p('BMT-issued payment receipt from Black Mountain Technologies. A separate Stripe payment receipt will also be provided once the payment has been processed and received.','small')])
 doc.build(story,onFirstPage=decorate,onLaterPages=decorate)
 return dict(filename=('SAMPLE_' if sample else '')+number+'.pdf',body=out.getvalue(),number=number,amount=amount)
