"""Stage an individually approved CRM draft in an Instantly lead list for verification."""
import hashlib
import json
import os
import re

import requests

import crm_instantly as provider

API = provider.API


def configured():
    return bool(os.environ.get('INSTANTLY_API_KEY', '').strip() and
                os.environ.get('INSTANTLY_STAGING_LIST_ID', '').strip())


def verification_enabled():
    return os.environ.get('INSTANTLY_PAID_VERIFICATION', '').strip().casefold() == 'true'


def campaign_variables(draft):
    steps = draft.get('steps', [])
    if not 4 <= len(steps) <= 6 or not draft.get('subject'):
        raise ValueError('Staging requires a subject, an introduction and three to five follow-ups.')
    if any(step.get('step') != index or not (step.get('body') or '').strip() for index, step in enumerate(steps)):
        raise ValueError('Each sequence step needs a complete email, in order.')
    values = {'bmt_subject': draft['subject'], 'bmt_intro': steps[0]['body']}
    values.update({'bmt_followup_' + str(index): step['body'] for index, step in enumerate(steps[1:], 1)})
    return values


def matches(row, draft):
    values = row.get('payload') or {}
    return isinstance(values, dict) and all(values.get(key) == value for key, value in campaign_variables(draft).items())


def reconcile_draft(draft):
    """A lost acknowledgement triggers a read. Never repeat a potentially billable write."""
    list_id = os.environ['INSTANTLY_STAGING_LIST_ID'].strip()
    key = os.environ['INSTANTLY_API_KEY'].strip()
    email = draft['email'].strip().casefold()
    try:
        result = provider._read('/leads/list', {'list_id': list_id, 'contacts': [email], 'limit': 2}, key)
    except provider.InstantlyError as exc:
        return {'status': 'uncertain', 'detail': str(exc)}
    rows = result.get('items')
    if rows == []:
        return {'status': 'uncertain', 'detail': 'Import is unconfirmed. Instantly has no matching record in this list.'}
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict) or result.get('next_starting_after'):
        return {'status': 'uncertain', 'detail': 'Could not confirm a single matching lead in the staging list.'}
    row = rows[0]
    if (row.get('email') or '').casefold() != email or row.get('list_id') != list_id or not row.get('id'):
        return {'status': 'uncertain', 'detail': 'The returned lead does not match the staging list.'}
    if not matches(row, draft):
        return {'status': 'skipped', 'detail': 'The saved provider copy differs from the approved draft.'}
    return {'status': 'uploaded', 'detail': 'The exact draft was found in the Instantly list.'}


def stage_draft(draft):
    """Import one lead into a list; the provider's verification job runs asynchronously."""
    if not configured():
        raise ValueError('Connect an Instantly API key and staging list first.')
    if not verification_enabled():
        raise ValueError('Credit-based verification is disabled.')
    key = os.environ['INSTANTLY_API_KEY'].strip()
    list_id = os.environ['INSTANTLY_STAGING_LIST_ID'].strip()
    email = draft['email'].strip().casefold()
    if not re.fullmatch(r'[^\s@<>;,]+@[^\s@<>;,]+\.[^\s@<>;,]+', email):
        raise ValueError('A valid business email address is required for staging.')
    lead = {'email': email, 'custom_variables': campaign_variables(draft)}
    if draft.get('company'):
        lead['company_name'] = draft['company']
    payload = {'list_id': list_id, 'leads': [lead], 'verify_leads_on_import': True,
               'skip_if_in_workspace': True}
    fingerprint = json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()
    payload['idempotency_key'] = 'bmt-stage-' + hashlib.sha256(fingerprint).hexdigest()
    try:
        response = requests.post(API + '/leads/add', headers={'Authorization': 'Bearer ' + key},
                                 json=payload, timeout=(5, 25), allow_redirects=False)
    except requests.RequestException:
        return {'status': 'uncertain', 'detail': 'Instantly did not confirm the import. The CRM will check the staging list.'}
    if response.status_code in (401, 402, 403, 429):
        retry = str(response.headers.get('Retry-After', ''))
        return {'status': 'deferred', 'detail': 'Instantly declined the import (HTTP %d).' % response.status_code,
                'retry_after': max(60, int(retry)) if retry.isdigit() else 1800}
    if response.status_code != 200:
        return {'status': 'uncertain', 'detail': 'Instantly could not confirm staging (HTTP %d).' % response.status_code}
    try:
        data = response.json()
    except ValueError:
        data = None
    if isinstance(data, dict) and data.get('status') == 'success' and data.get('total_sent') == 1:
        created = data.get('created_leads') or []
        if data.get('leads_uploaded') == 1 and isinstance(created, list) and len(created) == 1:
            item = created[0]
            if (isinstance(item, dict) and item.get('index') == 0 and item.get('id') and
                    (not item.get('email') or item['email'].casefold() == email)):
                return {'status': 'uploaded', 'detail': 'Staged in the lead list. Email verification was requested.'}
        reasons = (('in_blocklist', 'Blocked in Instantly.'), ('invalid_email_count', 'Invalid email address.'),
                   ('incomplete_count', 'Incomplete lead.'), ('duplicated_leads', 'Already in this list.'),
                   ('duplicate_email_count', 'Duplicate email.'), ('skipped_count', 'Already in this workspace.'))
        if data.get('leads_uploaded') == 0:
            for field, explanation in reasons:
                if data.get(field) == 1:
                    return {'status': 'skipped', 'detail': explanation}
    return {'status': 'uncertain', 'detail': 'Instantly returned an unrecognized import result.'}
