"""Prepare BMT's typed e-signature while keeping all client fields untouched."""
import hashlib,io
from functools import lru_cache
from datetime import datetime
from zoneinfo import ZoneInfo

@lru_cache(maxsize=128)
def prepare(template,meeting_date):
 from pypdf import PdfReader,PdfWriter
 from pypdf.generic import NameObject,DictionaryObject,TextStringObject,NumberObject,ArrayObject,ByteStringObject
 writer=PdfWriter();writer.clone_document_from_reader(PdfReader(io.BytesIO(template)))
 acro=writer.root_object['/AcroForm'];font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica'),NameObject('/Encoding'):NameObject('/WinAnsiEncoding')})
 dr=acro.get('/DR',DictionaryObject());fonts=dr.get('/Font',DictionaryObject());fonts[NameObject('/Helvetica')]=writer._add_object(font);dr[NameObject('/Font')]=fonts;acro[NameObject('/DR')]=dr
 fields={ref.get_object().get('/T'):ref.get_object() for ref in acro['/Fields']}
 for name in ('bmt_signature','bmt_signed_date'):
  field=fields[name];field[NameObject('/Ff')]=NumberObject(1);field[NameObject('/FT')]=NameObject('/Tx');field[NameObject('/DA')]=TextStringObject('/Helvetica 12 Tf 0.09 0.176 0.251 rg' if name=='bmt_signature' else '/Helvetica 9 Tf 0.09 0.176 0.251 rg')
 fields['bmt_signature'][NameObject('/TU')]=TextStringObject('BMT e-signature (typed): Michael MacKrell')
 # The source has separate copies of signature widgets; use canonical fields.
 refs={ref.get_object().get('/T'):ref for ref in acro['/Fields']}
 for page in writer.pages:
  if '/Annots' in page:
   page[NameObject('/Annots')]=ArrayObject([refs.get(ref.get_object().get('/T'),ref) for ref in page['/Annots']])
 writer.update_page_form_field_values(list(writer.pages),{'bmt_signature':'Michael MacKrell','bmt_signed_date':meeting_date},auto_regenerate=False)
 digest=hashlib.sha256(template+meeting_date.encode()).digest()[:16];writer._ID=ArrayObject([ByteStringObject(digest),ByteStringObject(digest)])
 out=io.BytesIO();writer.write(out);return out.getvalue()

def meeting_day(lead):
 from crm_appointments import ZONES
 zone=lead.get('lead_timezone') or ZONES.get(lead.get('call_zone')) or 'Etc/GMT+7'
 try:tz=ZoneInfo(zone)
 except (ValueError,KeyError):tz=ZoneInfo('Etc/GMT+7')
 instant=datetime.fromisoformat(lead['call_start_utc']) if lead.get('call_start_utc') and not lead.get('is_test') else datetime.now(tz)
 return instant.astimezone(tz).date().isoformat()
