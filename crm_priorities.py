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
from pathlib import Path

import crm_store as store
from zoneinfo import ZoneInfo
from crm_roadmap import RATES, PLAN_START, funnel, monthly_plan

LOCAL = ZoneInfo("America/Vancouver")

PLAN_VERSION = 'frontloaded-capacity-20261202-v3'
MINMAX_PLAN_VERSION = 'period-call-choice-roadmap-20261202-v2'
ACTION_PLAN_VERSION = 'live-priority-action-20261202-v1'
CALLING_CHOICES_MARKER = '_calling_choices_version'
FINANCIAL_CALENDAR_PATH = Path(__file__).with_name('crm_static') / 'roadmap-financials.json'
DIALS_PER_HOUR = 31.25
MEETING_SLOT_MINUTES = 40
BOOKING_TO_PAID_LEAD_DAYS = 7
HELD_TO_PAID_LEAD_DAYS = 3
DEFAULTS = dict(enabled=True, target_clients=25, target_date='2027-01-31',
                push_time='04:45', daily_focus='', weekly_focus='',
                monthly_focus='', follow_vision=True, day_hours=10,
                availability_date='2026-12-03', availability_hours=14,
                daily_min_calls=150, daily_max_calls=300)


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
    con.execute('''CREATE TABLE IF NOT EXISTS crm_priority_plans (
        horizon TEXT NOT NULL, period TEXT NOT NULL, fingerprint TEXT NOT NULL,
        data TEXT NOT NULL, generated_at TEXT NOT NULL,
        PRIMARY KEY(horizon,period,fingerprint))''')


def _settings(con, instant):
    schema(con)
    row = con.execute('SELECT * FROM crm_priority_settings WHERE id=1').fetchone()
    if not row:
        con.execute('INSERT OR IGNORE INTO crm_priority_settings VALUES(1,?,?,?,?)',
                    (json.dumps({**DEFAULTS,CALLING_CHOICES_MARKER:1}), 0, instant.date().isoformat(), store.now()))
        row = con.execute('SELECT * FROM crm_priority_settings WHERE id=1').fetchone()
    data = json.loads(row['data'])
    if not isinstance(data.get(CALLING_CHOICES_MARKER),int) or data[CALLING_CHOICES_MARKER] < 1:
        migrated = {**data,CALLING_CHOICES_MARKER:1}
        legacy_default = data.get('daily_min_calls',150) == 150 and data.get('daily_max_calls',500) == 500
        if legacy_default:
            migrated.update(daily_min_calls=150,daily_max_calls=300)
        con.execute('''UPDATE crm_priority_settings SET data=?,revision=revision+?,updated_at=?
            WHERE id=1 AND revision=? AND data=?''',
            (json.dumps(migrated),int(legacy_default),store.now(),row['revision'],row['data']))
        row = con.execute('SELECT * FROM crm_priority_settings WHERE id=1').fetchone()
        data = json.loads(row['data'])
    return row, {**DEFAULTS, **{k:v for k,v in data.items() if k in DEFAULTS}}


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
    for key in ('day_hours', 'availability_hours'):
        hours = result[key]
        if isinstance(hours, bool) or not isinstance(hours, (int, float)) or not math.isfinite(hours) or not 6 <= hours <= 16:
            raise ValueError('Choose available hours from 6 to 16.')
    for key in ('daily_min_calls', 'daily_max_calls'):
        if type(result[key]) is not int or not 1 <= result[key] <= 100000:
            raise ValueError('Choose daily calling floors from 1 to 100,000.')
    if result['daily_max_calls'] < result['daily_min_calls']:
        raise ValueError('The maximum calling floor must be at least the minimum.')
    try:
        override = date.fromisoformat(result['availability_date'])
        if override.isoformat() != result['availability_date'] or not 2026 <= override.year <= 2035:
            raise ValueError()
    except (TypeError, ValueError):
        raise ValueError('Choose a valid availability date from 2026 through 2035.')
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
        if settings != previous:
            stored = {**json.loads(row['data']),**settings,CALLING_CHOICES_MARKER:1}
            con.execute('UPDATE crm_priority_settings SET data=?,revision=revision+1,updated_at=? WHERE id=1',
                        (json.dumps(stored), store.now()))
    return read(instant)


