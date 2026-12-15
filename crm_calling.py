"""Sheet imports and persistent, one-company-at-a-time calling queues."""
import csv
import io
import re
import uuid
from datetime import date, datetime, timezone, timedelta
import crm_store as store


def schema(con):
    con.execute('CREATE TABLE IF NOT EXISTS crm_followup_removals (lead_id INTEGER PRIMARY KEY REFERENCES crm_leads(id), previous TEXT NOT NULL, removed_at TEXT NOT NULL)')
    con.execute('''
      CREATE TABLE IF NOT EXISTS crm_call_lists (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL)''')
    if 'priority_schedule' not in {r[1] for r in con.execute('PRAGMA table_info(crm_call_lists)')}:
        con.execute("ALTER TABLE crm_call_lists ADD COLUMN priority_schedule TEXT NOT NULL DEFAULT ''")
    con.execute('''
      CREATE TABLE IF NOT EXISTS crm_call_items (
        list_id TEXT NOT NULL REFERENCES crm_call_lists(id),
        lead_id INTEGER NOT NULL REFERENCES crm_leads(id), position INTEGER NOT NULL,
        outcome TEXT, called_at TEXT, PRIMARY KEY(list_id,lead_id))
    ''')
    con.execute('''CREATE TABLE IF NOT EXISTS crm_call_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, event_key TEXT NOT NULL UNIQUE,
        lead_id INTEGER NOT NULL REFERENCES crm_leads(id),
        outcome TEXT NOT NULL, created_at TEXT NOT NULL)''')
    con.execute('''CREATE TABLE IF NOT EXISTS crm_call_day_reset (
        day TEXT PRIMARY KEY, after_event_id INTEGER NOT NULL, reset_at TEXT NOT NULL)''')
    con.execute('''CREATE TABLE IF NOT EXISTS crm_call_notes (
        lead_id INTEGER PRIMARY KEY REFERENCES crm_leads(id), text TEXT NOT NULL,
        version INTEGER NOT NULL, updated_at TEXT NOT NULL)''')
    con.execute('CREATE INDEX IF NOT EXISTS crm_call_items_lead ON crm_call_items(lead_id)')
    con.execute('CREATE INDEX IF NOT EXISTS crm_call_events_lead ON crm_call_events(lead_id,created_at)')
    con.execute('CREATE TABLE IF NOT EXISTS crm_call_list_display (id INTEGER PRIMARY KEY CHECK(id=1), primary_list_id TEXT NOT NULL)')


def ensure_manual_membership(con, lead_id):
    """Give an explicitly saved manual calling lead a real queue membership."""
    schema(con)
    existing = con.execute('SELECT list_id FROM crm_call_items WHERE lead_id=? LIMIT 1',(lead_id,)).fetchone()
    if existing:return existing['list_id']
    con.execute('INSERT OR IGNORE INTO crm_call_lists(id,name,created_at) VALUES(?,?,?)',
                ('manual-leads','Manual calling leads',store.now()))
    position=con.execute("SELECT COALESCE(MAX(position),-1)+1 FROM crm_call_items WHERE list_id='manual-leads'").fetchone()[0]
    con.execute("INSERT INTO crm_call_items(list_id,lead_id,position) VALUES('manual-leads',?,?)",(lead_id,position))
    return 'manual-leads'


def record_event(con, key, lead_id, result, stamp, *, historical=False):
    inserted=con.execute('INSERT OR IGNORE INTO crm_call_events(event_key,lead_id,outcome,created_at) VALUES(?,?,?,?)',
                (key,lead_id,result,stamp))
    if inserted.rowcount and not historical:
        # A live call completes any currently pending outreach handoff atomically.
        # Replaying old notes must never close a deliberately reopened callback.
        con.execute("""UPDATE crm_call_items SET outcome=?,called_at=?
            WHERE lead_id=? AND list_id IN ('warm-leads','dm-leads') AND outcome IS NULL""",
            (result,stamp,lead_id))


