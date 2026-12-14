"""Customer-facing sales appointment confirmations and reminders."""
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
DIRT_WORKS_SITE = 'https://blackmountaindirtworks.net/'
ASSETS = Path(__file__).with_name('sales_assets')
PROOF_IMAGE = 'bmdw-messenger-creative.png'
BACKGROUND = ('I started Black Mountain Dirtworks, my construction company, about four years ago. '
              'I went to Home Depot, bought a shovel and a rake, and handed out 2,500 door hangers I ordered off of VistaPrint. '
              'I was relentless about getting those cards on doors. As the company grew, targeted Facebook and Instagram '
              'advertising became one of the main ways we found work.')
WINTERS = ('Winters on Vancouver Island slow down our concrete and excavation work. That’s when I started '
           'Black Mountain Technologies to take what we’d learned running our own ads and help other contractors '
           'bring in more of their bread-and-butter jobs.')
PROOF = ('Here’s what one 60-day stretch looked like for us. From March 22 through May 20, 2026, '
         'we spent CA$1,520.11 on targeted Meta ads. During those same 60 days, we sent 27 quotes totaling CA$388,917.18.')
OUR_AD = ('Here’s one of the ads we ran for our own company. We used a photo of a foundation we dug, '
          'listed our service area and the services we provide, and gave homeowners a simple way to reach us.')

# Discovery answers can contain entire conversations. Only a recognizable trade term
# from an answer is suitable for public ad copy; never copy the note into an email.
PROJECT_TERM = re.compile(
    r'\b(?:(?:custom|stamped|decorative|cedar|concrete|paver|asphalt|wood|vinyl|metal|covered)\s+){0,2}'
    r'(?:patio covers?|retaining walls?|kitchen remodel(?:s|ing)?|bathroom remodel(?:s|ing)?|'
    r'land clearing|site prep(?:aration)?|landscap(?:e design|ing)|excavation|grading|'
    r'foundation(?:s| repair)?|drainage|septic systems?|driveways?|walkways?|pergolas?|patios?|decks?|'
    r'fenc(?:es?|ing)|roofing|siding|paving|concrete flatwork|pool installation|demolition|concrete)\b', re.I)