def vision_milestones():
    """The same retained-client milestones and funnel used by the full roadmap."""
    result = []
    for row in monthly_plan():
        if not row['month_start'].startswith('2027-'):
            continue
        result.append(dict(target_clients=row['target_clients'], target_date=row['target_date'],
                           label=row['label'], gross_new_clients=row['gross_new_clients'],
                           projected_active_clients=row.get('projected_active_clients', row['target_clients']),
                           planning_churn=RATES['churn']))
    return result


def _goal(settings, today, paying=0):
    if not settings['follow_vision']:
        return dict(target_clients=settings['target_clients'], target_date=settings['target_date'],
                    label='Manual goal', source='manual')
    milestones = vision_milestones()
    eligible = [m for m in milestones if m['target_date'] >= today.isoformat()]
    # Completing January early unlocks February; it must not switch off acquisition
    # for the remainder of a month while the annual plan still needs customers.
    selected = next((m for m in eligible if m['target_clients'] > paying),
                    eligible[-1] if eligible else milestones[-1])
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


def _quota(horizon, period, goal, proposed, freeze, settings=None):
    if not freeze:
        return proposed
    settings = settings or DEFAULTS
    signature = json.dumps(dict(version=PLAN_VERSION,
        goal={k: goal[k] for k in ('target_clients','target_date','source')},
        rates=RATES, monthly_plan=[(r['month_start'],r['dials'],r['gross_new_clients'],r['target_clients']) for r in monthly_plan()],
        execution_calendar_version=(_financial_calendar() or {}).get('plan_version') if settings['follow_vision'] else None,
        availability={k:settings[k] for k in
            ('day_hours','availability_date','availability_hours')}), sort_keys=True)
    with store.connect() as con:
        schema(con)
        key = (horizon, period, signature)
        row = con.execute('SELECT data FROM crm_priority_quotas WHERE horizon=? AND period=? AND goal=?', key).fetchone()
        if not row:
            con.execute('INSERT OR IGNORE INTO crm_priority_quotas VALUES(?,?,?,?,?)',
                        (*key, json.dumps(proposed), store.now()))
            row = con.execute('SELECT data FROM crm_priority_quotas WHERE horizon=? AND period=? AND goal=?', key).fetchone()
        return json.loads(row['data'])


def calls_for_bookings(bookings):
    """Expected-volume conversion, never a promise of a booked meeting."""
    return math.ceil(max(0, bookings) / RATES['booking_rate'] - 1e-9)


def _days(first, last):
    return [first + timedelta(days=n) for n in range(max(0, (last-first).days+1))]


def _workload(day, settings, scheduled=0):
    override = day.isoformat() == settings['availability_date']
    hours = float(settings['availability_hours'] if override else settings['day_hours']) if day.weekday() < 5 or override else 0.
    meetings = scheduled*MEETING_SLOT_MINUTES/60
    if not hours:
        return dict(available_hours=0., calling_hours=0., meetings_hours=meetings, follow_up_hours=0.,
                    onboarding_hours=0., prep_hours=0., review_hours=0., break_hours=0.,
                    capacity_calls=0, scheduled_meetings=scheduled, meeting_slot_minutes=MEETING_SLOT_MINUTES, overbooked_hours=round(scheduled*MEETING_SLOT_MINUTES/60, 2))
    # Scheduled meetings are known appointments, not the expected held meetings
    # generated by today's dials. The latter may be held on later dates.
    fixed = dict(meetings_hours=meetings, follow_up_hours=.75, onboarding_hours=1.,
                 prep_hours=.5, review_hours=.5, break_hours=1.25)
    non_calling = sum(fixed.values())
    calling = min(8., max(0., hours-non_calling))
    fixed['onboarding_hours'] += max(0., hours-non_calling-calling)
    return dict(available_hours=hours, calling_hours=round(calling, 2), **fixed,
                capacity_calls=math.floor(calling*DIALS_PER_HOUR+1e-9), scheduled_meetings=scheduled,
                meeting_slot_minutes=MEETING_SLOT_MINUTES,
                overbooked_hours=round(max(0., non_calling-hours), 2))


def _allocated(total, days):
    """Integer monthly volume: earlier workdays carry twice the later weight."""
    if not days:
        return {}
    front = math.ceil(len(days)*.6)
    weights = [2 if index < front else 1 for index in range(len(days))]
    denominator = sum(weights)
    raw = [total*weight/denominator for weight in weights]
    values = [math.floor(value) for value in raw]
    for index in sorted(range(len(days)), key=lambda i: (-(raw[i]-values[i]), i))[:total-sum(values)]:
        values[index] += 1
    return dict(zip(days, values))