def call_counts(reset=False, instant=None):
    instant = instant or datetime.now(timezone.utc)
    local = instant.astimezone(timezone(timedelta(hours=-7)))
    day = local.date().isoformat()
    start = local.replace(hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc).isoformat(timespec='seconds')
    end = (local.replace(hour=0,minute=0,second=0,microsecond=0)+timedelta(days=1)).astimezone(timezone.utc).isoformat(timespec='seconds')
    with store.connect() as con:
        schema(con)
        # Recover calls already recorded by the first release, without counting DMs.
        legacy=con.execute("SELECT id,lead_id,text,created_at FROM crm_notes n WHERE text LIKE 'Phone: %' AND NOT EXISTS (SELECT 1 FROM crm_call_events e WHERE e.event_key='note:'||n.id)").fetchall()
        legacy=[note for note in legacy if note['text'].split('\n',1)[0][7:] in ('Called','No answer','Not interested','Follow up')]
        if reset or legacy:con.execute('BEGIN IMMEDIATE')
        else:con.execute('BEGIN')
        for note in legacy:
            result=note['text'].split('\n',1)[0][7:]
            if result in ('Called','No answer','Not interested','Follow up'):
                record_event(con,'note:'+str(note['id']),note['lead_id'],result,note['created_at'],historical=True)
        if reset:
            maximum=con.execute('SELECT COALESCE(MAX(id),0) FROM crm_call_events').fetchone()[0]
            con.execute('INSERT OR REPLACE INTO crm_call_day_reset VALUES(?,?,?)',(day,maximum,store.now()))
        marker=con.execute('SELECT after_event_id FROM crm_call_day_reset WHERE day=?',(day,)).fetchone()
        total=con.execute('SELECT COUNT(*) FROM crm_call_events e JOIN crm_leads l ON l.id=e.lead_id WHERE l.is_test=0').fetchone()[0]
        daily=con.execute('SELECT COUNT(*) FROM crm_call_events e JOIN crm_leads l ON l.id=e.lead_id WHERE l.is_test=0 AND e.created_at>=? AND e.created_at<? AND e.id>?',
                          (start,end,marker[0] if marker else 0)).fetchone()[0]
    return dict(total=total,today=daily,day=day)


def pipeline_counts():
    """Count booked companies (including wins) and successful closes, excluding losses."""
    with store.connect() as con:
        row = con.execute("""SELECT
            SUM(CASE WHEN status='Call booked' OR (status='Won' AND booked_at IS NOT NULL) THEN 1 ELSE 0 END) AS booked,
            SUM(CASE WHEN status='Won' THEN 1 ELSE 0 END) AS closes
            FROM crm_leads WHERE is_test=0""").fetchone()
    return dict(booked=row['booked'] or 0, closes=row['closes'] or 0)


def phone_key(value):
    digits = re.sub(r'\D', '', value)
    return digits[1:] if len(digits) == 11 and digits.startswith('1') else digits


def rows_from_file(file):
    from crm_company_timezone import canonical_zone, label_for
    if file.filename.lower().endswith('.xlsx'):
        from openpyxl import load_workbook
        # XLSX is a ZIP container. Bound expanded size before loading it.
        import zipfile
        raw = file.read()
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if sum(x.file_size for x in archive.infolist()) > 25_000_000:
                raise ValueError('This workbook is too large. Export the lead tab as CSV.')
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        try:
            rows = []
            for row in book.active.iter_rows(values_only=True):
                rows.append(list(row[:40]))
                if len(rows) > 5100:
                    raise ValueError('Import up to 5,000 leads at a time.')
        finally:
            book.close()
    elif file.filename.lower().endswith('.csv'):
        rows = list(csv.reader(io.StringIO(file.read().decode('utf-8-sig'))))
    else:
        raise ValueError('Upload a CSV or XLSX lead sheet.')
    aliases = {
        'company': ['company', 'company name', 'business', 'business name'],
        'phone': ['phone', 'phone number', 'number', 'telephone'],
        'email': ['email', 'email address'], 'contact': ['contact', 'contact name', 'owner'],
        'location': ['location', 'city state', 'city, state'],
        'need': ['notes', 'need', 'research', 'research notes'],
        'website': ['website', 'website url'], 'call_zone': ['time zone', 'timezone', 'call zone'],
    }
    for header_index, row in enumerate(rows[:20]):
        headers = [str(v or '').strip().lower() for v in row]
        mapping = {key: next((headers.index(v) for v in names if v in headers), None)
                   for key, names in aliases.items()}
        if mapping['company'] is not None and mapping['phone'] is not None:
            break
    else:
        raise ValueError('The sheet needs Company and Phone number columns. Use the first tab for XLSX.')
    clean = []
    for number, row in enumerate(rows[header_index+1:], header_index+2):
        if not any(v is not None and str(v).strip() for v in row):
            continue
        item = {key: str(row[index] or '').strip() if index is not None and index < len(row) else ''
                for key, index in mapping.items()}
        if not item['company'] or not 7 <= len(phone_key(item['phone'])) <= 15:
            raise ValueError(f'Row {number}: add a company and valid phone number.')
        if any(len(v) > 10000 for v in item.values()):
            raise ValueError(f'Row {number}: one of the fields is too long.')
        if item['call_zone']:
            zone = canonical_zone(item['call_zone'])
            if not zone:
                raise ValueError(f'Row {number}: use a supported North American time zone for this company.')
            item['call_zone'] = label_for(zone)
        clean.append(item)
    if not 1 <= len(clean) <= 5000:
        raise ValueError('Import between 1 and 5,000 leads.')
    return clean


