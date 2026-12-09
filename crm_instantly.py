"""Read-only, campaign-scoped adapter for Instantly's v2 API."""
import os
import re
import time
from uuid import NAMESPACE_URL, uuid5
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr
from html.parser import HTMLParser
from urllib.parse import quote

import requests


API = 'https://api.instantly.ai/api/v2'


class InstantlyError(Exception):
    def __init__(self, message, retry_after=0):
        super().__init__(message)
        self.retry_after = retry_after


def configured():
    return bool(os.environ.get('INSTANTLY_API_KEY', '').strip() and
                os.environ.get('INSTANTLY_CAMPAIGN_ID', '').strip())


def _settings():
    if not configured():
        raise InstantlyError('Instantly requires an API key and a campaign ID.')
    return os.environ['INSTANTLY_API_KEY'].strip(), os.environ['INSTANTLY_CAMPAIGN_ID'].strip()


def _read(path, params, key, expected=dict, optional=False):
    options = dict(headers={'Authorization': 'Bearer ' + key}, timeout=(5, 25), allow_redirects=False)
    try:
        # Instantly's list-leads endpoint accepts filters in a POST body; it only reads.
        if path == '/leads/list':
            response = requests.post(API + path, json=params, **options)
        else:
            response = requests.get(API + path, params=params, **options)
    except requests.RequestException:
        raise InstantlyError('Instantly could not be reached.') from None
    if response.status_code == 429:
        retry = response.headers.get('Retry-After', '')
        raise InstantlyError('Instantly rate limit reached.', int(retry) if retry.isdigit() else 60)
    if optional and response.status_code in (403, 404):
        return None
    if response.status_code == 402:
        raise InstantlyError('The current Instantly plan does not permit this request.')
    if response.status_code in (401, 403):
        raise InstantlyError('Instantly denied read access. Check the API key and its scopes.')
    if response.status_code != 200:
        raise InstantlyError('Instantly returned HTTP %d.' % response.status_code)
    try:
        data = response.json()
    except ValueError:
        raise InstantlyError('Instantly returned an invalid response.') from None
    if not isinstance(data, expected):
        if optional:
            return None
        raise InstantlyError('Instantly returned an unexpected response.')
    return data


def _pages(path, params, key):
    seen = set()
    while True:
        data = _read(path, params, key)
        items = data.get('items')
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise InstantlyError('Instantly returned an invalid page.')
        yield items
        cursor = data.get('next_starting_after')
        if not cursor:
            return
        if not isinstance(cursor, str) or cursor in seen:
            raise InstantlyError('Instantly returned an invalid continuation cursor.')
        seen.add(cursor)
        params = dict(params, starting_after=cursor)
        if path == '/emails':
            time.sleep(3.1)  # The list-email endpoint permits 20 requests per minute.


def _utc(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError('A timestamp with a time zone is required.')
    return value.astimezone(timezone.utc)


def _iso(value):
    return value.isoformat().replace('+00:00', 'Z')


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.hidden = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get('class') or '').lower().split()
        if tag in ('script', 'style', 'head', 'blockquote') or any(v in classes for v in ('gmail_quote', 'yahoo_quoted')):
            self.hidden.append(tag)
        elif self.hidden and tag == self.hidden[-1]:
            self.hidden.append(tag)
        elif tag in ('br', 'p', 'div', 'li') and not self.hidden:
            self.text.append('\n')

    def handle_endtag(self, tag):
        if self.hidden and tag == self.hidden[-1]:
            self.hidden.pop()

    def handle_data(self, data):
        if not self.hidden:
            self.text.append(data)


def _plain_body(row):
    body = row.get('body') or {}
    if body.get('text'):
        return body['text'].strip()
    if body.get('html'):
        parser = _PlainText()
        parser.feed(body['html'])
        return ''.join(parser.text).strip()
    return (row.get('content_preview') or '').strip()