def _financial_calendar():
    """Read the workbook's exported execution calendar when it is available.

    The canonical scenario remains a usable fallback before the financial
    workbook is exported. This file is application data, never CRM actuals.
    """
    try:
        payload = json.loads(FINANCIAL_CALENDAR_PATH.read_text())
        if not isinstance(payload, dict) or not isinstance(payload.get('plan_version'), str) or not payload['plan_version']:
            return None
        weeks = payload.get('weeks')
        if not isinstance(weeks, list) or not weeks:
            return None
        for week in weeks:
            start, end = date.fromisoformat(week['start']), date.fromisoformat(week['end'])
            workdays, dials = week['workdays'], week['execution_dials']
            if end < start or isinstance(workdays, bool) or not isinstance(workdays, int) or workdays < 0:
                return None
            if isinstance(dials, bool) or not isinstance(dials, (int, float)) or not math.isfinite(dials) or dials < 0:
                return None
        return payload
    except (OSError, ValueError, TypeError, KeyError):
        return None


def _execution_targets(first, last):
    """Workbook execution dials allocated by calendar-week working-day overlap."""
    calendar = _financial_calendar()
    if calendar is None:
        return None
    total = 0.
    for week in calendar['weeks']:
        start = max(PLAN_START, date.fromisoformat(week['start']))
        end = date.fromisoformat(week['end'])
        overlap = _weekdays(max(first, start), min(last, end))
        if overlap and week['workdays']:
            total += week['execution_dials']*overlap/week['workdays']
    return total


def _roadmap_targets(first, last):
    totals = dict(calls=0, bookings=0, held=0, clients=0)
    for row in monthly_plan():
        start, end = date.fromisoformat(row['month_start']), date.fromisoformat(row['month_end'])
        if end < first or start-timedelta(days=BOOKING_TO_PAID_LEAD_DAYS) > last:
            continue
        workdays = [day for day in _days(max(start, PLAN_START), end) if day.weekday() < 5]
        for field, source in (('calls','dials'),('bookings','bookings'),('held','held'),('clients','gross_new_clients')):
            allocation = _allocated(int(row[source]), workdays)
            lead = BOOKING_TO_PAID_LEAD_DAYS if field in ('calls','bookings') else HELD_TO_PAID_LEAD_DAYS if field == 'held' else 0
            # The funnel belongs to the paid cohort; execution starts earlier.
            # Startup activity cannot precede the actual December 2 launch.
            totals[field] += sum(value for day, value in allocation.items()
                if first <= max(PLAN_START, day-timedelta(days=lead)) <= last)
    execution = _execution_targets(first, last)
    if execution is not None:
        totals['calls'] = math.ceil(execution-1e-9)
    return totals


def _fmt(value):
    return f'{value:,.2f}'.rstrip('0').rstrip('.')


def _plan_fingerprint(horizon, first, last, settings):
    override = date.fromisoformat(settings['availability_date'])
    availability = dict(day_hours=settings['day_hours'])
    if first <= override <= last:
        availability.update(availability_date=settings['availability_date'], availability_hours=settings['availability_hours'])
    return json.dumps(dict(version=MINMAX_PLAN_VERSION, roadmap_version=PLAN_VERSION,
        goal={k:settings[k] for k in ('target_clients','target_date','follow_vision')},
        floors={k:settings[k] for k in ('daily_min_calls','daily_max_calls')},
        availability=availability, rates=RATES,
        monthly_plan=[(r['month_start'],r['dials'],r['gross_new_clients'],r['target_clients']) for r in monthly_plan()],
        execution_calendar_version=(_financial_calendar() or {}).get('plan_version') if settings['follow_vision'] else None), sort_keys=True)


def _period_snapshot(horizon, first, last, settings, generate):
    fingerprint = _plan_fingerprint(horizon,first,last,settings)
    key = (horizon,first.isoformat(),fingerprint)
    with store.connect() as con:
        schema(con)
        row = con.execute('SELECT data FROM crm_priority_plans WHERE horizon=? AND period=? AND fingerprint=?',key).fetchone()
    if row:
        return json.loads(row['data'])
    proposed = generate()
    with store.connect() as con:
        schema(con)
        con.execute('INSERT OR IGNORE INTO crm_priority_plans VALUES(?,?,?,?,?)',
                    (*key,json.dumps(proposed),proposed['generated_at']))
        row = con.execute('SELECT data FROM crm_priority_plans WHERE horizon=? AND period=? AND fingerprint=?',key).fetchone()
        return json.loads(row['data'])


