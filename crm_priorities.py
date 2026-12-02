"""Recorded CRM activity and a small, deterministic daily operating plan.

Conversion rates and the Vision ramp are planning assumptions, never measured
conversion results. This module does not send, schedule, or update any lead.
"""
import calendar
import json
import math
import re
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import urlparse

import crm_store as store
from crm_stats import LOCAL

RATES = dict(booking_rate=.05, show_rate=.75, close_rate=.30)
VISION_GROSS = (25, 10, 20, 30, 40, 60, 80, 100, 125, 150, 200, 300)
DEFAULTS = dict(enabled=True, target_clients=25, target_date='2027-01-31',
                push_time='04:45', daily_focus='', weekly_focus='',
                monthly_focus='', follow_vision=True)


def _now(value=None):
    if value is None:
        return datetime.now(timezone.utc).astimezone(LOCAL)
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=LOCAL)).astimezone(LOCAL)
    if isinstance(value, date):
        return datetime.combine(value, time(), LOCAL)
    raise ValueError('Use a date or datetime for the plan.')


def schema(con):
    con.execute('''CREATE TABLE IF NOT EXISTS crm_priority_settings (
        id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL,
        revision INTEGER NOT NULL, started_on TEXT NOT NULL, updated_at TEXT NOT NULL)''')
    con.execute('''CREATE TABLE IF NOT EXISTS crm_priority_quotas (
        horizon TEXT NOT NULL, period TEXT NOT NULL, goal TEXT NOT NULL,
        data TEXT NOT NULL, created_at TEXT NOT NULL,
        PRIMARY KEY(horizon,period,goal))''')


def _settings(con, instant):
    schema(con)
    row = con.execute('SELECT * FROM crm_priority_settings WHERE id=1').fetchone()
    if not row:
        con.execute('INSERT OR IGNORE INTO crm_priority_settings VALUES(1,?,?,?,?)',
                    (json.dumps(DEFAULTS), 0, instant.date().isoformat(), store.now()))
        row = con.execute('SELECT * FROM crm_priority_settings WHERE id=1').fetchone()
    return row, {**DEFAULTS, **json.loads(row['data'])}


def config(now=None):
    """Lightweight scheduler settings; does not read CRM activity."""
    with store.connect() as con:
        row, settings = _settings(con, _now(now))
        return dict(revision=row['revision'], settings=settings)


def _validate(value, previous):
    if not isinstance(value, dict) or set(value) - set(DEFAULTS):
        raise ValueError('Check the priority settings.')
    result = {**previous, **value}
    if type(result['enabled']) is not bool or type(result['follow_vision']) is not bool:
        raise ValueError('Check the daily push and Vision settings.')
    if type(result['target_clients']) is not int or not 1 <= result['target_clients'] <= 100000:
        raise ValueError('Choose a client target from 1 to 100,000.')
    try:
        target = date.fromisoformat(result['target_date'])
        if target.isoformat() != result['target_date'] or not 2026 <= target.year <= 2035:
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError('Choose a target date from 2026 through 2035.')
    push = result['push_time']
    if not isinstance(push, str) or not re.fullmatch(r'\d{2}:\d{2}', push):
        raise ValueError('Choose a daily push time as HH:MM.')
    try:
        time.fromisoformat(push)
    except ValueError:
        raise ValueError('Choose a valid daily push time.')
    for key in ('daily_focus', 'weekly_focus', 'monthly_focus'):
        if not isinstance(result[key], str) or len(result[key]) > 160:
            raise ValueError('Keep each focus under 160 characters.')
        if any(ord(c) < 32 or 127 <= ord(c) <= 159 or c in '\u2028\u2029' for c in result[key]):
            raise ValueError('Keep each focus on one line without control characters.')
        result[key] = result[key].strip()
    changed = any(key in value and value[key] != previous[key]
                  for key in ('target_clients', 'target_date'))
    if changed and value.get('follow_vision') is not True:
        result['follow_vision'] = False
    return result


def save(payload):
    if (not isinstance(payload, dict) or set(payload) - {'revision', 'settings'}
            or type(payload.get('revision')) is not int or payload['revision'] < 0):
        raise ValueError('Reload the priorities before saving.')
    instant = _now()
    with store.connect() as con:
        schema(con)
        con.execute('BEGIN IMMEDIATE')
        row, previous = _settings(con, instant)
        if payload['revision'] != row['revision']:
            raise store.Conflict('These priorities changed elsewhere. Reload before saving.')
        settings = _validate(payload.get('settings'), previous)
        con.execute('UPDATE crm_priority_settings SET data=?,revision=revision+1,updated_at=? WHERE id=1',
                    (json.dumps(settings), store.now()))
    return read(instant)


