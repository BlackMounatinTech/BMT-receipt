"""Prepare CRM-local contractor email drafts. Preparation never enrolls or sends."""
import json
import os
import re
from datetime import date, datetime, timedelta
from itertools import islice
from urllib.parse import urlparse

from crm_calling import phone_key
from crm_outreach_intelligence import normalize_state
from crm_phone_email import DIRT_WORKS_SITE, PROJECT_TERM, PROOF, SITE, headline_for, public_phrase


DEFAULT_FOLLOWUPS = 3
FOLLOWUP_DAYS = (3, 4, 5, 7, 10)
SIGNATURE = f'Michael MacKrell\nBlack Mountain Technologies · {SITE}\nBlack Mountain Dirt Works · {DIRT_WORKS_SITE}'
EMAIL = re.compile(r"[^\s@<>,;:]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+\Z")


def _check_count(count):
    if type(count) is not int or not 3 <= count <= 5:
        raise ValueError('Choose three, four, or five follow-ups.')


def next_followup_date(last_sent, completed_followups, followup_count=DEFAULT_FOLLOWUPS, *, stopped=False):
    """Anchor each wait to the actual previous send in the campaign's time zone."""
    _check_count(followup_count)
    if type(completed_followups) is not int or completed_followups < 0:
        raise ValueError('Use the number of follow-ups already sent.')
    if stopped or completed_followups >= followup_count or not last_sent:
        return None
    current = last_sent.date() if isinstance(last_sent, datetime) else last_sent
    if isinstance(current, str):
        current = date.fromisoformat(current[:10])
    return current + timedelta(days=FOLLOWUP_DAYS[completed_followups])


def _domain(url):
    try:
        parsed = urlparse(url or '')
        if parsed.scheme in ('http', 'https') and not parsed.username and not parsed.password:
            return (parsed.hostname or '').lower().removeprefix('www.')
    except ValueError:
        pass
    return ''


def _identity(row):
    keys = set()
    if row.get('email'):
        keys.add(('email', row['email'].strip().casefold()))
    domain = _domain(row.get('website'))
    if domain and domain not in ('facebook.com', 'm.facebook.com', 'instagram.com', 'linktr.ee', 'yelp.com', 'google.com', 'maps.app.goo.gl'):
        keys.add(('domain', domain))
    phone = phone_key(row.get('phone') or '')
    if len(phone) >= 10:
        keys.add(('phone', phone))
    if row.get('company') and row.get('location'):
        keys.add(('company', row['company'].strip().casefold(), row['location'].strip().casefold()))
    return keys


def _object(value):
    try:
        value = json.loads(value or '{}')
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _us_location(location):
    # Match a state on an address boundary; do not interpret "Portland" as "OR".
    parts = [p.strip() for p in re.split(r',', location or '') if p.strip()]
    if parts and parts[-1].lower() in ('usa', 'us', 'u.s.', 'u.s.a.', 'united states', 'united states of america'):
        parts.pop()
    if len(parts) < 2:
        return False
    state = re.sub(r'\s+\d{5}(?:-\d{4})?$', '', parts[-1])
    return normalize_state(state) is not None


def _project(services):
    if not isinstance(services, list):
        return ''
    for value in services:
        match = PROJECT_TERM.search(public_phrase(value))
        if match:
            return match.group(0).lower()
    return ''


def _report_material(raw_report):
    report = _object(raw_report)
    company = report.get('company') or {}
    if not _us_location(company.get('location')):
        return None
    source = next((s for s in company.get('sources', []) if _domain(s.get('url')) and s.get('observation')), None)
    project = _project(company.get('services'))
    area = next((a for a in (public_phrase(v, 100) for v in company.get('service_areas', [])) if a), '')
    if not (source and project and area):
        return None
    ad = report.get('ads') or {}
    url = ad.get('source_url', '')
    verified_ad = (ad.get('status') == 'running' and ad.get('ad_ids') and
                   _domain(url) == 'facebook.com' and urlparse(url).path.rstrip('/') == '/ads/library')
    intro = 'I came across one of your Meta ads and saw' if verified_ad else 'I saw'
    opening = f'{intro} that you offer {project} in {area}.'
    headline = (headline_for(project) or f'Looking for {project}?').rstrip('?')
    tip = (f'I’d give that service its own ad with a job photo. I’d try something like '
           f'“{headline} in {area}? Send us your address and a photo of the project and we’ll talk through your options.”')
    return dict(project=project, source_url=url if verified_ad else source['url'],
                evidence_kind='Meta ad' if verified_ad else 'Company research', opening=opening, tip=tip)


def _social_material(row):
    qualification = _object(row.get('qualification'))
    review = _object(row.get('message_review'))
    if (qualification.get('country') != 'USA' or not normalize_state(qualification.get('us_state'))
            or qualification.get('review_result') != 'pass' or review.get('grounded') is not True
            or row.get('source_type') != 'ad_issue' or not _domain(row.get('ad_url'))):
        return None
    # These are the independently reviewed public lines, never the private research notes.
    opening = public_phrase(review.get('observation'), 500)
    tip = public_phrase(review.get('approach'), 500)
    project = public_phrase(row.get('trade'), 80).lower()
    if not (opening and tip and project):
        return None
    return dict(project=project, source_url=row['ad_url'], evidence_kind='Reviewed ad',
                opening=opening.rstrip('.!?') + '.', tip=tip.rstrip('.!?') + '.')