def _normalize(row, scope):
    if row.get('campaign_id') != scope or row.get('ue_type') not in (1, 2, 3):
        return None
    if not row.get('id'):
        raise InstantlyError('Instantly returned an email with no ID.')
    try:
        created = _utc(row['timestamp_created'])
        occurred = _utc(row.get('timestamp_email') or created)
    except (KeyError, ValueError, TypeError):
        raise InstantlyError('Instantly returned an email with an invalid timestamp.') from None
    direction = row['ue_type']
    email = row.get('lead')
    if not email:
        address = row.get('from_address_email') if direction == 2 else row.get('to_address_email_list')
        email = parseaddr((address or '').split(',')[0])[1]
    step = None
    if direction == 1:
        # Instantly can supply an opaque step ID instead of a sequence position.
        raw_step = str(row.get('step') or '')
        match = re.fullmatch(r'([1-9][0-9]*)', raw_step)
        if match and not row.get('subsequence_id'):
            step = int(match.group(1)) - 1
        kind = ('initial' if step == 0 else 'followup') if step is not None else 'sent_unknown'
    elif direction == 2:
        kind = 'auto_reply' if row.get('is_auto_reply') == 1 else 'reply'
    else:
        kind = 'manual'
    return {
        'id': row['id'], 'campaign_id': scope, 'email': (email or '').strip().lower(),
        'lead_id': row.get('lead_id'), 'mailbox': (row.get('eaccount') or '').lower(),
        'created_at': _iso(created), 'occurred_at': _iso(occurred), 'kind': kind, 'step': step,
        'subject': row.get('subject') or '', 'body': _plain_body(row),
        'thread_id': row.get('thread_id'), 'interest_status': row.get('i_status'),
    }


def iter_campaign_pages(since, until):
    """Return normalized pages for a fixed creation-time window, replaying its left edge.

    The consumer upserts message IDs, and commits its checkpoint only after iteration
    finishes. New provider arrivals are queried by creation time even when mail was
    sent earlier, and scheduled-but-unsent messages are excluded.
    """
    key, scope = _settings()
    start, end = _utc(since), _utc(until)
    if start >= end:
        raise ValueError('The start of the sync window must precede its end.')
    params = {'campaign_id': scope, 'min_timestamp_created': _iso(start - timedelta(seconds=1)),
              'max_timestamp_created': _iso(end), 'sort_order': 'asc', 'mode': 'emode_all',
              'latest_of_thread': 'false', 'preview_only': 'false', 'limit': 100}
    for rows in _pages('/emails', params, key):
        yield [event for event in (_normalize(row, scope) for row in rows) if event is not None]


def delivery_summary():
    """Read assigned mailbox settings. Caps are provider settings, not remaining slots."""
    key, scope = _settings()
    campaign = _read('/campaigns/' + quote(scope, safe=''), {}, key)
    if campaign.get('id') != scope:
        raise InstantlyError('Instantly returned an unexpected campaign.')
    assigned = {s.lower() for s in campaign.get('email_list') or []}
    tags = set(campaign.get('email_tag_list') or [])
    mailboxes = {}
    if assigned or tags:
        for rows in _pages('/accounts', {'limit': 100, 'include_tags': 'true'}, key):
            for row in rows:
                email = (row.get('email') or '').lower()
                if email and (email in assigned or any(t.get('id') in tags for t in row.get('tags') or [])):
                    mailboxes[email] = {'email': email, 'daily_limit': row.get('daily_limit'),
                                        'status': row.get('status'), 'warmup_status': row.get('warmup_status'),
                                        'warmup_score': row.get('stat_warmup_score')}
    try:
        created_at = _iso(_utc(campaign.get('timestamp_created')))
    except (TypeError, ValueError):
        created_at = None
    return {'campaign_id': scope, 'status': campaign.get('status'), 'created_at': created_at,
            'campaign_schedule': campaign.get('campaign_schedule'), 'sequences': campaign.get('sequences'),
            'stop_on_auto_reply': campaign.get('stop_on_auto_reply'),
            'prioritize_new_leads': campaign.get('prioritize_new_leads'),
            'daily_max_leads': campaign.get('daily_max_leads'),
            'daily_limit': campaign.get('daily_limit'), 'stop_on_reply': campaign.get('stop_on_reply'),
            'mailboxes': [mailboxes[email] for email in sorted(mailboxes)],
            'complete': assigned.issubset(mailboxes)}


