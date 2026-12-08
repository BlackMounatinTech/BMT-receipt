"""Prospect-scoped presentation inputs and stripped, persistent project photos."""
import base64,binascii,json,math,re,uuid,warnings
from io import BytesIO
from PIL import Image,ImageOps,UnidentifiedImageError
import crm_store as store
EXAMPLE_CLOSE_PERCENT=100/3
DEFAULTS=dict(job_low=5000,job_high=10000,opportunities_low=6,opportunities_high=6,close_percent=EXAMPLE_CLOSE_PERCENT,basis='illustrative')

def eligible(lid):
 from crm_sales_call import read,is_sales_test
 r=read(lid);l=r['lead']
 if not is_sales_test(l) and (l['is_test'] or l['status'] not in ('Call booked','Won') or not l['call_start_utc']):raise ValueError('Choose a booked prospect for a company presentation.')
 return r

def schema(c):
 c.execute('CREATE TABLE IF NOT EXISTS crm_presentation_settings(lead_id INTEGER PRIMARY KEY REFERENCES crm_leads(id),settings TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 0)')
 c.execute('CREATE TABLE IF NOT EXISTS crm_presentation_photos(id TEXT PRIMARY KEY,lead_id INTEGER NOT NULL REFERENCES crm_leads(id),image BLOB NOT NULL,source_url TEXT NOT NULL,caption TEXT NOT NULL,created_at TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 1)')
 c.execute('CREATE TABLE IF NOT EXISTS crm_presentation_hero(lead_id INTEGER PRIMARY KEY REFERENCES crm_leads(id),photo_id TEXT NOT NULL)')
 if 'service' not in {r[1] for r in c.execute('PRAGMA table_info(crm_presentation_photos)')}:
  c.execute("ALTER TABLE crm_presentation_photos ADD COLUMN service TEXT NOT NULL DEFAULT ''")

def dimensions(raw):
 with Image.open(BytesIO(raw)) as im:return im.size

def high_resolution(width,height):return min(width,height)>=800 and max(width,height)>=1200

def read(lid):
 eligible(lid)
 with store.connect() as c:
  schema(c);r=c.execute('SELECT * FROM crm_presentation_settings WHERE lead_id=?',(lid,)).fetchone()
  photos=[]
  for row in c.execute('SELECT id,source_url,caption,created_at,service,image FROM crm_presentation_photos WHERE lead_id=? AND active=1 ORDER BY CASE WHEN id=(SELECT photo_id FROM crm_presentation_hero WHERE lead_id=?) THEN 0 ELSE 1 END,created_at,id',(lid,lid)):
   p=dict(row);p['width'],p['height']=dimensions(p.pop('image'));p['creative_ready']=high_resolution(p['width'],p['height']);p['url']=f'/api/leads/{lid}/presentation-photos/{p["id"]}';photos.append(p)
  settings={**DEFAULTS,**(json.loads(r['settings']) if r else {}), 'opportunities_low':6,'opportunities_high':6,'close_percent':EXAMPLE_CLOSE_PERCENT}
  return dict(settings=settings,revision=r['revision'] if r else 0,photos=photos)

def save(lid,p):
 eligible(lid)
 if not isinstance(p,dict) or type(p.get('revision')) is not int or not isinstance(p.get('settings'),dict):raise ValueError('Reload presentation settings before saving.')
 s=p['settings']
 if set(s)!=set(DEFAULTS) or s['basis'] not in ('illustrative','confirmed'):raise ValueError('Check the example inputs.')
 for k in set(DEFAULTS)-{'basis'}:
  v=s[k]
  if type(v) not in (int,float) or not math.isfinite(v) or v<0 or v>(100 if k=='close_percent' else 1000 if k.startswith('opportunities') else 10000000):raise ValueError('Use valid positive example amounts.')
 if not s['job_low'] or s['job_high']<s['job_low'] or s['opportunities_high']<s['opportunities_low']:raise ValueError('Check the low and high ranges.')
 if any(s[k]!=int(s[k]) for k in ('opportunities_low','opportunities_high')):raise ValueError('Use whole numbers of opportunities.')
 if s['opportunities_low']!=6 or s['opportunities_high']!=6 or not math.isclose(s['close_percent'],EXAMPLE_CLOSE_PERCENT,rel_tol=0,abs_tol=1e-10):raise ValueError('This presentation uses two illustrative jobs from six qualified leads. Reload the example inputs.')
 with store.connect() as c:
  schema(c);c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT revision FROM crm_presentation_settings WHERE lead_id=?',(lid,)).fetchone();rev=r['revision'] if r else 0
  if rev!=p['revision']:raise store.Conflict('Presentation inputs changed elsewhere. Reload before saving.')
  c.execute('INSERT OR REPLACE INTO crm_presentation_settings VALUES(?,?,?)',(lid,json.dumps(s),rev+1))
 return read(lid)

