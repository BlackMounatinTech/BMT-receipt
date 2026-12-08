"""Customer-facing sales appointment confirmations and reminders."""
from datetime import date
from functools import lru_cache
from html import escape
from io import BytesIO
import json
from pathlib import Path
import re

from PIL import Image

import crm_presentation_data as presentation
import crm_sales_call
import crm_store as store


SITE = 'https://blackmountaintech.ca'
RESULTS_URL = SITE + '/#results'
ASSETS = Path(__file__).with_name('sales_assets')
PROOF_IMAGE = 'bmdw-messenger-creative.png'
EVIDENCE = json.loads((ASSETS / 'bmdw-sales-proof-evidence.json').read_text())['ad_example']
PROOF_DAYS = (date.fromisoformat(EVIDENCE['period'][1]) - date.fromisoformat(EVIDENCE['period'][0])).days + 1
PROOF = (f'Our foundation excavation ad for Black Mountain Dirt Works started '
         f'{EVIDENCE["conversations"]} Messenger conversations in {PROOF_DAYS} days '
         f'on CA${EVIDENCE["spend"]} in ad spend.')

# Discovery answers can contain entire conversations. Only a recognizable trade term
# from an answer is suitable for public ad copy; never copy the note into an email.
PROJECT_TERM = re.compile(
    r'\b(?:(?:custom|stamped|decorative|cedar|concrete|paver|asphalt|wood|vinyl|metal|covered)\s+){0,2}'
    r'(?:patio covers?|retaining walls?|kitchen remodel(?:s|ing)?|bathroom remodel(?:s|ing)?|'
    r'land clearing|site prep(?:aration)?|landscap(?:e design|ing)|excavation|grading|'
    r'foundation(?:s| repair)?|drainage|septic systems?|driveways?|pergolas?|patios?|decks?|'
    r'fenc(?:es?|ing)|roofing|siding|paving|concrete flatwork|pool installation|demolition|concrete)\b', re.I)

HEADLINES = (
    (r'\b(patio covers?|covered patios?)\b', 'Thinking about covering your patio?'),
    (r'\bdriveways?\b', 'Thinking about a new driveway?'),
    (r'\bretaining walls?\b', 'Need a retaining wall on your property?'),
    (r'\bpatios?\b', 'Planning a new patio?'),
    (r'\bdecks?\b', 'Thinking about a new deck?'),
    (r'\bfenc(?:e|es|ing)\b', 'Planning a new fence?'),
    (r'\bpergolas?\b', 'Thinking about adding a pergola?'),
    (r'\bgrading\b', 'Need your property graded?'),
    (r'\bexcavation\b', 'Have an excavation project in mind?'),
)
MATERIAL_WORDS = set('new larger custom cedar wood timber metal steel asphalt concrete paver '
                     'stamped decorative vinyl residential commercial installation project work '
                     'and or for with on in the of a'.split())


def public_phrase(value, limit=160):
    value = ' '.join(str(value or '').split()).strip(' .;')
    if not value or len(value) > limit or re.search(r'https?://|www\.|@|[<>]', value, re.I):
        return ''
    return value


def project_phrase(value):
    """Keep a short project name for use beneath the ad headline."""
    phrase = public_phrase(value)
    phrase = re.sub(r'^(?:(?:more|larger|bigger|higher[- ]value|high[- ]value)\s+)+', '', phrase, flags=re.I)
    phrase = re.sub(r'\s+(?:projects?|jobs?|work)$', '', phrase, flags=re.I)
    if phrase.lower() in ('work', 'jobs', 'projects', 'your next project'):
        return ''
    return phrase[:1].upper() + phrase[1:]


def headline_for(project):
    return next((title for pattern, title in HEADLINES if re.search(pattern, project, re.I)), '')


def same_project(focus, photo_service):
    if focus.casefold() == photo_service.casefold():
        return True
    wanted, pictured = headline_for(focus), headline_for(photo_service)
    if wanted and pictured:
        return wanted == pictured
    words = {word.rstrip('s') for word in re.findall(r'[a-z]+', focus.lower())} - MATERIAL_WORDS
    return bool(words.intersection(word.rstrip('s') for word in re.findall(r'[a-z]+', photo_service.lower())))