def _draft(lead, material, count, report):
    company = public_phrase(lead['company'], 180)
    contact = public_phrase(lead['contact'], 100).split()
    greeting = f"Hey {contact[0] if contact else company + ' team'},"
    postal_address = ' '.join(os.environ.get('BMT_OUTREACH_POSTAL_ADDRESS', '').split())
    signature = '\n'.join(v for v in (SIGNATURE, postal_address, 'Prefer I stop emailing? Reply “unsubscribe.”') if v)
    subject = f'An ad idea for {company}'
    proof = ('We specialize in targeted Facebook and Instagram advertising for contractors, '
             'and we own a contracting company ourselves, Black Mountain Dirt Works. ' + PROOF)
    ask = ('If you want more of those jobs on the calendar, are you open to a quick call in the next '
           f'couple of days? I can walk you through how I’d run that campaign for {company}.')
    intro = '\n\n'.join((greeting, material['opening'], material['tip'], proof, ask, signature))
    followups = (
        'Is that the kind of work you want more of right now, or would you pick a different service?',
        'One detail I’d put on the inquiry form is when the homeowner wants to start. That gives you a way to prioritize the calls that fit your schedule. Would that be useful for your crew?',
        'Which towns would you most like to book work in? I can show you how I’d tailor that ad to one of them.',
        'What would make an inquiry worth calling back for you? I’d use that answer to decide what to ask homeowners before passing them to your team.',
        f'Is there a job you’d like to use as the example? I can talk through what the headline and photo could look like for {company}.',
    )
    steps = [dict(step=0, delay_days=0, subject=subject, body=intro)]
    for index, message in enumerate(followups[:count], 1):
        if index == count:
            message += ' I’ll leave it here unless you’d like to pick this up.'
        steps.append(dict(step=index, delay_days=FOLLOWUP_DAYS[index - 1],
                          subject='Re: ' + subject, body='\n\n'.join((greeting, message, signature))))
    mailbox = lead['email'].strip().casefold()
    sources = _object(report).get('company', {}).get('sources', [])
    address_pattern = re.compile(r'(?<![\w.+@-])' + re.escape(mailbox) + r'(?![\w.@-])', re.I)
    address_source = material.get('email_source_url') or next((s['url'] for s in sources if _domain(s.get('url')) and
                           address_pattern.search(s.get('observation') or '')), '')
    return dict(lead_id=lead['id'], company=company, phone=lead['phone'], email=mailbox,
                email_verification='pending', email_source='Published research source' if address_source else 'CRM lead email',
                email_source_url=address_source, planned_date=material.get('planned_date'),
                email_domain_matches_website=_domain(lead['website']) == mailbox.split('@')[-1],
                source_url=material['source_url'], evidence_kind=material['evidence_kind'],
                subject=subject, body=intro, steps=steps)


_COMMERCIAL_STOP = re.compile(
    r"\b(?:(?:do not|don't|never|stop) (?:send (?:us |me )?(?:any )?(?:more )?(?:sales |marketing |cold )?e-?mails?"
    r"|e-?mail(?:ing)?|contact(?:ing)?\b(?! (?:us |me |them |him |her )?(?:by (?:telephone|phone)|on (?:the |their )?phone|via (?:phone|telephone))))"
    r"|no (?:more (?:marketing |cold |sales )?e-?mails?|(?:marketing |cold |sales )e-?mails?|solicitations)\b"
    r"|(?:^|[.!;]\s*|\n)(?:unsubscribe[d]?|opted out)[.! ]*(?:$|\n)"
    r"|(?:requested|asked (?:us |me )?to|please) (?:unsubscribe|remove (?:us|me) from (?:your|the) list)"
    r"|(?:opted out|opt-out) (?:of |from )?(?:all )?(?:outreach|marketing|commercial|e-?mail))",
    re.I,
)


def _historical_stops(con):
    # Legacy profiles sometimes saved a contact restriction in free text. A
    # telephone-only restriction must leave an explicitly invited email eligible.
    statements = con.execute("""SELECT id,need FROM crm_leads WHERE need!=''
        UNION ALL SELECT lead_id,text FROM crm_notes WHERE author!='Email outreach'""")
    return {lead_id for lead_id, text in statements
            if text and _COMMERCIAL_STOP.search(text.replace('’', "'"))}


