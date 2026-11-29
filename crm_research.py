"""Apply researched calling cues and published hours without touching call notes."""
import json
from datetime import date,datetime
from urllib.parse import urlparse
import crm_store as store


def public_url(value):
    if not isinstance(value, str) or len(value) > 2000:
        raise ValueError('Check the source URL.')
    if value and (urlparse(value).scheme not in ('http', 'https') or not urlparse(value).netloc):
        raise ValueError('Use a public website URL.')
    return value


def validate_hours(value):
    if not isinstance(value, dict) or set(value) - {'weekly', 'source_url', 'source', 'checked_at'}:
        raise ValueError('Check the published business hours.')
    weekly = value.get('weekly', {})
    if not isinstance(weekly, dict) or set(weekly) - set('0123456'):
        raise ValueError('Use weekdays 0 through 6.')
    for periods in weekly.values():
        if not isinstance(periods, list) or len(periods) > 4:
            raise ValueError('Check the opening periods.')
        for period in periods:
            if (not isinstance(period, list) or len(period) != 2 or
                    any(type(v) is not int for v in period) or
                    not 0 <= period[0] < 1440 or not 0 <= period[1] <= 1440 or period[0] == period[1]):
                raise ValueError('Use valid opening and closing minutes.')
    public_url(value.get('source_url', ''))
    for key in ('source', 'checked_at'):
        if not isinstance(value.get(key, ''), str) or len(value.get(key, '')) > 160:
            raise ValueError('Check the hours source.')
    return value


def researched_hours(value,require_weekly=False):
    """Respect date-only legacy evidence without inventing a check time."""
    try:
        hours=validate_hours(value)
        if not all(hours.get(key) for key in ('source','source_url','checked_at')):return False
        checked=hours['checked_at']
        if len(checked)==10:date.fromisoformat(checked)
        elif datetime.fromisoformat(checked.replace('Z','+00:00')).tzinfo is None:return False
        if not hours.get('weekly'):
            return not require_weekly and any(word in hours['source'].lower() for word in ('unverified','not published','unknown','unavailable'))
        return True
    except (ValueError,TypeError,AttributeError):return False


def save_hours(lead_id,p):
    """Update only hours and company zone, never overwrite notes or sales facts."""
    from crm_appointments import ZONES
    if not isinstance(p,dict) or type(p.get('revision')) is not int:raise ValueError('Reload the company before saving hours.')
    zone=p.get('zone')
    if zone not in (*ZONES.values(),'Etc/GMT+7'):raise ValueError('Choose the company time zone.')
    hours=dict(validate_hours(p.get('business_hours')))
    if p.get('checked_now') is not True:raise ValueError('Confirm that you checked the linked source before saving.')
    hours['checked_at']=store.now()
    if not researched_hours(hours):raise ValueError('Add the hours source and link. If hours are unavailable, say so explicitly.')
    with store.connect() as con:
        con.execute('BEGIN IMMEDIATE')
        lead=con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone()
        if not lead:raise LookupError('Company not found.')
        if lead['revision']!=p['revision']:raise store.Conflict('This company changed elsewhere. Reopen its hours before saving.')
        con.execute('UPDATE crm_leads SET business_hours=?,lead_timezone=?,updated_at=?,revision=revision+1 WHERE id=?',
                    (json.dumps(hours,separators=(',',':')),zone,store.now(),lead_id))
        if lead['stage']=='Cold':
            from crm_calling import ensure_manual_membership
            ensure_manual_membership(con,lead_id)
        return dict(lead=dict(con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone()))


def save(lead_id, revision, need, website, hours):
    if type(revision) is not int or not isinstance(need, str) or len(need) > 10000:
        raise ValueError('Refresh the lead and check its research notes.')
    website = public_url(website)
    hours = json.dumps(validate_hours(hours), separators=(',', ':'))
    with store.connect() as con:
        result = con.execute('''UPDATE crm_leads SET need=?,website=?,business_hours=?,
            updated_at=?,revision=revision+1 WHERE id=? AND revision=?''',
            (need, website, hours, store.now(), lead_id, revision))
        if result.rowcount != 1:
            raise store.Conflict('This lead changed. Refresh before updating its research.')
        lead=con.execute('SELECT stage FROM crm_leads WHERE id=?',(lead_id,)).fetchone()
        if lead and lead['stage']=='Cold':
            from crm_calling import ensure_manual_membership
            ensure_manual_membership(con,lead_id)
    return {'ok': True, 'revision': revision + 1}