def display_phone(raw):
    raw = str(raw or '').strip()
    digits = re.sub(r'\D', '', raw)
    if len(digits) == 11 and digits.startswith('1'):
        digits = digits[1:]
    if len(digits) == 10:
        return f'({digits[:3]}) {digits[3:6]}-{digits[6:]}'
    return raw


def customer_material(con, lead):
    facts = {}
    answers = {}
    candidate_photos = []
    if lead.get('id'):
        crm_sales_call.schema(con)
        row = con.execute('SELECT data,answers FROM crm_sales_call_facts WHERE lead_id=?', (lead['id'],)).fetchone()
        if row:
            facts, answers = json.loads(row['data']), json.loads(row['answers'])
        presentation.schema(con)
        candidate_photos = con.execute('''
            SELECT p.id,p.image,p.service,p.caption FROM crm_presentation_photos p
            LEFT JOIN crm_presentation_hero h ON h.lead_id=p.lead_id AND h.photo_id=p.id
            WHERE p.lead_id=? AND p.active=1
            ORDER BY (h.photo_id IS NOT NULL) DESC,p.created_at,p.id''', (lead['id'],))

    term = PROJECT_TERM.search(answers.get('ideal_jobs', ''))
    focus = project_phrase(lead.get('booking_project')) or project_phrase(term.group() if term else '')
    photo = None
    for candidate in candidate_photos:
        # Each image was source-checked at upload. Apply the same size gate
        # used by the sales presentation, including for pre-existing images.
        try:
            if not presentation.high_resolution(*presentation.dimensions(candidate['image'])):
                continue
        except (ValueError, OSError):
            continue
        if focus:
            service = project_phrase(candidate['service'])
            if not service:
                term = PROJECT_TERM.search(candidate['caption'] or '')
                service = term.group() if term else ''
            if not service or not same_project(focus, service):
                continue
        photo = candidate
        break
    services = re.split(r'[,;\n]', facts.get('services', ''), maxsplit=1)
    service = focus or project_phrase(photo['service'] if photo else '') or project_phrase(services[0])
    area = (public_phrase(lead.get('booking_area')) or
            public_phrase(re.split(r'[,;\n]', facts.get('service_areas', ''), maxsplit=1)[0]))
    return service, area, photo


def email_jpeg(source):
    with Image.open(source) as image:
        image.thumbnail((850, 850), Image.Resampling.LANCZOS)
        out = BytesIO()
        image.convert('RGB').save(out, format='JPEG', quality=83, optimize=True)
        return out.getvalue()


@lru_cache(maxsize=1)
def proof_jpeg():
    return email_jpeg(ASSETS / PROOF_IMAGE)


def image_tag(src, alt, width):
    return (f'<img src="{escape(src, quote=True)}" alt="{escape(alt, quote=True)}" width="{width}" '
            f'style="display:block;width:100%;max-width:{width}px;height:auto;margin:10px 0">')


def paragraph(text):
    return f'<p style="margin:0 0 16px">{escape(text)}</p>'