def _booking_aims(calls):
    """Whole-booking bounds around the same expected funnel shown in Vision."""
    expected = calls * RATES['booking_rate']
    return math.floor(expected + 1e-9), math.ceil(expected - 1e-9)


def _new_period_plan(horizon, first, last, settings, activity, instant, actual_calls, actual_clients):
    today = instant.date()
    start = max(first,today)
    # A quota is the total for its intended period, not a shrinking remainder.
    # Keep past activity in the denominator if settings/version changes replan it.
    calling_days = max(1,len(_days(max(first,PLAN_START),last)))
    goal = _goal(settings,start,len(activity['paying']))
    deadline = date.fromisoformat(goal['target_date'])
    remaining = max(0,goal['target_clients']-len(activity['paying']))
    upcoming = [s for s in activity['upcoming'] if s.astimezone(LOCAL).date() <= deadline]
    booking_gap = max(0,funnel(remaining)['bookings']-len(upcoming))
    remaining_dates = len(_days(start,deadline))
    overlap = len(_days(start,min(last,deadline)))
    pace_bookings = math.ceil(booking_gap*overlap/remaining_dates-1e-9) if remaining_dates else 0
    pace_calls = calls_for_bookings(pace_bookings)
    roadmap = _roadmap_targets(first,last)
    future_roadmap = _roadmap_targets(start,last) if settings['follow_vision'] else dict(calls=0)
    current_calls = sum(day == today for day in activity['calls']) if start == today else 0
    roadmap_calls = max(0,future_roadmap['calls']-current_calls)
    required_calls = actual_calls+max(pace_calls,roadmap_calls)
    daily_levels = (settings['daily_min_calls'],
                    (settings['daily_min_calls']+settings['daily_max_calls']+1)//2,
                    settings['daily_max_calls'])
    # The configured levels are execution floors. The roadmap and catch-up pace
    # can raise the minimum; retain the configured spreads so the three options
    # remain alternatives even when the required team workload exceeds Max.
    minimum_calls = max(daily_levels[0]*calling_days,required_calls,
                        roadmap['calls'] if settings['follow_vision'] else 0)
    options = []
    for key,daily_calls in zip(('minimum','standard','maximum'),daily_levels):
        calls = minimum_calls+(daily_calls-daily_levels[0])*calling_days
        low,high = _booking_aims(calls)
        booking_aim = f'{low:,}' if low == high else f'{low:,}–{high:,}'
        options.append(dict(key=key,text=f'{calls:,} calls, aim for {booking_aim} new bookings ({key})',
                            calls=calls,bookings_low=low,bookings_high=high))
    minimum,standard,maximum = (option['calls'] for option in options)
    task = dict(key='call_goal',text=options[0]['text'],options=options,selected_option='minimum')
    return dict(period=first.isoformat(),min_calls=minimum,standard_calls=standard,max_calls=maximum,
        min_bookings=round(minimum*RATES['booking_rate'],3),
        standard_bookings=round(standard*RATES['booking_rate'],3),max_bookings=round(maximum*RATES['booking_rate'],3),
        target_clients=roadmap['clients'] if horizon in ('week','month') and settings['follow_vision'] else 0,
        roadmap_target_calls=roadmap['calls'],roadmap_target_bookings=roadmap['bookings'],roadmap_target_held=roadmap['held'],
        required_calls=required_calls,required_remaining_calls=max(pace_calls,roadmap_calls),
        calling_days=calling_days,
        effective_goal=goal,generated_at=instant.astimezone(timezone.utc).isoformat(),
        generation_date=today.isoformat(),plan_version=MINMAX_PLAN_VERSION,
        booking_aims_basis='Booking aims round the expected bookings at the selected booking rate; they are planning expectations, not guarantees.',
        calling_options=options,tasks=[task])