def import_list(name, rows, commit=False, priority_schedule=''):
    from crm_company_timezone import canonical_zone
    if priority_schedule not in ('','saturday','early-morning','mobile-opening'):
        raise ValueError('Choose a supported priority schedule.')
    name = (name or 'Imported leads').strip()[:200]
    with store.connect() as con:
        schema(con)
        if commit:
            con.execute('BEGIN IMMEDIATE')
        existing = [dict(r) for r in con.execute('SELECT * FROM crm_leads')]
        phones = {phone_key(r['phone']): r for r in existing if phone_key(r['phone'])}
        names = {(r['company'].strip().casefold(), r['location'].strip().casefold()): r for r in existing}
        emails = {r['email'].strip().casefold(): r for r in existing if r['email'].strip()}
        seen = set()
        summary = dict(new=0, existing=0, duplicates=0, excluded=0, total=0)
        list_id = uuid.uuid4().hex
        if commit:
            con.execute('INSERT INTO crm_call_lists(id,name,created_at,priority_schedule) VALUES(?,?,?,?)', (list_id,name,store.now(),priority_schedule))
        for item in rows:
            key = phone_key(item['phone'])
            name_key = (item['company'].casefold(), item['location'].casefold())
            email_key = item['email'].casefold()
            match = phones.get(key) or names.get(name_key) or (emails.get(email_key) if email_key else None)
            # Company identity and phone checks apply within the file too.
            identity = match['id'] if match else key
            if identity in seen:
                summary['duplicates'] += 1
                continue
            seen.add(identity)
            if match and match['status'] in ('Won','Lost','Call booked'):
                summary['excluded'] += 1
                continue
            summary['existing' if match else 'new'] += 1
            summary['total'] += 1
            if not commit:
                sentinel = match or dict(id=key,status='New')
                phones[key] = sentinel
                names[name_key] = sentinel
                if email_key: emails[email_key] = sentinel
                continue
            if match:
                lead_id = match['id']
                if match['stage'] == 'Email research':
                    # A real calling-list import now supplies the shared contact.
                    con.execute("""UPDATE crm_leads SET stage='Cold',phone=?,email=?,contact=?,location=?,website=?,
                        need=?,call_zone=?,lead_timezone=?,updated_at=?,revision=revision+1 WHERE id=?""",
                        (item['phone'],item['email'],item['contact'],item['location'],item['website'],item['need'],
                         item['call_zone'] or None,canonical_zone(item['call_zone']),store.now(),lead_id))
            else:
                notes = item['need'] + ('\nWebsite: '+item['website'] if item['website'] else '')
                lead_id = con.execute('''INSERT INTO crm_leads
                  (company,phone,email,contact,location,need,stage,call_zone,lead_timezone,created_at,updated_at)
                  VALUES(?,?,?,?,?,?,'Cold',?,?,?,?)''',
                  (item['company'],item['phone'],item['email'],item['contact'],item['location'],notes.strip(),
                   item['call_zone'] or None,canonical_zone(item['call_zone']),store.now(),store.now())).lastrowid
                record = dict(id=lead_id,status='New')
                phones[key] = record
                names[name_key] = record
                if email_key: emails[email_key] = record
                # Remember both the initial key and the database identity.
                seen.add(lead_id)
            con.execute('INSERT INTO crm_call_items VALUES(?,?,?,NULL,NULL)', (list_id,lead_id,summary['total']))
        if not summary['total']:
            raise ValueError('No callable leads remain. Won, lost and already-booked leads are excluded.')
    return dict(**summary, list_id=list_id if commit else None, name=name)