def vision_milestones():
    active = 0
    result = []
    for month, gross in enumerate(VISION_GROSS, 1):
        active = active * .98 + gross
        result.append(dict(target_clients=math.ceil(active - 1e-9),
                           target_date=date(2027, month, calendar.monthrange(2027, month)[1]).isoformat(),
                           label=date(2027, month, 1).strftime('%B %Y'),
                           gross_new_clients=gross, projected_active_clients=round(active, 6),
                           planning_churn=.02))
    return result


def _goal(settings, today):
    if not settings['follow_vision']:
        return dict(target_clients=settings['target_clients'], target_date=settings['target_date'],
                    label='Manual goal', source='manual')
    milestones = vision_milestones()
    selected = next((m for m in milestones if m['target_date'] >= today.isoformat()), milestones[-1])
    return dict(target_clients=selected['target_clients'], target_date=selected['target_date'],
                label=selected['label'] + ' Vision milestone', source='vision')


def _rows(con, table):
    exists = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    return [dict(r) for r in con.execute('SELECT * FROM ' + table)] if exists else []


def _object(value):
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError):
        return {}


def _day(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        if len(value) == 10:
            return date.fromisoformat(value)
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return stamp.astimezone(LOCAL).date() if stamp.tzinfo else None
    except ValueError:
        return None


def _stamp(value):
    try:
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return stamp if stamp.tzinfo else None
    except (ValueError, TypeError, AttributeError):
        return None


def _normal(value):
    return re.sub(r'[^a-z0-9]', '', str(value).lower().replace('&', 'and'))


def _identities(leads, profiles):
    """Join known duplicate company/contact identities, rather than sales-log rows."""
    parent = {l['id']: l['id'] for l in leads}
    seen = {}

    def find(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    for lead in leads:
        number = re.sub(r'\D', '', lead.get('phone') or '')
        if len(number) == 11 and number.startswith('1'):
            number = number[1:]
        host = (urlparse(lead.get('website') or '').hostname or '').lower().removeprefix('www.')
        keys = [('company', _normal(lead['company']) + '|' + _normal(lead.get('location', '')))]
        if number:
            keys.append(('phone', number))
        if host:
            keys.append(('website', host))
        reference = profiles.get(lead['id'], {}).get('payment_reference')
        if reference:
            keys.append(('payment', str(reference).strip()))
        for key in keys:
            if key in seen:
                parent[find(lead['id'])] = find(seen[key])
            else:
                seen[key] = lead['id']
    return {key: find(key) for key in parent}


def _activity(con, instant):
    today = instant.date()
    all_leads = _rows(con, 'crm_leads')
    leads = [l for l in all_leads if not l.get('is_test') and l.get('stage') != 'Test'
             and not re.match(r'^TEST(?:\s|[—:-])', l['company'], re.I)]
    by_id = {l['id']: l for l in leads}
    profiles = {r['lead_id']: _object(r['data']) for r in _rows(con, 'crm_customer_profiles')}
    closes = {r['lead_id']: _object(r['data']) for r in _rows(con, 'crm_sales_close')}
    entities = _identities(leads, profiles)
    paying, unverified = {}, 0
    for lead in leads:
        if lead['status'] != 'Won':
            continue
        profile, close = profiles.get(lead['id'], {}), closes.get(lead['id'], {})
        paid = _day(profile.get('paid_at')) or _day(close.get('payment_confirmed'))
        confirmed = paid is not None or bool(close.get('payment_confirmed') and close.get('payment_reference'))
        if not confirmed:
            unverified += 1
            continue
        if paid and paid > today:
            continue
        key = entities[lead['id']]
        if key not in paying or (paid and (paying[key] is None or paid < paying[key])):
            paying[key] = paid
    calls = [_day(r['created_at']) for r in _rows(con, 'crm_call_events')
             if r['lead_id'] in by_id and _stamp(r['created_at']) and _stamp(r['created_at']) <= instant]
    bookings = {}
    for row in _rows(con, 'crm_stats_bookings'):
        if row['lead_id'] in by_id:
            stamp = _stamp(row['created_at'])
            if stamp and stamp <= instant:
                key = entities[row['lead_id']]
                bookings[key] = min(bookings.get(key, stamp), stamp)
    for lead in leads:
        stamp = _stamp(lead.get('booked_at'))
        if stamp and stamp <= instant:
            key = entities[lead['id']]
            bookings[key] = min(bookings.get(key, stamp), stamp)
    booked_days = [value.astimezone(LOCAL).date() for value in bookings.values()]
    test_names = {_normal(l['company']) for l in all_leads if l.get('is_test') or l.get('stage') == 'Test'}
    held = [_day(r['day']) for r in _rows(con, 'crm_stats_discovery')
            if r['outcome'] != 'No-show' and _normal(r['company']) not in test_names
            and not re.match(r'^TEST(?:\s|[—:-])', r['company'], re.I)
            and _day(r['day']) and _day(r['day']) <= today]
    upcoming = {}
    for lead in leads:
        if lead['status'] != 'Call booked':
            continue
        stamp = _stamp(store.appointment_start(lead))
        if stamp and stamp >= instant:
            key = entities[lead['id']]
            upcoming[key] = min(upcoming.get(key, stamp), stamp)
    followups = []
    for lead in leads:
        if (lead['stage'] not in ('Outreach', 'Archived') and lead['status'] not in ('Won', 'Lost', 'Call booked')
                and (lead.get('follow_up') or lead['status'] == 'Follow-up')):
            followups.append(_day(lead.get('follow_up')) or today)
    return dict(paying=paying, unverified_won=unverified, calls=calls, bookings=booked_days,
                held=held, upcoming=list(upcoming.values()), followups=followups)


def _weekdays(first, last):
    if last < first:
        return 0
    return sum((first + timedelta(days=n)).weekday() < 5 for n in range((last-first).days + 1))


def _prefix(value):
    return 'BMT: ' + re.sub(r'^BMT:\s*', '', value.strip(), flags=re.I)


def _quota(horizon, period, goal, proposed, freeze):
    if not freeze:
        return proposed
    signature = json.dumps({k: goal[k] for k in ('target_clients','target_date','source')}, sort_keys=True)
    with store.connect() as con:
        schema(con)
        key = (horizon, period, signature)
        row = con.execute('SELECT data FROM crm_priority_quotas WHERE horizon=? AND period=? AND goal=?', key).fetchone()
        if not row:
            con.execute('INSERT OR IGNORE INTO crm_priority_quotas VALUES(?,?,?,?,?)',
                        (*key, json.dumps(proposed), store.now()))
            row = con.execute('SELECT data FROM crm_priority_quotas WHERE horizon=? AND period=? AND goal=?', key).fetchone()
        return json.loads(row['data'])


def _build(now=None):
    instant = _now(now)
    today = instant.date()
    with store.connect() as con:
        row, settings = _settings(con, instant)
        if not con.in_transaction:
            con.execute('BEGIN')
        activity = _activity(con, instant)
        revision = row['revision']
    goal = _goal(settings, today)
    deadline = date.fromisoformat(goal['target_date'])
    remaining = max(0, goal['target_clients'] - len(activity['paying']))
    upcoming = [s for s in activity['upcoming'] if s.astimezone(LOCAL).date() <= deadline]
    needed_bookings = max(0, math.ceil(remaining / (RATES['show_rate'] * RATES['close_rate'])) - len(upcoming))
    remaining_days = _weekdays(today, deadline)
    monday = today - timedelta(days=today.weekday())
    month_first = today.replace(day=1)
    windows = dict(today=(today, today), tomorrow=(today+timedelta(days=1), today+timedelta(days=1)),
                   week=(monday, monday+timedelta(days=6)),
                   month=(month_first, today.replace(day=calendar.monthrange(today.year, today.month)[1])))
    periods = {}
    for name, (first, last) in windows.items():
        available = _weekdays(max(today, first), min(last, deadline))
        share = available / remaining_days if remaining_days else 0
        additional_bookings = math.ceil(needed_bookings * share - 1e-9)
        actual = lambda values: sum(first <= value <= last for value in values if value)
        actual_calls, actual_bookings = actual(activity['calls']), actual(activity['bookings'])
        actual_clients = actual(activity['paying'].values())
        quota = _quota(name, first.isoformat(), goal,
                       dict(target_bookings=actual_bookings+additional_bookings,
                            target_calls=actual_calls+math.ceil(additional_bookings/RATES['booking_rate']),
                            target_clients=actual_clients+math.ceil(remaining*share-1e-9)),
                       first <= today <= last)
        target_calls, target_bookings, target_clients = (quota[k] for k in ('target_calls','target_bookings','target_clients'))
        gap_calls, gap_bookings = max(0,target_calls-actual_calls), max(0,target_bookings-actual_bookings)
        due_calls = sum(first <= s.astimezone(LOCAL).date() <= last for s in activity['upcoming'])
        due_followups = sum(value <= last for value in activity['followups'])
        focus = settings['daily_focus' if name in ('today', 'tomorrow') else name+'ly_focus']
        if not remaining:
            main = f'Protect service and follow-through for the {len(activity["paying"])} confirmed paying clients.'
        elif deadline < today:
            main = f'Recover the overdue {goal["target_date"]} client milestone: {remaining} more confirmed paying clients needed. Review the current sales pipeline.'
        elif remaining_days == 0:
            main = f'Work the current sales pipeline and review the {goal["target_date"]} deadline: {remaining} paying clients still needed. No calling weekdays remain.'
        elif needed_bookings == 0 or (target_bookings > 0 and actual_bookings >= target_bookings):
            main = f'Convert the booked sales pipeline toward {goal["target_clients"]} paying clients by {goal["target_date"]}.'
        elif gap_calls:
            main = f'Aim for {gap_calls} more calls and {gap_bookings} more bookings toward {goal["target_clients"]} paying clients by {goal["target_date"]}.'
        elif gap_bookings:
            main = f'Progress the current pipeline toward {gap_bookings} more bookings. Review the {actual_calls} calls already logged toward {goal["target_date"]}.'
        else:
            main = f'Prepare the next weekday calling block toward {goal["target_clients"]} paying clients by {goal["target_date"]}.'
        followup_words = f'{due_followups} due follow-up' + ('' if due_followups == 1 else 's')
        if due_calls:
            due_support = f'Prepare and complete {due_calls} booked sales call' + ('' if due_calls == 1 else 's')
            due_support += (' and handle '+followup_words if due_followups else '') + '.'
        else:
            due_support = 'Complete '+followup_words+'.' if due_followups else ''
        fallback = ('Practise the sales call for 20 minutes. Review one concern to handle better.'
                    if name in ('today','tomorrow') else
                    'Review this week’s calls and sales meetings. Improve the weakest step for next week.'
                    if name == 'week' else
                    'Review client results, retention and capacity. Decide what to delegate next.')
        support = focus or due_support or fallback
        periods[name] = dict(period=first.isoformat(), label={'today':'Today','tomorrow':'Tomorrow','week':'This week','month':'This month'}[name],
                             target_calls=target_calls, actual_calls=actual_calls, gap_calls=gap_calls,
                             target_bookings=target_bookings, actual_bookings=actual_bookings, gap_bookings=gap_bookings,
                             target_clients=target_clients, actual_clients=actual_clients, gap_clients=max(0,target_clients-actual_clients),
                             quota_basis='Fixed at first build: recorded period activity plus remaining planned pace. A new goal or period resets it.',
                             actual_held=actual(activity['held']), upcoming_sales_calls=due_calls, due_followups=due_followups,
                             tasks=[dict(key='main',text=_prefix(main)),dict(key='support',text=_prefix(support))])
    metrics = dict(paying_clients=len(activity['paying']), remaining_clients=remaining,
                   unverified_won=activity['unverified_won'], upcoming_booked_calls=len(upcoming),
                   remaining_booking_gap=needed_bookings, remaining_weekdays=remaining_days,
                   overdue=deadline < today and remaining > 0,
                   paying_basis='Distinct non-test Won customers with recorded initial-payment evidence. Recurring payment and retention status are not tracked.',
                   held_basis='Manually recorded discovery calls other than No-show. Closed does not establish payment.')
    return dict(revision=revision, settings=settings, metrics=metrics, periods=periods,
                effective_goal=goal, vision_milestones=vision_milestones(),
                assumptions={**RATES,'basis':'Planning assumptions, not measured conversion rates.'},
                plan_date=today.isoformat(), generated_at=instant.astimezone(timezone.utc).isoformat(), timezone='America/Vancouver')


def read(now=None):
    return _build(now)


def plan(now=None):
    result = _build(now)
    return dict(plan_date=result['plan_date'], periods={
        key: dict(period=value['period'],tasks=value['tasks']) for key,value in result['periods'].items()})