def _priority_action(name, settings, activity, meetings, followups):
    """Choose one live action without changing the persisted calling choices."""
    focus_key = {'today':'daily_focus','tomorrow':'daily_focus',
                 'week':'weekly_focus','month':'monthly_focus'}[name]
    focus = settings.get(focus_key, '')
    if (isinstance(focus, str) and len(focus) <= 160
            and not re.search(r'[\x00-\x1f\x7f]', focus)):
        focus = re.sub(r'^BMT:\s*', '', focus.strip(), flags=re.I)
        if focus:
            return focus
    if name in ('today','tomorrow'):
        if meetings:
            if meetings == 1:
                return 'Prepare for the booked sales meeting. Review the prospect and rehearse the key questions.'
            return f'Prepare for the {meetings} booked sales meetings. Review each prospect and rehearse the key questions.'
        if followups:
            count = min(5, followups)
            return (f'Call {count} due follow-up' + ('s' if count != 1 else '')
                    + ' and record the next step.')
        return 'Practise the sales call for 20 minutes. Rehearse one concern to handle better.'
    if activity['paying']:
        if name == 'week':
            return 'Check client campaigns and qualified leads. Fix any delivery issue before increasing outreach.'
        return 'Follow up with clients on lead quality and agreed work before increasing outreach.'
    if meetings:
        if name == 'week':
            return 'Practise the sales presentation and objection handling for the booked meetings.'
        return 'Turn a booked sales conversation into a paying client.'
    count = 25 if name == 'week' else 50
    return f'Research {count} U.S. contractor companies and send the saved outreach to the strongest fits.'