def prepare_photo(p):
 from crm_booked_research import url,text
 if not isinstance(p,dict):raise ValueError('Provide a project photo.')
 source=url(p.get('source_url',''));caption=text(p.get('caption',''),180);service=text(p.get('service',''),80)
 if not source or not caption:raise ValueError('Add the company photo source and a short project description.')
 try:
  raw=base64.b64decode(p.get('image_base64',''),validate=True)
  if not 20<len(raw)<=3000000:raise ValueError('Use an image under 3 MB.')
  with warnings.catch_warnings():
   warnings.simplefilter('error',Image.DecompressionBombWarning)
   im=Image.open(BytesIO(raw))
   if im.format not in ('JPEG','PNG','WEBP') or im.width*im.height>30000000 or not high_resolution(im.width,im.height):raise ValueError('Use a high-resolution project photo: at least 800 pixels on the short side and 1,200 on the long side. Do not enlarge a thumbnail.')
   im=ImageOps.exif_transpose(im).convert('RGB')
   # A long panorama must retain its short side: a blanket 1600px thumbnail
   # could turn an accepted 3200x800 image into an unusable 1600x400 image.
   short,long=min(im.size),max(im.size)
   scale=max(min(1,1600/long),800/short,1200/long)
   if scale<1:im=im.resize(tuple(min(n,math.ceil(n*scale)) for n in im.size),Image.Resampling.LANCZOS)
   if not high_resolution(*im.size):raise ValueError('The processed photo must retain at least 800 by 1,200 pixels.')
   for quality in (88,80,70,60):
    out=BytesIO();im.save(out,'JPEG',quality=quality)
    if out.tell()<=3000000:break
   else:raise ValueError('The processed photo is too large. Use a cropped high-resolution project photo under 3 MB.')
 except (binascii.Error,UnidentifiedImageError,OSError,Image.DecompressionBombError,Image.DecompressionBombWarning,TypeError):raise ValueError('Use a valid JPG, PNG or WebP project photo.') from None
 return dict(image=out.getvalue(),source_url=source,caption=caption,service=service)

def insert_photo(c,lid,p,replace=False):
 schema(c)
 # Identical repeated worker submissions do not create duplicate assets.
 old=c.execute('SELECT id FROM crm_presentation_photos WHERE lead_id=? AND image=? AND active=1',(lid,p['image'])).fetchone()
 if old:
  if replace:
   c.execute('UPDATE crm_presentation_photos SET active=0 WHERE lead_id=? AND id<>?',(lid,old['id']))
   c.execute('UPDATE crm_presentation_photos SET service=? WHERE id=?',(p.get('service',''),old['id']))
   c.execute('INSERT OR REPLACE INTO crm_presentation_hero VALUES(?,?)',(lid,old['id']))
  return old['id']
 if replace:c.execute('UPDATE crm_presentation_photos SET active=0 WHERE lead_id=?',(lid,))
 if c.execute('SELECT count(*) FROM crm_presentation_photos WHERE lead_id=? AND active=1',(lid,)).fetchone()[0]>=3:raise ValueError('Keep up to three project photos. Remove one before adding another.')
 pid=uuid.uuid4().hex;c.execute('INSERT INTO crm_presentation_photos(id,lead_id,image,source_url,caption,created_at,active,service) VALUES(?,?,?,?,?,?,1,?)',(pid,lid,p['image'],p['source_url'],p['caption'],store.now(),p.get('service','')))
 c.execute('INSERT OR REPLACE INTO crm_presentation_hero VALUES(?,?)' if replace else 'INSERT OR IGNORE INTO crm_presentation_hero VALUES(?,?)',(lid,pid));return pid

def add_photo(lid,p):
 eligible(lid);clean=prepare_photo(p)
 with store.connect() as c:
  c.execute('BEGIN IMMEDIATE');insert_photo(c,lid,clean)
 return read(lid)

def remove_photo(lid,pid):
 eligible(lid)
 if not isinstance(pid,str) or not re.fullmatch(r'[a-f0-9]{32}',pid):raise ValueError('Choose a saved project photo.')
 with store.connect() as c:
  schema(c);c.execute('UPDATE crm_presentation_photos SET active=0 WHERE lead_id=? AND id=?',(lid,pid))
 return read(lid)

def select_photo(lid,pid):
 eligible(lid)
 with store.connect() as c:
  schema(c)
  if not c.execute('SELECT 1 FROM crm_presentation_photos WHERE lead_id=? AND id=? AND active=1',(lid,pid)).fetchone():raise LookupError('Photo not found for this prospect.')
  c.execute('INSERT OR REPLACE INTO crm_presentation_hero VALUES(?,?)',(lid,pid))
 return read(lid)

def photo(lid,pid,*,for_booking=False):
 if not for_booking:eligible(lid)
 with store.connect() as c:
  if for_booking:
   from crm_booked_research import company
   company(c,lid,for_booking=True)
  schema(c)
  r=c.execute('''SELECT p.image FROM crm_presentation_photos p JOIN crm_leads l ON l.id=p.lead_id
   WHERE p.lead_id=? AND p.id=? AND (p.active=1 OR (? AND l.booking_photo_id=p.id))''',(lid,pid,not for_booking)).fetchone()
  if not r:raise LookupError('Photo not found for this prospect.')
  return BytesIO(r['image'])