def _candidates(con, followup_count, excluded_emails, excluded_lead_ids, only_ids, ids_only=False):
    _check_count(followup_count)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    blocked = {('email', e.strip().casefold()) for e in excluded_emails if e}
    blocked_ids = set(excluded_lead_ids) | _historical_stops(con)
    if 'crm_booking_jobs' in tables:
        blocked_ids.update(r[0] for r in con.execute("SELECT DISTINCT lead_id FROM crm_booking_jobs WHERE state!='abandoned'"))
    if 'crm_call_events' in tables:
        blocked_ids.update(r[0] for r in con.execute("SELECT DISTINCT lead_id FROM crm_call_events WHERE outcome='Not interested'"))
    reports = {}
    if 'crm_booked_research' in tables:
        for row in con.execute("SELECT lead_id,report FROM crm_booked_research WHERE report IS NOT NULL ORDER BY finished_at DESC,rowid DESC"):
            reports.setdefault(row['lead_id'], row['report'])
    imported = {}
    if 'crm_email_research_leads' in tables:
        import crm_email_intake
        imported = crm_email_intake.candidate_material(con)
    materials = {}
    unlinked_materials = {}
    if 'crm_ai_prospects' in tables:
        answered = set()
        if 'crm_ai_replies' in tables:
            answered.update(r[0] for r in con.execute("SELECT DISTINCT prospect_id FROM crm_ai_replies WHERE classification!='Auto-reply'"))
        if 'crm_ai_messages' in tables:
            answered.update(r[0] for r in con.execute("SELECT DISTINCT prospect_id FROM crm_ai_messages WHERE direction='inbound' AND classification!='Auto-reply'"))
        for raw in con.execute('SELECT * FROM crm_ai_prospects ORDER BY checked_at DESC,id'):
            row = dict(raw)
            keys = _identity(row)
            if row['lead_id']:
                keys.add(('id', row['lead_id']))
            if (row['id'] in answered or row['state'] == 'stopped'
                    or row.get('conversation_stage') not in (None, '', 'Awaiting reply')):
                blocked.update(keys)
            else:
                material = _social_material(row)
                if material:
                    if row['lead_id']:
                        materials.setdefault(row['lead_id'], material)
                    else:
                        # The social worker may finish its research before the calling-list import.
                        for key in keys:
                            unlinked_materials.setdefault(key, {})[row['id']] = material
    leads = [dict(r) for r in con.execute('SELECT id,company,contact,email,phone,website,location,stage,status,is_test FROM crm_leads ORDER BY id')]
    # A person may appear in multiple lists under different phone numbers or
    # addresses. Connect all known aliases before applying exclusions, including
    # indirect matches and company identities attached to other channels.
    aliases = {}
    def representative(key):
        aliases.setdefault(key, key)
        while aliases[key] != key:
            aliases[key] = aliases[aliases[key]]
            key = aliases[key]
        return key

    for lead in leads:
        batch = imported.get(lead['id']) or {}
        if not lead['email'].strip() and batch.get('email'):
            lead['email'] = batch['email']
        keys = _identity(lead) | {('id', lead['id'])}
        primary = representative(('id', lead['id']))
        for key in keys:
            aliases[representative(key)] = primary
        if (lead['is_test'] or lead['stage'] not in ('Cold', 'Outreach', 'Email research')
                or lead['status'] not in ('New', 'Follow-up', 'Contacted') or lead['id'] in blocked_ids):
            blocked.update(keys)
    excluded_companies = {representative(key) for key in blocked}
    leads.sort(key=lambda lead: ((imported.get(lead['id']) or {}).get('planned_date') or '9999-12-31',
                                 (imported.get(lead['id']) or {}).get('batch_rank') or lead['id']))
    for lead in leads:
        keys = _identity(lead) | {('id', lead['id'])}
        company = representative(('id', lead['id']))
        if (company in excluded_companies or not EMAIL.fullmatch(lead['email'].strip()) or not public_phrase(lead['company'], 180)):
            continue
        batch = imported.get(lead['id'])
        if batch and (batch.get('email') or '').casefold() != lead['email'].strip().casefold():
            continue
        material = batch or materials.get(lead['id']) or _report_material(reports.get(lead['id']))
        if not material:
            matches = {i: m for key in keys for i, m in unlinked_materials.get(key, {}).items()}
            if len(matches) == 1:
                material = next(iter(matches.values()))
        if material:
            excluded_companies.add(company)
            if only_ids is None or lead['id'] in only_ids:
                if ids_only:
                    yield lead['id'], lead['email'].strip().casefold()
                else:
                    yield _draft(lead, material, followup_count, reports.get(lead['id']))


def prepare_candidates(con, *, limit=20, followup_count=DEFAULT_FOLLOWUPS, excluded_emails=(), excluded_lead_ids=(), only_ids=None):
    """Pass only_ids to revalidate a batch against the same full-company deduplication."""
    if type(limit) is not int or limit < 0:
        raise ValueError('Specify a nonnegative draft limit.')
    wanted = None if only_ids is None else set(only_ids)
    return list(islice(_candidates(con, followup_count, excluded_emails, excluded_lead_ids, wanted), limit))


def prepare_candidate(con, lead_id, *, followup_count=DEFAULT_FOLLOWUPS, excluded_emails=(), excluded_lead_ids=()):
    return next(_candidates(con, followup_count, excluded_emails, excluded_lead_ids, {lead_id}), None)


def eligible_contacts(con, lead_ids, excluded_emails=()):
    """Recheck already-enrolled companies at low cost without rebuilding emails."""
    return dict(_candidates(con, DEFAULT_FOLLOWUPS, excluded_emails, (), set(lead_ids), ids_only=True))