def reconcile_uncalled_membership(list_id, payload):
    """Append and order reviewed uncalled contacts, retaining every saved outcome."""
    if not isinstance(payload, dict):
        raise ValueError('Supply reviewed membership and ordering.')
    ordered = payload.get('ordered_ids')
    expected = payload.get('expected_ids')
    for values in (ordered, expected):
        if (not isinstance(values, list) or not 1 <= len(values) <= 5000
                or any(type(i) is not int or i <= 0 for i in values)
                or len(set(values)) != len(values)):
            raise ValueError('Supply unique existing company IDs.')
    with store.connect() as con:
        schema(con); con.commit(); con.execute('BEGIN IMMEDIATE')
        if list_id in ('manual-leads', 'warm-leads', 'dm-leads') or not con.execute(
                'SELECT 1 FROM crm_call_lists WHERE id=?', (list_id,)).fetchone():
            raise ValueError('Choose an imported calling list.')
        members = [dict(r) for r in con.execute(
            'SELECT * FROM crm_call_items WHERE list_id=? ORDER BY position,lead_id', (list_id,))]
        current = {r['lead_id'] for r in members}
        visible = {r['lead_id'] for r in con.execute(
            "SELECT i.lead_id FROM crm_call_items i JOIN crm_leads l ON l.id=i.lead_id "
            "WHERE i.list_id=? AND l.stage!='Archived' AND NOT EXISTS "
            "(SELECT 1 FROM crm_followup_removals f WHERE f.lead_id=l.id)", (list_id,))}
        if visible != set(expected):
            raise store.Conflict('List membership changed. Reload before reconciling.')
        for lead_id in ordered:
            row = con.execute('SELECT * FROM crm_leads WHERE id=?', (lead_id,)).fetchone()
            if (not row or row['stage'] != 'Cold' or row['is_test']
                    or row['status'] not in ('New', 'Contacted')):
                raise ValueError('Only reviewed uncalled cold contacts can be ordered.')
            if con.execute('SELECT 1 FROM crm_call_events WHERE lead_id=?', (lead_id,)).fetchone() or con.execute(
                    'SELECT 1 FROM crm_call_items WHERE lead_id=? AND (called_at IS NOT NULL OR outcome IS NOT NULL)',
                    (lead_id,)).fetchone() or con.execute(
                    'SELECT 1 FROM crm_followup_removals WHERE lead_id=?', (lead_id,)).fetchone():
                raise ValueError('A selected company has call history or a removed follow-up.')
            if con.execute("SELECT 1 FROM crm_notes WHERE lead_id=? AND text LIKE 'Phone: %'", (lead_id,)).fetchone():
                raise ValueError('A selected company has legacy call notes to review.')
        # Retain all historical memberships after the reviewed queue. Never delete history.
        full_order = ordered + [r['lead_id'] for r in members if r['lead_id'] not in set(ordered)]
        for position, lead_id in enumerate(full_order, 1):
            con.execute('INSERT INTO crm_call_items(list_id,lead_id,position) VALUES(?,?,?) '
                        'ON CONFLICT(list_id,lead_id) DO UPDATE SET position=excluded.position',
                        (list_id, lead_id, position))
    return dict(ok=True, reviewed=len(ordered), added=len(set(ordered)-current), retained=len(current))