def delivery_counts(since, until, *, all_campaigns=False):
    """Campaign sends and first contacts over a caller-defined, timezone-aware interval.

    Instantly accepts full ISO bounds. A Vancouver day can overlap two UTC analytics
    buckets, so sum the filtered rows instead of selecting one UTC date by name.
    """
    key, scope = _settings()
    start, end = _utc(since), _utc(until)
    if end <= start:
        return None
    params = {'start_date': _iso(start), 'end_date': _iso(end - timedelta(microseconds=1))}
    if not all_campaigns:
        params['campaign_id'] = scope
    rows = _read('/campaigns/analytics/daily', params, key, expected=list, optional=True)
    if rows == [] and all_campaigns:
        return {'total': 0, 'initial': 0, 'followup': 0}
    if not rows:
        return None
    sent, initial = 0, 0
    dates = set()
    for row in rows:
        if not isinstance(row, dict):
            return None
        date = row.get('date')
        a, b = row.get('sent'), row.get('new_leads_contacted')
        if (not isinstance(date, str) or date in dates or type(a) is not int or
                type(b) is not int or not 0 <= b <= a):
            return None
        if not start.date().isoformat() <= date <= (end - timedelta(microseconds=1)).date().isoformat():
            return None
        dates.add(date)
        sent += a
        initial += b
    return {'total': sent, 'initial': initial, 'followup': sent - initial}


def workspace_allowance(now):
    """Read the workspace contact allowance and conservatively reserve monthly sends.

    A rolling 31-day count covers every possible monthly renewal window, including
    annual billing. Billing and all-campaign analytics are only fetched for dispatch.
    """
    key, _ = _settings()
    data = _read('/workspace-billing/plan-details', {}, key)
    plans = data.get('subscriptions') or {}
    plan = plans.get('outreach') or {}
    caps = {'pid_g_v1': 5000, 'pid_g_v2': 5000, 'pid_hg_v1': 125000,
            'pid_hg_v2': 125000, 'pid_ls_v1': 500000}
    monthly = caps.get(plan.get('product_id'))
    limit, used = plan.get('total_lead_limit'), plan.get('current_lead_count')
    if monthly is None or type(limit) is not int or type(used) is not int or min(limit, used) < 0:
        raise InstantlyError('Cannot confirm the workspace subscription and contact allowance.')
    totals = delivery_counts(_utc(now) - timedelta(days=31), now, all_campaigns=True)
    if totals is None:
        raise InstantlyError('Cannot confirm the last 31 days of workspace sending volume.')
    return {'plan': plan.get('plan_name') or '', 'contact_limit': limit, 'contacts_used': used,
            'contact_slots': max(0, limit - used), 'monthly_limit': monthly, 'rolling_31d_sent': totals['total'],
            'remaining_sends': max(0, monthly - totals['total'])}


def iter_stop_pages():
    """Reconcile the campaign's current bounce/unsubscribe states against the CRM.

    List-leads has no changed-since filter, so a sweep queries just those two statuses.
    timestamp_updated indicates when Instantly last updated the lead, not necessarily
    the exact bounce time. The stable event ID makes repeated sweeps idempotent.
    """
    key, scope = _settings()
    for kind, status, query in (('bounce', -1, 'FILTER_VAL_BOUNCED'),
                                ('unsubscribe', -2, 'FILTER_VAL_UNSUBSCRIBED')):
        params = {'campaign': scope, 'filter': query, 'limit': 100}
        for rows in _pages('/leads/list', params, key):
            events = []
            for row in rows:
                email = (row.get('email') or '').strip().casefold()
                if row.get('campaign') != scope or row.get('status') != status or not email:
                    continue
                if not row.get('id'):
                    raise InstantlyError('Instantly returned a lead with no ID.')
                try:
                    when = _iso(_utc(row['timestamp_updated']))
                except (KeyError, TypeError, ValueError):
                    raise InstantlyError('Instantly returned an invalid lead update timestamp.') from None
                uid = uuid5(NAMESPACE_URL, '/'.join((scope, row['id'], kind, email)))
                events.append({'id': 'instantly-status-' + str(uid), 'campaign_id': scope,
                               'lead_id': row['id'], 'email': email, 'kind': kind,
                               'created_at': when, 'occurred_at': when, 'step': None, 'mailbox': None})
            yield events
