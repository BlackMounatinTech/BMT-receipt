"""Michael's approved Zoom booking confirmation, December 14, 2026."""
from html import escape
import os
from urllib.parse import urlsplit


SUBJECT = 'Black Mountain Technologies - Zoom call'
SIGNATURE = ('Michael MacKrell\nBlack Mountain Technologies\n'
             'michael@blackmountaintechnologies.ca\n250-254-2377\nblackmountaintech.ca')
VIDEO_URL = 'https://bmt-receipt.onrender.com/booking-overview'
VIDEO_INTRO = ('Before we meet, here’s a short video explaining how we find and check '
               'potential customers for your business, our pricing, and our guarantee:')


def confirmation(lead, stamp, *, for_delivery=False):
    from crm_appointments import valid_zoom

    zoom = str(lead.get('zoom_url') or '').strip()
    if not zoom:
        raise ValueError('Add the Zoom link before sending.')
    valid_zoom(zoom)
    contact = (str(lead.get('contact') or '').strip() or 'there').split()[0]
    company = ' '.join(str(lead.get('company') or 'your business').split())
    video = os.environ.get('BMT_BOOKING_VIDEO_URL', VIDEO_URL).strip()
    if video:
        parsed = urlsplit(video)
        if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
                or any(char.isspace() for char in video)):
            raise ValueError('Use a full https:// link for the booking video.')

    def paragraph(value, spacing=24):
        return (f'<p style="margin:0 0 {spacing}px">' +
                '<br>'.join(escape(line) for line in value.splitlines()) + '</p>')

    greeting = f'Hey {contact},'
    booking = f'Good speaking with you. We’re booked for {stamp}.'
    text = [greeting, booking, f'Join our Zoom call: {zoom}']
    html = [paragraph(greeting), paragraph(booking),
            '<p style="margin:0 0 28px">Join our Zoom call: '
            f'<a href="{escape(zoom, quote=True)}">{escape(zoom)}</a></p>']
    # The approved project edition is hosted on our public booking overview page.
    if video:
        text.extend([VIDEO_INTRO, f'Watch the quick overview →\n{video}'])
        html.extend([paragraph(VIDEO_INTRO, 16),
                     '<p style="margin:0 0 28px">'
                     f'<a href="{escape(video, quote=True)}">Watch the quick overview →</a></p>'])
    agenda = (f'On our call, we’ll look at the jobs you want, the areas you serve, '
              f'and an advertising plan for {company}.')
    help_text = 'If you need help joining Zoom or need to change the time, just reply here.'
    text.extend([agenda, help_text, 'See you then,', SIGNATURE])
    html.extend([paragraph(agenda), paragraph(help_text, 28), paragraph('See you then,', 16),
                 paragraph(SIGNATURE, 0)])
    result = dict(to=lead['email'], subject=SUBJECT, body='\n\n'.join(text),
                  html=('<html><body><div style="max-width:540px;font:16px/1.5 '
                        'Arial,Helvetica,sans-serif;color:#202521">' + ''.join(html) +
                        '</div></body></html>'))
    if for_delivery:
        result['inline_images'] = []
    return result