def filter_list(list_id, payload):
    """Narrow one imported list without deleting contacts or their call history."""
    if not isinstance(payload,dict):raise ValueError('Supply the reviewed list membership.')
    keep=payload.get('keep_ids');expected=payload.get('expected_ids')
    for values in (keep,expected):
        if not isinstance(values,list) or not 1<=len(values)<=5000 or any(type(i) is not int or i<=0 for i in values) or len(set(values))!=len(values):
            raise ValueError('Use unique existing lead IDs and keep at least one company.')
    import crm_call_cursor as cursor
    with store.connect() as con:
        cursor.schema(con);con.commit();con.execute('BEGIN IMMEDIATE')
        if list_id in ('dm-leads','warm-leads','manual-leads') or not con.execute('SELECT 1 FROM crm_call_lists WHERE id=?',(list_id,)).fetchone():
            raise ValueError('Choose an imported calling list.')
        members=[dict(r) for r in con.execute('SELECT lead_id,position FROM crm_call_items WHERE list_id=? ORDER BY position',(list_id,))]
        current={r['lead_id'] for r in members}
        if current!=set(expected):raise store.Conflict('This list membership changed. Reload before filtering.')
        if not set(keep)<=current:raise ValueError('Only keep companies already in this list.')
        removed=current-set(keep)
        con.executemany('DELETE FROM crm_call_items WHERE list_id=? AND lead_id=?',[(list_id,i) for i in removed])
        state=cursor._row(con)
        if state['list_id']==list_id and state['lead_id'] in removed:
            next_id=next((r['lead_id'] for r in members if r['lead_id'] in keep and cursor._eligible(con,list_id,r['lead_id'])),None)
            cursor._write(con,list_id,next_id)
    return dict(ok=True,kept=len(keep),removed=len(removed))


def set_primary_list(list_id):
    if not isinstance(list_id,str) or not list_id or list_id in ('dm-leads','warm-leads','manual-leads'):
        raise ValueError('Choose a saved calling list.')
    import crm_call_cursor as cursor
    with store.connect() as con:
        cursor.schema(con);con.commit();con.execute('BEGIN IMMEDIATE')
        if not con.execute('SELECT 1 FROM crm_call_lists WHERE id=?',(list_id,)).fetchone():
            raise ValueError('Choose a saved calling list.')
        con.execute('INSERT OR REPLACE INTO crm_call_list_display VALUES(1,?)',(list_id,))
        ids=[r[0] for r in con.execute('SELECT lead_id FROM crm_call_items WHERE list_id=? ORDER BY position',(list_id,))]
        first=next((n for n in ids if cursor._eligible(con,list_id,n)),None)
        cursor._write(con,list_id,first)
    return dict(ok=True,list_id=list_id)


def archive_leads(payload):
    """Remove an exact reviewed cohort from active CRM views, retaining a recovery record."""
    import json
    if not isinstance(payload,dict):raise ValueError('Supply the reviewed companies.')
    entries=payload.get('leads');reason=payload.get('reason','')
    if not isinstance(entries,list) or not 1<=len(entries)<=5000 or not isinstance(reason,str) or not 10<=len(reason.strip())<=1000:
        raise ValueError('Supply 1–5,000 reviewed companies and a removal reason.')
    expected={}
    for item in entries:
        if not isinstance(item,dict) or type(item.get('id')) is not int or item['id']<=0 or type(item.get('revision')) is not int or item['revision']<0 or item['id'] in expected:
            raise ValueError('Use unique company IDs and current revisions.')
        expected[item['id']]=item['revision']
    import crm_call_cursor as cursor
    import crm_booking
    with store.connect() as con:
        cursor.schema(con);crm_booking.schema(con)
        con.execute('CREATE TABLE IF NOT EXISTS crm_archive_batches (id TEXT PRIMARY KEY,created_at TEXT NOT NULL,reason TEXT NOT NULL,previous_records TEXT NOT NULL)')
        con.commit();con.execute('BEGIN IMMEDIATE')
        rows=[dict(r) for r in con.execute('SELECT * FROM crm_leads') if r['id'] in expected]
        if len(rows)!=len(expected) or any(r['revision']!=expected[r['id']] for r in rows):
            raise store.Conflict('A company changed. Reload the reviewed cohort before removal.')
        if any(r['stage']!='Cold' or r['is_test'] or r['status'] in ('Won','Lost','Call booked') for r in rows):
            raise ValueError('Only remove the reviewed cold leads. Active prospects and closed companies are protected.')
        busy={r[0] for r in con.execute("SELECT lead_id FROM crm_booking_jobs WHERE state!='abandoned'")}
        if busy.intersection(expected):raise ValueError('A selected company has a booking to review.')
        batch_id=uuid.uuid4().hex;stamp=store.now()
        con.execute('INSERT INTO crm_archive_batches VALUES(?,?,?,?)',(batch_id,stamp,reason.strip(),json.dumps(rows)))
        changed=con.executemany("UPDATE crm_leads SET stage='Archived',updated_at=?,revision=revision+1 WHERE id=? AND revision=?",
                                [(stamp,r['id'],r['revision']) for r in rows]).rowcount
        if changed!=len(rows):raise store.Conflict('Removal count changed. No partial removal was saved.')
        state=cursor._row(con)
        if state['lead_id'] in expected:
            next_id=next((r[0] for r in con.execute('SELECT lead_id FROM crm_call_items WHERE list_id=? ORDER BY position',(state['list_id'],))
                          if r[0] not in expected and cursor._eligible(con,state['list_id'],r[0])),None)
            cursor._write(con,state['list_id'],next_id)
    return dict(ok=True,removed=changed,batch_id=batch_id)


