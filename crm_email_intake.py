"""Research batches for the CRM's owner-operated contractor email queue."""

import base64
import binascii
import csv
import io
import ipaddress
import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

import crm_email_outreach as outreach
import crm_store as store
from crm_calling import phone_key
from crm_email_sequence import EMAIL, _identity
from crm_outreach_intelligence import normalize_state
from crm_phone_email import public_phrase

STAGE = "Email research"
PAGE_SIZE = 24
FIELDS = (
    "company_name",
    "email",
    "website",
    "phone",
    "city",
    "state",
    "service",
    "evidence_url",
    "evidence_excerpt",
    "email_source_url",
    "photo_url",
    "photo_source_url",
    "photo_caption",
    "photo_width",
    "photo_height",
    "outreach_angle",
    "opening_line",
    "ad_evidence_url",
    "ad_observed_date",
    "ad_observation",
    "ad_status",
    "location_source_url",
    "email_verification",
    "email_mx_checked_at",
    "checked_at",
    "photo_review",
    "verified_at",
    "discovery_source_url",
    "discovery_credit",
    "phone_source_url",
    "facebook_url",
    "instagram_url",
    "inquiry_url",
    "inquiry_cta",
    "location_corroboration_url",
    "photo_observation",
    "email_listing_method",
    "crm_relationship",
    "rank",
    "selection_score",
    "trade",
    "country",
)
URL_FIELDS = (
    "website",
    "evidence_url",
    "email_source_url",
    "photo_url",
    "photo_source_url",
    "ad_evidence_url",
    "location_source_url",
    "discovery_source_url",
    "phone_source_url",
    "facebook_url",
    "instagram_url",
    "inquiry_url",
    "location_corroboration_url",
)
REQUIRED = (
    "company_name",
    "email",
    "website",
    "city",
    "state",
    "service",
    "evidence_url",
    "email_source_url",
    "outreach_angle",
)