def booking_message(lead, stamp, kind='confirmation', *, con=None, for_delivery=False):
    """Return a JSON-safe preview, or a MIME-ready email with its related images.

    Pass the current DB connection when called under a booking transaction.
    The recipient version uses Content-IDs; CRM photo URLs are preview-only.
    """
    if kind not in ('confirmation', 'reminder'):
        raise ValueError('Choose a booking confirmation or a reminder.')
    lead = dict(lead)
    contact = (str(lead.get('contact') or '').strip() or 'there').split()[0]
    host = public_phrase(lead.get('booking_host_name')) or 'Michael'
    signature = 'Michael MacKrell' if host == 'Michael' else host
    company = public_phrase(lead.get('company'), 180) or 'Your company'
    reminder = kind == 'reminder'
    if lead.get('booking_mode') == 'zoom':
        from crm_appointments import valid_zoom
        url = lead.get('zoom_url')
        if not url:
            raise ValueError('Add the Zoom link before sending.')
        valid_zoom(url)
        title = f'Zoom call with {host}'
        booking = f'Our Zoom call is booked for {stamp}.'
        join_text = f'Join the Zoom call: {url}'
        join_html = f'<p><a href="{escape(url, quote=True)}">Join the Zoom call</a></p>'
    else:
        callback = display_phone(lead.get('booking_phone') or lead.get('phone'))
        if not callback:
            raise ValueError('Add a callback number before sending the phone appointment.')
        title = f'{host} will call you'
        booking = f'I’ll call you at {callback} on {stamp}.'
        join_text = join_html = ''
    subject = ('Reminder · ' if reminder else '') + f'{title} · {stamp}'
    greeting = f'Hey {contact},'
    signoff = f'{signature}\nBlack Mountain Technologies\n{SITE}'
    text = [greeting, booking]
    html = [paragraph(greeting), paragraph(booking)]
    if join_text:
        text.append(join_text)
        html.append(join_html)
    images = []
    if reminder:
        agenda = 'We’ll talk through the ad idea in my earlier email and the kinds of projects you’d like more of.'
        text.append(agenda)
        html.append(paragraph(agenda))
    else:
        if con is None:
            with store.connect() as connection:
                return booking_message(lead, stamp, kind, con=connection, for_delivery=for_delivery)
        service, area, photo = customer_material(con, lead)
        base = public_phrase(lead.get('location'))
        description = f'We run Facebook and Instagram ads for contractors. Here’s one idea for {company}.'
        headline = headline_for(service) or 'Have a project in mind? Let’s talk.'
        details = [service] if service else []
        if area:
            details.append(f'Serving {area}')
        elif base:
            details.append(f'Based in {base}')
        detail_line = ' · '.join(details)
        ad_cta = 'Message us with your location and a photo of the space to request a quote.'
        audience = f'people in {area}' if area else 'people in the towns you want to work in'
        strategy = (f'I’d show this ad to {audience}. I’d ask about the project, location, budget and start date '
                    'so you can see which enquiries are worth calling for an estimate.')
        text += [description, '\n'.join(filter(None, (f'Proposed ad for {company}', headline, detail_line, ad_cta))),
                 strategy, 'Our ad showed a foundation dig, named the four local towns we serve, '
                 'and invited people to call or text.', PROOF, f'See the campaign results at {RESULTS_URL}']
        ad = (f'<div style="border:1px solid #d8dcd8;border-radius:6px;padding:16px;margin:0 0 16px">'
              f'<small style="color:#536254">Proposed Facebook ad</small><br><strong>{escape(company)}</strong>'
              f'<p style="margin:12px 0 4px"><b>{escape(headline)}</b></p>')
        if detail_line:
            ad += f'<p style="margin:0 0 8px">{escape(detail_line)}</p>'
        if photo:
            src = f'/api/leads/{lead["id"]}/presentation-photos/{photo["id"]}'
            if for_delivery:
                cid = f'project-{photo["id"]}@blackmountaintech.ca'
                src = 'cid:' + cid
                images.append((cid, 'project.jpg', 'jpeg', email_jpeg(BytesIO(photo['image']))))
            ad += image_tag(src, f'A project from {company}', 480)
        ad += f'<p style="margin:8px 0 0">{escape(ad_cta)}</p></div>'
        proof_src = '/sales-presentation/assets/' + PROOF_IMAGE
        if for_delivery:
            proof_id = 'dirt-works-ad@blackmountaintech.ca'
            proof_src = 'cid:' + proof_id
            images.append((proof_id, 'dirt-works-ad.jpg', 'jpeg', proof_jpeg()))
        html += [paragraph(description), ad, paragraph(strategy),
                 '<strong>One of our own ads</strong>',
                 image_tag(proof_src, 'Black Mountain Dirt Works foundation excavation advertisement', 440),
                 paragraph(PROOF), f'<p style="margin:0 0 16px"><a href="{RESULTS_URL}">See the campaign results</a></p>']
    text.append(signoff)
    html.append(f'{escape(signature)}<br>Black Mountain Technologies<br>'
                f'<a href="{SITE}" style="color:#205b72">blackmountaintech.ca</a>')
    body_html = ('<html><body><div style="max-width:540px;font:16px/1.5 Arial,Helvetica,sans-serif;'
                 'color:#202521">' + ''.join(html) + '</div></body></html>')
    result = dict(to=lead['email'], subject=subject, body='\n\n'.join(text), html=body_html)
    if for_delivery:
        result['inline_images'] = images
    return result


phone_message = booking_message  # Existing phone preview callers.