def lists(*, summary_only=False, include_hidden=False):
    with store.connect() as con:
        schema(con)
        imported_lists = [dict(r) for r in con.execute('''SELECT l.*, COUNT(i.lead_id) AS total,
            SUM(CASE WHEN i.outcome IS NOT NULL THEN 1 ELSE 0 END) AS completed
            FROM crm_call_lists l LEFT JOIN crm_call_items i ON i.list_id=l.id
            GROUP BY l.id ORDER BY l.created_at DESC, l.rowid DESC''')]
        display=con.execute('SELECT primary_list_id FROM crm_call_list_display WHERE id=1').fetchone()
    if display and not include_hidden:
        selected=next((l for l in imported_lists if l['id']==display['primary_list_id']),None)
        if selected:
            return [dict(selected,total=None if summary_only else len(items(selected['id'],uncalled_only=True)),
                         description='Concrete and excavation. Earliest published opening in your time first; unverified hours last.')]
    import crm_schedules
    if summary_only:
        # Names for the picker; do not build every other calling queue just to show it.
        scheduled=[dict(id='schedule:'+kind,name='BMT USA Marketing Leads '+name+' List 1',
                        total=None,scheduled=True,description=crm_schedules.DESCRIPTIONS[kind])
                   for kind,name in crm_schedules.NAMES.items()]
        if any(l.get('priority_schedule')=='mobile-opening' for l in imported_lists):
            scheduled.insert(0,dict(id='schedule:'+crm_schedules.MOBILE_KIND,name=crm_schedules.MOBILE_NAME,total=None,scheduled=True,description=crm_schedules.MOBILE_DESCRIPTION))
        extra=[dict(id=key,name=name,total=None,scheduled=True,description=description) for key,name,description in (
            ('dm-leads','DM leads','Companies that agreed to a phone call in outreach.'),
            ('warm-leads','Warm Leads','Companies selected from outreach for a phone call.'),
            ('schedule:research','Needs research','Companies with missing hours, sources or time zones.'))]
        custom=[dict(l,total=None,description='Imported calling list. Recorded calls are excluded across all lists.')
                for l in imported_lists if l['id'] not in ('dm-leads','warm-leads','manual-leads')]
        return scheduled+extra+custom
    queues=[]
    for list_id,name,description in (
        ('dm-leads','DM leads','Companies that agreed to a phone call in outreach. Newest handoffs first.'),
        ('warm-leads','Warm Leads','Companies Michael selected from outreach for a phone call. Newest handoffs first.')):
        saved=next((l for l in imported_lists if l['id']==list_id),dict(id=list_id,completed=0))
        queues.append(dict(saved,name=name,total=len(items(list_id)),scheduled=True,description=description))
    research=dict(id='schedule:research',name='Needs research',scheduled=True,kind='research',
                  total=len(crm_schedules.research_items()),completed=0,
                  description='Calling leads with missing hours, sources or time zones. Edit hours to finish their research. No hours are guessed.')
    return crm_schedules.lists() + queues + [research] + [l for l in imported_lists if l['id'] not in ('dm-leads','warm-leads','manual-leads')]