def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS crm_email_research_leads (
        id INTEGER PRIMARY KEY, lead_id INTEGER UNIQUE REFERENCES crm_leads(id),
        email TEXT UNIQUE NOT NULL, site_host TEXT UNIQUE NOT NULL, phone_key TEXT NOT NULL,
        planned_date TEXT NOT NULL, imported_at TEXT NOT NULL, hold_reason TEXT NOT NULL, record TEXT NOT NULL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS crm_email_research_images (
        research_id INTEGER PRIMARY KEY REFERENCES crm_email_research_leads(id) ON DELETE CASCADE,jpeg BLOB NOT NULL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS crm_email_research_runs (
        planned_date TEXT PRIMARY KEY, state TEXT NOT NULL, updated_at TEXT NOT NULL,
        inspected INTEGER NOT NULL, source_remaining INTEGER NOT NULL, note TEXT NOT NULL)""")
    con.execute(
        "CREATE TABLE IF NOT EXISTS crm_email_research_control (id INTEGER PRIMARY KEY CHECK(id=1), paused INTEGER NOT NULL)"
    )
    con.execute("CREATE INDEX IF NOT EXISTS crm_email_research_day ON crm_email_research_leads(planned_date,id)")
    con.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS crm_email_research_phone ON crm_email_research_leads(phone_key) WHERE phone_key!=''"
    )


def next_batch_day(now=None):
    local = (now or datetime.now(outreach.UTC)).astimezone(outreach.LOCAL)
    return (local.date() + timedelta(days=int(local.hour >= 5))).isoformat()


def day_value(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Choose a date in YYYY-MM-DD format.")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ValueError("Choose a valid calendar date.") from exc


def public_link(value):
    if not value:
        return ""
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        if (
            parsed.scheme not in ("https", "http")
            or "." not in host
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in (None, 80, 443)
            or "\\" in value
            or re.search(r"\s", parsed.netloc)
            or re.search(r"[\x00-\x1f]", value)
            or len(value) > 2500
        ):
            raise ValueError()
        if host.lower().endswith((".local", ".localhost", ".internal", ".lan")):
            raise ValueError()
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address is not None and not address.is_global:
            raise ValueError()
    except ValueError as exc:
        raise ValueError("Use public HTTP or HTTPS links for sources and photos.") from exc
    return value.replace(" ", "%20")


def normalized(row):
    if not isinstance(row, dict):
        raise ValueError("Each lead must be an object with named fields.")
    record = {}
    for key in FIELDS:
        raw = row.get(key)
        if raw is None:
            raw = ""
        if key == "selection_score" and isinstance(raw, float):
            raw = str(raw)
        if not isinstance(raw, (str, int)) or isinstance(raw, bool):
            raise ValueError(f"Check {key}.")
        value = " ".join(str(raw).split()).strip()
        if len(value) > (2500 if key in URL_FIELDS else 1200):
            raise ValueError(f"Shorten {key}.")
        record[key] = value
    record["email"] = record["email"].casefold()
    record["state"] = normalize_state(record["state"]) or ""
    missing = [key for key in REQUIRED if not record[key]]
    if missing:
        raise ValueError("Missing or invalid " + ", ".join(missing) + ".")
    if (
        len(record["email"]) > 254
        or not EMAIL.fullmatch(record["email"])
        or not public_phrase(record["company_name"], 180)
    ):
        raise ValueError("Check the published business email and company name.")
    if not all(
        public_phrase(record[k], cap) for k, cap in [("city", 150), ("service", 180), ("outreach_angle", 1000)]
    ):
        raise ValueError("Use plain text for the city, service and suggested ad copy.")
    if record["opening_line"] and not public_phrase(record["opening_line"], 600):
        raise ValueError("Use plain text for the opening line.")
    for key in URL_FIELDS:
        record[key] = public_link(record[key])
    if bool(record["photo_url"]) != bool(record["photo_source_url"]):
        raise ValueError("Include the photo and its source page together.")
    for key in ("photo_width", "photo_height"):
        if record[key] and (not record[key].isdigit() or not 0 < int(record[key]) <= 200000):
            raise ValueError("Use positive pixel dimensions for the photo.")
    data = row.get("thumbnail_jpeg_base64")
    if data:
        if not record["photo_url"] or not isinstance(data, str) or len(data) > 180000:
            raise ValueError("Use a small JPEG preview with the original photo and source page.")
        from PIL import Image

        try:
            with Image.open(io.BytesIO(base64.b64decode(data, validate=True))) as img:
                if img.format != "JPEG" or max(img.size) > 1600 or min(img.size) < 24:
                    raise ValueError()
                img.thumbnail((600, 420))
                output = io.BytesIO()
                img.convert("RGB").save(output, format="JPEG", quality=83)
                record["_thumbnail"] = output.getvalue()
        except (ValueError, OSError, binascii.Error, Image.DecompressionBombError) as exc:
            raise ValueError("The JPEG preview could not be read.") from exc
    return record


def read_rows(payload):
    rows = payload.get("rows")
    if rows is None and isinstance(payload.get("csv"), str):
        reader = csv.DictReader(io.StringIO(payload["csv"].lstrip("\ufeff"), newline=""))
        if not set(REQUIRED).issubset(reader.fieldnames or []):
            raise ValueError("The CSV is missing required column headers.")
        rows = list(reader)
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
        raise ValueError("Import between 1 and 1,000 researched leads.")
    output = []
    for index, row in enumerate(rows, 1):
        try:
            output.append(normalized(row))
        except ValueError as exc:
            raise ValueError(f"Lead {index}: {exc}") from exc
    return output


def identities(record):
    return _identity(
        dict(
            company=record["company_name"],
            location=f"{record['city']}, {record['state']}",
            email=record["email"],
            website=record["website"],
            phone=record["phone"],
        )
    )


def import_batch(payload, *, nightly=False):
    if not isinstance(payload, dict):
        raise ValueError("Provide a dated lead batch.")
    planned = day_value(payload.get("planned_date") or next_batch_day())
    outcomes = []
    if nightly:
        source_rows = payload.get("rows")
        if not isinstance(source_rows, list) or not 1 <= len(source_rows) <= 100:
            raise ValueError("A research worker chunk needs between 1 and 100 companies.")
        rows = []
        for candidate in source_rows:
            try:
                rows.append(normalized(candidate))
            except ValueError:
                # A single malformed public contact may fail validation. Report
                # it back independently so other evidence can still be saved.
                domain = urlsplit(candidate.get("website", "") if isinstance(candidate, dict) else "").hostname
                if not domain:
                    raise ValueError("The research record needs a website identity.")
                outcomes.append((domain.lower().removeprefix("www."), "excluded"))
    else:
        rows = read_rows(payload)
    added = duplicates = held = 0
    excluded = len(outcomes)
    candidates = {}
    with store.connect() as con:
        if nightly:
            outreach.schema(con)
        schema(con)
        con.execute("BEGIN IMMEDIATE")
        paused = is_paused(con)
        available = (
            250
            - con.execute(
                "SELECT count(*) FROM crm_email_research_leads WHERE planned_date=?", (planned,)
            ).fetchone()[0]
            if nightly
            else len(rows)
        )
        crm = {
            r["id"]: dict(r)
            for r in con.execute(
                "SELECT id,company,location,email,phone,website,stage,status,is_test FROM crm_leads"
            )
        }
        by_key = defaultdict(set)
        for lead in crm.values():
            for key in _identity(lead):
                by_key[key].add(lead["id"])
        recorded = set()
        mapped = set()
        for row in con.execute("SELECT record,site_host,lead_id FROM crm_email_research_leads"):
            recorded.update(identities(json.loads(row["record"])))
            recorded.add(("site_host", row["site_host"]))
            if row["lead_id"] is not None:
                mapped.add(row["lead_id"])
        stamp = store.now()
        for record in rows:
            thumbnail = record.pop("_thumbnail", None)
            host = (urlsplit(record["website"]).hostname or "").lower().removeprefix("www.")
            keys = identities(record) | {("site_host", host)}
            if keys & recorded:
                if thumbnail:
                    prior = con.execute(
                        """SELECT id FROM crm_email_research_leads WHERE email=? AND site_host=?
                        AND json_extract(record,'$.photo_url')=? AND json_extract(record,'$.photo_source_url')=?""",
                        (record["email"], host, record["photo_url"], record["photo_source_url"]),
                    ).fetchone()
                    if prior:
                        con.execute(
                            "INSERT OR IGNORE INTO crm_email_research_images VALUES(?,?)", (prior["id"], thumbnail)
                        )
                outcomes.append((host, "duplicate"))
                duplicates += 1
                continue
            if nightly and (added >= available or paused):
                outcomes.append((host, "deferred"))
                continue
            matches = set().union(*(by_key[key] for key in keys))
            lead_id, hold_reason = None, ""
            if len(matches) > 1:
                hold_reason = "Several CRM contacts match this company."
            elif matches:
                lead_id = next(iter(matches))
                if lead_id in mapped:
                    outcomes.append((host, "duplicate"))
                    duplicates += 1
                    continue
                lead = crm[lead_id]
                existing_email = lead["email"].strip().casefold()
                if existing_email and existing_email != record["email"]:
                    hold_reason = "A different email is saved on the existing CRM contact."
            else:
                lead_id = con.execute(
                    """INSERT INTO crm_leads(company,email,phone,website,location,stage,created_at,updated_at)
                    VALUES(?,?,?,?,?,?,?,?)""",
                    (
                        record["company_name"],
                        record["email"],
                        record["phone"],
                        record["website"],
                        f"{record['city']}, {record['state']}",
                        STAGE,
                        stamp,
                        stamp,
                    ),
                ).lastrowid
            if nightly and hold_reason:
                outcomes.append((host, "excluded"))
                excluded += 1
                continue
            phone = phone_key(record["phone"])
            if len(phone) < 10:
                phone = ""
            inserted = con.execute(
                """INSERT INTO crm_email_research_leads
                (lead_id,email,site_host,phone_key,planned_date,imported_at,hold_reason,record) VALUES(?,?,?,?,?,?,?,?)""",
                (lead_id, record["email"], host, phone, planned, stamp, hold_reason, json.dumps(record)),
            )
            if thumbnail:
                con.execute("INSERT INTO crm_email_research_images VALUES(?,?)", (inserted.lastrowid, thumbnail))
            recorded.update(keys)
            if lead_id is not None:
                mapped.add(lead_id)
            added += 1
            held += bool(hold_reason)
            candidates[host] = (lead_id, not matches)
        if nightly and candidates:
            from crm_email_sequence import prepare_candidates

            eligible = {
                r["lead_id"]
                for r in prepare_candidates(
                    con,
                    only_ids=[i for i, _ in candidates.values()],
                    limit=len(candidates),
                    excluded_emails=outreach.exclusions(con),
                )
            }
            for domain, (lead_id, created_here) in candidates.items():
                if lead_id in eligible:
                    outcomes.append((domain, "saved"))
                    continue
                con.execute("DELETE FROM crm_email_research_leads WHERE site_host=?", (domain,))
                if created_here:
                    con.execute("DELETE FROM crm_leads WHERE id=? AND stage=?", (lead_id, STAGE))
                outcomes.append((domain, "excluded"))
                excluded += 1
                added -= 1
        result = dict(imported=added, duplicates=duplicates, identity_holds=held, planned_date=planned)
        if nightly:
            result.update(
                excluded=excluded,
                outcomes=outcomes,
                total=con.execute(
                    "SELECT count(*) FROM crm_email_research_leads WHERE planned_date=?", (planned,)
                ).fetchone()[0],
            )
    return result


def is_paused(con):
    return bool(con.execute("SELECT 1 FROM crm_email_research_control WHERE id=1 AND paused=1").fetchone())


def pause_worker(paused):
    if type(paused) is not bool:
        raise ValueError("Choose whether to pause nightly research.")
    with store.connect() as con:
        schema(con)
        con.execute("INSERT OR REPLACE INTO crm_email_research_control VALUES(1,?)", (int(paused),))
    return dict(paused=paused)


def previously_researched(after=0):
    if not isinstance(after, int) or after < 0:
        raise ValueError("Invalid source page.")
    with store.connect() as con:
        schema(con)
        rows = con.execute(
            "SELECT id,site_host FROM crm_email_research_leads WHERE id>? ORDER BY id LIMIT 1000", (after,)
        ).fetchall()
    return dict(hosts=[r["site_host"] for r in rows], next_after=rows[-1]["id"] if len(rows) == 1000 else None)


def source_page(after=0):
    if not isinstance(after, int) or after < 0:
        raise ValueError("Invalid source page.")
    with store.connect() as con:
        rows = con.execute(
            """SELECT id,company,website,location,need FROM crm_leads WHERE id>?
            AND is_test=0 AND stage IN ('Cold','Outreach') AND status IN ('New','Contacted','Follow-up')
            AND location!='' AND (website!='' OR lower(need) LIKE '%website:%') ORDER BY id LIMIT 300""",
            (after,),
        ).fetchall()
    sources = []
    for row in rows:
        loc = [part.strip() for part in row["location"].split(",") if part.strip()]
        if loc and loc[-1].lower() in ("usa", "us", "united states"):
            loc.pop()
        if len(loc) < 2:
            continue
        state = normalize_state(re.sub(r"\s+\d{5}(?:-\d{4})?$", "", loc[-1]))
        if not state:
            continue
        url = row["website"]
        if not url:
            matched = re.search(r"(?im)^website:\s*(https?://[^\s]+)", row["need"])
            if not matched:
                continue
            url = matched[1]
        sources.append(dict(company_name=row["company"], website=url, city=loc[-2], state=state, priority=35))
    return dict(sources=sources, next_after=rows[-1]["id"] if len(rows) == 300 else None)


def worker_info(day, payload=None):
    day = day_value(day or next_batch_day())
    with store.connect() as con:
        schema(con)
        if payload is not None:
            state = payload.get("state")
            if state not in ("running", "complete", "partial", "paused", "error"):
                raise ValueError("Invalid research worker state.")
            counts = [payload.get(k) for k in ("inspected", "source_remaining")]
            if any(type(value) is not int or not 0 <= value <= 10000000 for value in counts):
                raise ValueError("Invalid research totals.")
            note = payload.get("note", "")
            if not isinstance(note, str) or len(note) > 500:
                raise ValueError("Keep the research update under 500 characters.")
            con.execute(
                """INSERT INTO crm_email_research_runs VALUES(?,?,?,?,?,?) ON CONFLICT(planned_date) DO UPDATE SET
                state=excluded.state,updated_at=excluded.updated_at, inspected=max(crm_email_research_runs.inspected,excluded.inspected),
                source_remaining=excluded.source_remaining,note=excluded.note""",
                (day, state, store.now(), *counts, note),
            )
        info = con.execute("SELECT * FROM crm_email_research_runs WHERE planned_date=?", (day,)).fetchone()
        total = con.execute(
            "SELECT count(*) FROM crm_email_research_leads WHERE planned_date=?", (day,)
        ).fetchone()[0]
        return dict(
            planned_date=day, target=250, total=total, paused=is_paused(con), worker=dict(info) if info else None
        )


def candidate_material(con):
    if not con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='crm_email_research_leads'"
    ).fetchone():
        return {}
    result = {}
    for row in con.execute(
        "SELECT id,lead_id,planned_date,record FROM crm_email_research_leads WHERE hold_reason='' AND lead_id IS NOT NULL"
    ):
        r = json.loads(row["record"])
        opening = r["opening_line"] or f"I saw that you offer {r['service']} in {r['city']}, {r['state']}."
        result[row["lead_id"]] = dict(
            project=r["service"],
            source_url=r["evidence_url"],
            evidence_kind="Company research",
            opening=opening,
            tip=r["outreach_angle"],
            email=r["email"],
            email_source_url=r["email_source_url"],
            planned_date=row["planned_date"],
            batch_rank=row["id"],
        )
    return result


def linked_contact(con, email):
    if not con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='crm_email_research_leads'"
    ).fetchone():
        return None
    row = con.execute(
        """SELECT l.id,l.company,l.phone FROM crm_email_research_leads r JOIN crm_leads l ON l.id=r.lead_id
        WHERE r.email=? AND r.hold_reason='' AND (trim(l.email)='' OR lower(trim(l.email))=r.email)""",
        (email.casefold(),),
    ).fetchone()
    return dict(row) if row else None


def browse(planned=None, mode="planned", page=1, search=""):
    if mode not in ("planned", "sent") or type(page) is not int or not 1 <= page <= 100000:
        raise ValueError("Choose a valid batch view and page.")
    if not isinstance(search, str) or len(search) > 150:
        raise ValueError("Use up to 150 characters to search for a company.")
    planned = day_value(planned) if planned else None
    default = next_batch_day()
    with store.connect() as con:
        outreach.schema(con)
        schema(con)
        # The dates on a folder are Vancouver calendar dates, including DST transitions.
        con.create_function(
            "vancouver_day",
            1,
            lambda value: outreach.parse(value).astimezone(outreach.LOCAL).date().isoformat() if value else None,
        )
        campaign = outreach.campaign_id()
        cte = """WITH firsts AS (
            SELECT email, min(occurred_at) AS first_sent FROM crm_email_events WHERE campaign=? AND kind='initial' GROUP BY email
        )"""
        joins = " FROM crm_email_research_leads r LEFT JOIN firsts f ON f.email=r.email"
        date_field = "r.planned_date" if mode == "planned" else "vancouver_day(f.first_sent)"
        days = [
            dict(r)
            for r in con.execute(
                f"""{cte} SELECT {date_field} AS day,count(*) AS leads {joins}
            WHERE {date_field} IS NOT NULL GROUP BY day ORDER BY day DESC""",
                (campaign,),
            )
        ]
        picked = planned or (default if not days or any(day["day"] == default for day in days) else days[0]["day"])
        conditions = f" WHERE {date_field}=?"
        params = [campaign, picked]
        if search.strip():
            conditions += """ AND (instr(lower(json_extract(r.record,'$.company_name')),?)>0 OR instr(r.email,?)>0
                OR instr(lower(json_extract(r.record,'$.city')),?)>0 OR lower(json_extract(r.record,'$.state'))=?)"""
            params += [search.strip().casefold()] * 4
        total = con.execute(f"{cte} SELECT count(*) {joins}{conditions}", params).fetchone()[0]
        pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        page = min(page, pages)
        query = f"""{cte} SELECT r.*,f.first_sent,
            EXISTS(SELECT 1 FROM crm_email_research_images im WHERE im.research_id=r.id) AS has_thumb,l.stage,l.status AS crm_status,l.is_test,d.lead_id AS draft_exists,
            s.reason AS stop_reason,t.state AS staging_state,
            EXISTS(SELECT 1 FROM crm_email_events v WHERE v.email=r.email AND v.kind IN ('reply','auto_reply')) AS has_reply,
            EXISTS(SELECT 1 FROM crm_email_events v WHERE v.email=r.email AND v.kind IN ('initial','followup','sent_unknown')) AS prior_email
            {joins} LEFT JOIN crm_leads l ON l.id=r.lead_id LEFT JOIN crm_email_drafts d ON d.email=r.email
            LEFT JOIN crm_email_stops s ON s.email=r.email LEFT JOIN crm_email_staging t ON t.email=r.email AND t.list_id=?
            {conditions} ORDER BY r.id LIMIT ? OFFSET ?"""
        rows = []
        for row in con.execute(
            query, [params[0], outreach.staging_id(), *params[1:], PAGE_SIZE, (page - 1) * PAGE_SIZE]
        ):
            rec = json.loads(row["record"])
            if row["stop_reason"]:
                status = "Suppressed"
            elif row["has_reply"]:
                status = "Replied"
            elif row["first_sent"]:
                status = "First email sent"
            elif row["prior_email"]:
                status = "Previous email activity"
            elif (
                row["hold_reason"]
                or row["is_test"]
                or row["stage"] not in ("Cold", "Outreach", STAGE)
                or row["crm_status"] not in ("New", "Contacted", "Follow-up")
            ):
                status = "On hold"
            elif row["staging_state"]:
                status = {
                    "queued": "Queued for verification",
                    "accepted": "In staging list",
                    "skipped": "Skipped",
                }.get(row["staging_state"], "Verification pending")
            elif row["draft_exists"]:
                status = "Draft prepared"
            else:
                status = "Researched"
            rows.append(
                dict(
                    rec,
                    id=row["id"],
                    thumbnail_url=f"/api/email-outreach/scraped-leads/{row['id']}/photo"
                    if row["has_thumb"]
                    else "",
                    lead_id=row["lead_id"],
                    status=status,
                    planned_date=row["planned_date"],
                    first_sent_at=row["first_sent"],
                    imported_at=row["imported_at"],
                    hold_reason=row["hold_reason"] or (row["stop_reason"] if status == "Suppressed" else ""),
                )
            )
        worker = con.execute("SELECT * FROM crm_email_research_runs WHERE planned_date=?", (picked,)).fetchone()
        worker_paused = is_paused(con)
    return dict(
        mode=mode,
        date=picked,
        next_batch_date=default,
        dates=days,
        page=page,
        pages=pages,
        total=total,
        rows=rows,
        worker_paused=worker_paused,
        worker=dict(worker) if worker and mode == "planned" else None,
    )


def photo(item_id):
    with store.connect() as con:
        schema(con)
        row = con.execute("SELECT jpeg FROM crm_email_research_images WHERE research_id=?", (item_id,)).fetchone()
    return row[0] if row else None


def preview(item_id):
    from crm_email_sequence import prepare_candidate

    with store.connect() as con:
        outreach.schema(con)
        schema(con)
        row = con.execute("SELECT * FROM crm_email_research_leads WHERE id=?", (item_id,)).fetchone()
        if not row:
            raise LookupError("Research lead not found.")
        if row["hold_reason"] or not row["lead_id"]:
            return dict(available=False, reason=row["hold_reason"] or "The research is awaiting a CRM match.")
        count = con.execute("SELECT followup_count FROM crm_email_plan WHERE id=1").fetchone()[0]
        draft = prepare_candidate(
            con, row["lead_id"], followup_count=count, excluded_emails=outreach.exclusions(con)
        )
        if not draft or draft["email"] != row["email"]:
            return dict(
                available=False,
                reason="Existing outreach activity, CRM status or identity checks exclude this contact from a new introduction.",
            )
        return dict(available=True, subject=draft["subject"], body=draft["body"], steps=draft["steps"])