def _build(now=None):
    instant = _now(now)
    today = instant.date()
    with store.connect() as con:
        row, settings = _settings(con, instant)
        if not con.in_transaction:
            con.execute('BEGIN')
        activity = _activity(con, instant)
        revision = row['revision']
    goal = _goal(settings,today,len(activity['paying']))
    deadline = date.fromisoformat(goal['target_date'])
    remaining = max(0,goal['target_clients']-len(activity['paying']))
    upcoming = [s for s in activity['upcoming'] if s.astimezone(LOCAL).date() <= deadline]
    needed_bookings = max(0,funnel(remaining)['bookings']-len(upcoming))
    monday = today-timedelta(days=today.weekday())
    windows = dict(today=(today,today),tomorrow=(today+timedelta(days=1),today+timedelta(days=1)),
        week=(monday,monday+timedelta(days=6)),
        month=(today.replace(day=1),today.replace(day=calendar.monthrange(today.year,today.month)[1])))
    periods = {}
    for name,(first,last) in windows.items():
        actual = lambda values: sum(first <= value <= last for value in values if value)
        actual_calls,actual_bookings = actual(activity['calls']),actual(activity['bookings'])
        actual_clients = actual(activity['paying'].values())
        horizon = 'day' if name in ('today','tomorrow') else name
        frozen = _period_snapshot(horizon,first,last,settings,
            lambda: _new_period_plan(horizon,first,last,settings,activity,instant,actual_calls,actual_clients))
        minimum,maximum = frozen['min_calls'],frozen['max_calls']
        target_bookings = frozen['min_bookings']
        gap_calls,gap_bookings = max(0,minimum-actual_calls),max(0,target_bookings-actual_bookings)
        days = _days(max(today,first),last)
        workloads = [_workload(day,settings,sum(s.astimezone(LOCAL).date() == day for s in activity['upcoming'])) for day in days]
        capacity = sum(w['capacity_calls'] for w in workloads)
        if first <= today <= last:
            capacity = max(0,capacity-sum(day == today for day in activity['calls']))
        founder_capacity = actual_calls+capacity
        shortfall = max(0,minimum-founder_capacity)
        due_calls = sum(first <= s.astimezone(LOCAL).date() <= last for s in activity['upcoming'])
        due_followups = sum(value <= last for value in activity['followups'])
        next_refresh = datetime.combine(last+timedelta(days=1),time.fromisoformat(settings['push_time']),LOCAL)
        periods[name] = dict(frozen,
            tasks=[*frozen['tasks'],dict(key='priority_action',
                text=_priority_action(name,settings,activity,due_calls,due_followups))],
            label={'today':'Today','tomorrow':'Tomorrow','week':'This week','month':'This month'}[name],
            target_calls=minimum,target_bookings=target_bookings,planned_target_calls=minimum,
            actual_calls=actual_calls,actual_bookings=actual_bookings,actual_clients=actual_clients,
            gap_calls=gap_calls,gap_bookings=gap_bookings,gap_clients=max(0,frozen['target_clients']-actual_clients),
            max_gap_calls=max(0,maximum-actual_calls),max_gap_bookings=max(0,frozen['max_bookings']-actual_bookings),
            expected_bookings=round(minimum*RATES['booking_rate'],3),
            additional_expected_bookings=round(gap_calls*RATES['booking_rate'],3),
            expected_held=round(minimum*RATES['booking_rate']*RATES['show_rate'],3),
            expected_wins=round(minimum*RATES['booking_rate']*RATES['show_rate']*RATES['close_rate'],3),
            max_expected_held=round(maximum*RATES['booking_rate']*RATES['show_rate'],3),
            max_expected_wins=round(maximum*RATES['booking_rate']*RATES['show_rate']*RATES['close_rate'],3),
            forecast_basis='Expected eventual funnel outcomes, not same-day meetings, wins or payments. Booking aims round those expectations to whole meetings. Choices are alternatives, not additive.',
            roadmap_activity_basis=('Dials follow the financial workbook weekly execution calendar, allocated by working-day overlap. Bookings remain paid-cohort minimums shifted 7 days earlier; held meetings shift 3 days earlier.'
                if _financial_calendar() else 'Calendar workload: paid-cohort dials and bookings shifted 7 days earlier; held meetings shifted 3 days earlier. Startup work is clamped to December 2.'),
            pipeline_covers_current_milestone=needed_bookings == 0 and remaining > 0,
            minimum_booking_gap=needed_bookings,minimum_calls_for_booking_gap=calls_for_bookings(needed_bookings),
            booking_shortfall_recovery_calls=calls_for_bookings(gap_bookings),
            founder_capacity_calls=founder_capacity,remaining_founder_capacity_calls=capacity,
            operating_scope='team' if minimum > founder_capacity else 'personal',
            max_operating_scope='team' if maximum > founder_capacity else 'personal',
            required_operating_scope='team' if frozen['required_calls'] > founder_capacity else 'personal',
            capacity_shortfall_calls=shortfall,max_capacity_shortfall_calls=max(0,maximum-founder_capacity),
            roadmap_shortfall_calls=max(0,frozen['required_calls']-minimum),
            remaining_required_calls=max(0,frozen['required_calls']-actual_calls),
            team_coverage_required=shortfall > 0,
            capacity_basis='Founder availability uses actual scheduled meeting slots only. It does not change the chosen calling options.',
            quota_basis='One calling goal with three choices, fixed for its intended day, week or month. Relevant settings or roadmap version changes may refresh pending goals.',
            actual_held=actual(activity['held']),upcoming_sales_calls=due_calls,due_followups=due_followups,
            workload=workloads[0] if horizon == 'day' and workloads else None,
            next_refresh_at=next_refresh.astimezone(timezone.utc).isoformat())
    metrics = dict(paying_clients=len(activity['paying']),remaining_clients=remaining,
        unverified_won=activity['unverified_won'],upcoming_booked_calls=len(upcoming),
        remaining_booking_gap=needed_bookings,minimum_calls_for_booking_gap=calls_for_bookings(needed_bookings),
        remaining_weekdays=_weekdays(today,deadline),remaining_calling_days=len(_days(today,deadline)),
        overdue=deadline < today and remaining > 0,
        paying_basis='Distinct non-test Won customers with recorded initial-payment evidence. This acquisition proxy does not establish retained active clients or recurring payment.',
        held_basis='Manually recorded discovery calls other than No-show. Closed does not establish payment.')
    return dict(revision=revision,settings=settings,metrics=metrics,periods=periods,
        effective_goal=goal,vision_milestones=vision_milestones(),roadmap=monthly_plan(),plan_version=PLAN_VERSION,
        goal_plan_version=MINMAX_PLAN_VERSION,action_plan_version=ACTION_PLAN_VERSION,
        execution_calendar_version=(_financial_calendar() or {}).get('plan_version'),
        assumptions={**RATES,'dials_per_hour':DIALS_PER_HOUR,'meeting_slot_minutes':MEETING_SLOT_MINUTES,
            'booking_to_paid_lead_days':BOOKING_TO_PAID_LEAD_DAYS,'held_to_paid_lead_days':HELD_TO_PAID_LEAD_DAYS,
            'calling_days':'All seven calendar days. Minimum, standard and maximum are alternative choices, not additive.',
            'basis':'Planning assumptions, not measured conversion rates.'},
        plan_date=today.isoformat(),generated_at=instant.astimezone(timezone.utc).isoformat(),timezone='America/Vancouver')


def read(now=None):
    return _build(now)


def plan(now=None):
    result = _build(now)
    return dict(plan_date=result['plan_date'], periods={
        key: dict(period=value['period'],tasks=value['tasks']) for key,value in result['periods'].items()})