def items(list_id, *, uncalled_only=False):
    import crm_schedules
    if list_id.startswith('schedule:'):return crm_schedules.items(list_id)
    with store.connect() as con:
        schema(con)
        rows = [dict(r) for r in con.execute('''SELECT l.*,i.position,i.outcome,i.called_at,
            COALESCE(n.text,(SELECT SUBSTR(text,INSTR(text,CHAR(10))+1) FROM crm_notes
                WHERE lead_id=l.id AND text LIKE 'Phone: %' AND INSTR(text,CHAR(10))>0 ORDER BY id DESC LIMIT 1),'') AS call_notes,
            COALESCE(n.version,0) AS note_version
            FROM crm_call_items i JOIN crm_leads l ON l.id=i.lead_id
            LEFT JOIN crm_call_notes n ON n.lead_id=l.id
            WHERE i.list_id=? AND l.stage!='Archived' AND NOT EXISTS(SELECT 1 FROM crm_followup_removals f WHERE f.lead_id=l.id) ORDER BY i.position''', (list_id,))]
        rows=crm_schedules.history(con,rows)
        if list_id in ('dm-leads','warm-leads'):
            import crm_outreach_inbox
            crm_outreach_inbox.schema(con)
            handoffs=crm_outreach_inbox.call_handoffs(con)
            pending=[]
            for row in rows:
                if row['outcome'] or row['status'] in ('Won','Lost','Call booked'):
                    continue
                handoff=handoffs.get(row['id'])
                if handoff and (handoff['completed'] or handoff['list_id']!=list_id):
                    continue
                if not handoff and row['last_called_at']:
                    continue
                pending.append(dict(row,dm_context=handoff['summary'] if handoff else ''))
            rows=pending
            rows.sort(key=lambda r:r['position'],reverse=True)
        elif uncalled_only:
            rows=[r for r in rows if not (r['last_called_at'] or r['outcome'] or r['is_test'])
                  and r['status'] not in ('Won','Lost','Call booked')]
        return rows


def called():
    """One row per called company, retaining notes and its latest call outcome."""
    import crm_schedules
    call_counts()  # Recover any legacy call notes before reading the history.
    with store.connect() as con:
        schema(con)
        rows=[dict(r) for r in con.execute('''SELECT l.*,(SELECT removed_at FROM crm_followup_removals f WHERE f.lead_id=l.id) AS returned_to_called_at,
            COALESCE(n.text,(SELECT SUBSTR(text,INSTR(text,CHAR(10))+1) FROM crm_notes
                WHERE lead_id=l.id AND text LIKE 'Phone: %' AND INSTR(text,CHAR(10))>0 ORDER BY id DESC LIMIT 1),'') AS call_notes,
            COALESCE(n.version,0) AS note_version
            FROM crm_leads l LEFT JOIN crm_call_notes n ON n.lead_id=l.id
            WHERE l.is_test=0 AND (EXISTS(SELECT 1 FROM crm_call_events e WHERE e.lead_id=l.id)
                OR EXISTS(SELECT 1 FROM crm_call_items i WHERE i.lead_id=l.id AND i.called_at IS NOT NULL)
                OR EXISTS(SELECT 1 FROM crm_followup_removals f WHERE f.lead_id=l.id))''')]
        rows=crm_schedules.history(con,rows)
    return sorted(rows,key=lambda r:(r['last_called_at'] or r.get('returned_to_called_at') or '',r['id']),reverse=True)


def save_notes(lead_id, text, version):
    if not isinstance(text,str) or len(text)>10000 or type(version) is not int:
        raise ValueError('Check the call notes and refresh if needed.')
    with store.connect() as con:
        schema(con)
        con.execute('BEGIN IMMEDIATE')
        if not con.execute('SELECT 1 FROM crm_leads WHERE id=?',(lead_id,)).fetchone():
            raise ValueError('Lead not found.')
        previous=con.execute('SELECT * FROM crm_call_notes WHERE lead_id=?',(lead_id,)).fetchone()
        current_version=previous['version'] if previous else 0
        # A retry after a lost response is safe, including a keepalive on navigation.
        if previous and previous['text']==text:
            return dict(version=current_version,text=text)
        if current_version!=version:
            raise store.Conflict('These call notes changed in another session. Your draft is kept in this browser. Refresh and review before replacing them.')
        con.execute('INSERT OR REPLACE INTO crm_call_notes VALUES(?,?,?,?)',
                    (lead_id,text,current_version+1,store.now()))
        return dict(version=current_version+1,text=text)