HEADLINES = (
    (r'\bwalkways?\b', 'Thinking about a new walkway?'),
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
    if focus.casefold() == 'concrete':
        return bool(re.search(r'\bconcrete\b', photo_service, re.I))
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
        # An accepted booking keeps the pictured job even if a later research run
        # archives it. A blank selection means the operator booked without a photo.
        pinned = lead.get('booking_photo_id')
        criterion = 'p.active=1' if pinned is None else 'p.id=?'
        args = (lead['id'],) if pinned is None else (lead['id'], pinned)
        candidate_photos = con.execute(f'''
            SELECT p.id,p.image,p.service,p.caption,p.source_url FROM crm_presentation_photos p
            LEFT JOIN crm_presentation_hero h ON h.lead_id=p.lead_id AND h.photo_id=p.id
            WHERE p.lead_id=? AND {criterion}
            ORDER BY (h.photo_id IS NOT NULL) DESC,p.created_at,p.id''', args)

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
        if focus and lead.get('booking_photo_id') is None:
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
    lines = '<br>'.join(escape(line) for line in text.splitlines())
    return f'<p style="margin:0 0 16px">{lines}</p>'


def booking_message(lead, stamp, kind='confirmation', *, con=None, for_delivery=False):
    """Return a JSON-safe preview, or a MIME-ready email with its related images.

    Pass the current DB connection when called under a booking transaction.
    The recipient version uses Content-IDs; CRM photo URLs are preview-only.
    """
    if kind not in ('confirmation', 'reminder'):
        raise ValueError('Choose a booking confirmation or a reminder.')
    lead = dict(lead)
    if kind == 'confirmation' and lead.get('booking_mode') == 'zoom':
        from crm_booking_email import confirmation
        return confirmation(lead, stamp, for_delivery=for_delivery)
    contact = (str(lead.get('contact') or '').strip() or 'there').split()[0]
    host = public_phrase(lead.get('booking_host_name')) or 'Michael'
    day = stamp.split(',', 1)[0]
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
        instructions = 'Click that link at the time of our meeting and it’ll take you straight to Zoom.'
        join_text = f'{url}\n{instructions}'
        join_html = f'<p><a href="{escape(url, quote=True)}">{escape(url)}</a><br>{instructions}</p>'
    else:
        callback = display_phone(lead.get('booking_phone') or lead.get('phone'))
        if not callback:
            raise ValueError('Add a callback number before sending the phone appointment.')
        title = f'{host} will call you'
        caller = 'I’ll' if host == 'Michael' else f'{host} will'
        booking = f'Our phone call is on {stamp}. {caller} call you at {callback}.'
        join_text = join_html = ''
    subject = ('Reminder · ' + title + ' · ' + stamp if reminder else
               f'{stamp} · An ad idea for {company}')
    greeting = f'Hey {contact},'
    text = [greeting, booking]
    html = [paragraph(greeting), paragraph(booking)]
    if join_text:
        text.append(join_text)
        html.append(join_html)
    images = []

    def add_paragraph(value):
        text.append(value)
        html.append(paragraph(value))

    if reminder:
        add_paragraph('We’ll talk through the ad idea in my earlier email and the kinds of projects you’d like more of.')
    else:
        if con is None:
            with store.connect() as connection:
                return booking_message(lead, stamp, kind, con=connection, for_delivery=for_delivery)
        service, area, photo = customer_material(con, lead)
        base = public_phrase(lead.get('location'))
        add_paragraph(f'An ad I put together for {company}')
        if photo:
            add_paragraph('I picked this photo from your project work. Here’s how I’d use it in an ad.')
            src = f'/api/leads/{lead["id"]}/presentation-photos/{photo["id"]}'
            if for_delivery:
                cid = f'project-{photo["id"]}@blackmountaintech.ca'
                src = 'cid:' + cid
                images.append((cid, 'project.jpg', 'jpeg', email_jpeg(BytesIO(photo['image']))))
            html.append(image_tag(src, public_phrase(photo['caption'], 180) or f'A project from {company}', 480))

        headline = headline_for(service) or 'Have a project in mind? Let’s talk.'
        service_line = f'We can help with {service.lower()}' if service else 'We can help with your next project'
        if area:
            service_line += f' in {area}'
        elif base:
            service_line += f'. We’re based in {base}'
        add_paragraph(f'{headline} {service_line}. Send us a photo of what you’ve got and we’ll get in touch about a quote.')
        audience = f'people around {area}' if area else 'people in the towns you want to work in'
        current_space = 'their current patio' if 'patio' in service.lower() else 'the project site'
        add_paragraph(f'I’d start by showing that ad to {audience}. When someone responds, I’d ask for their address, '
                      f'a photo of {current_space}, when they’d like the project done, and whether they have a budget '
                      'set aside for it. That gives you a chance to see which projects fit your crew before you spend '
                      'an afternoon driving out to quote.')
        ask, hear = ('I’m going to ask', 'I’d like') if host == 'Michael' else ('we’ll ask', 'We’d like')
        add_paragraph(f'On our call, {ask} you a few questions about your company so we can put together an '
                      f'advertising strategy that makes sense for you. {hear} to hear which areas you want to work in, '
                      'what kinds of jobs you’d like more of, where those jobs come from now, and how much more work '
                      'your crew can take on.')
        for section in ('A little bit about me', BACKGROUND, WINTERS, PROOF, OUR_AD):
            add_paragraph(section)
        proof_src = '/sales-presentation/assets/' + PROOF_IMAGE
        if for_delivery:
            proof_id = 'dirt-works-ad@blackmountaintech.ca'
            proof_src = 'cid:' + proof_id
            images.append((proof_id, 'dirt-works-ad.jpg', 'jpeg', proof_jpeg()))
        html.append(image_tag(proof_src, 'Black Mountain Dirt Works’ foundation excavation ad', 440))
        add_paragraph(f'That’s the playbook we’ve developed at Dirtworks, and it’s something we could put to work '
                      f'for {company} as well. The ad above is one place I’d start. When we talk {day}, '
                      'I’d like to hear which project you’d most like to see come through your phone next. '
                      'That’s the one I’d build the campaign around.')
    signoff = f'Talk {day},\nMichael MacKrell\nOwner, Black Mountain Dirt Works & Black Mountain Technologies'
    text.append(f'{signoff}\nBlack Mountain Dirt Works · {DIRT_WORKS_SITE}\nBlack Mountain Technologies · {SITE}')
    html.append(escape(signoff).replace('\n', '<br>') + '<br>' +
                f'<a href="{DIRT_WORKS_SITE}">Black Mountain Dirt Works</a> · '
                f'<a href="{SITE}">Black Mountain Technologies</a>')
    body_html = ('<html><body><div style="max-width:540px;font:16px/1.5 Arial,Helvetica,sans-serif;'
                 'color:#202521">' + ''.join(html) + '</div></body></html>')
    result = dict(to=lead['email'], subject=subject, body='\n\n'.join(text), html=body_html)
    if for_delivery:
        result['inline_images'] = images
    return result


phone_message = booking_message  # Existing phone preview callers.