def outcome(list_id, lead_id, revision, result, note='', follow_up=None, *, shared=None):
    if result not in ('Called','No answer','Not interested','Follow up'):
        raise ValueError('Choose a call outcome.')
    if not isinstance(note,str) or len(note)>10000:
        raise ValueError('Check the call notes.')
    follow_up = follow_up or None
    if result == 'Follow up':
        if follow_up:
            date.fromisoformat(follow_up)
    with store.connect() as con:
        schema(con)
        con.execute('BEGIN IMMEDIATE')
        row = con.execute('SELECT * FROM crm_leads WHERE id=?', (lead_id,)).fetchone()
        shared_list=list_id
        if shared is not None:
            import crm_call_cursor
            crm_call_cursor.check_outcome(con,shared,shared_list,lead_id)
        from crm_schedules import source_list
        list_id=source_list(con,list_id,lead_id)
        item = con.execute('SELECT * FROM crm_call_items WHERE list_id=? AND lead_id=?',(list_id,lead_id)).fetchone()
        if not row or not item or row['revision'] != revision:
            raise store.Conflict('This lead changed. Refresh before recording the call.')
        if row['status'] in ('Won','Lost','Call booked'):
            raise ValueError('This lead is already closed or booked. Open the lead to review it.')
        from crm_booking import schema as booking_schema
        booking_schema(con)
        if con.execute("SELECT 1 FROM crm_booking_jobs WHERE lead_id=? AND state!='abandoned'",(lead_id,)).fetchone():
            raise ValueError('Review the existing booking before recording another call outcome.')
        status = {'Not interested':'Lost','Follow up':'Follow-up'}.get(result,'Contacted')
        stamp = store.now()
        con.execute('''UPDATE crm_leads SET status=?,follow_up=?,last_contacted_at=?,
            contact_method='Phone',updated_at=?,revision=revision+1 WHERE id=?''',
            (status,follow_up if result=='Follow up' else None,stamp,stamp,lead_id))
        con.execute('UPDATE crm_call_items SET outcome=?,called_at=? WHERE list_id=? AND lead_id=?',
                    (result,stamp,list_id,lead_id))
        note_id=con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',
                    (lead_id,'Michael','Phone: '+result+ ('\n'+note.strip() if note.strip() else ''),stamp)).lastrowid
        record_event(con,'note:'+str(note_id),lead_id,result,stamp)
        if shared is not None:return crm_call_cursor.advance(con,shared,shared_list,lead_id)
        import crm_call_cursor
        return crm_call_cursor.advance_legacy(con,shared_list,lead_id)



def favorite(lead_id, payload):
    """Save a calling company to Active prospects without logging or booking a call."""
    if not isinstance(payload,dict) or type(payload.get('revision')) is not int:
        raise ValueError('Refresh the company before starring it.')
    with store.connect() as con:
        schema(con)
        con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT * FROM crm_leads WHERE id=?',(lead_id,)).fetchone()
        if not row:raise LookupError('Company not found.')
        if row['stage']=='Prospect':
            return dict(stage=row['stage'],status=row['status'],revision=row['revision'])
        if row['revision']!=payload['revision']:
            raise store.Conflict('This company changed elsewhere. Refresh before starring it.')
        if row['stage']!='Cold' or row['status'] in ('Won','Lost','Call booked'):
            raise ValueError('Choose an open company from Calling to star.')
        stamp=store.now()
        status='Contacted' if row['status']=='New' else row['status']
        con.execute("UPDATE crm_leads SET stage='Prospect',status=?,prospect_tier=2,revision=revision+1,updated_at=? WHERE id=?",(status,stamp,lead_id))
        con.execute('DELETE FROM crm_followup_removals WHERE lead_id=?',(lead_id,))
        con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',
                    (lead_id,'Michael','Starred during calling for later follow-up in Active prospects.',stamp))
        return dict(stage='Prospect',status=status,prospect_tier=2,revision=row['revision']+1)
