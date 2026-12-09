"""Prepare the next 05:00 Vancouver research batch using public company websites."""

import fcntl
import http.cookiejar
import json
import os
import re
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, Request, build_opener

from crm_outreach_intelligence import STATE_NAMES, normalize_state
from . import discovery, sites

LOCAL = timezone(-timedelta(hours=7), "Vancouver")
SETTINGS = Path.home() / ".config/bmt-email-research/settings.json"
DATA = Path.home() / ".local/share/bmt-email-research"
AUTH = Path.home() / ".config/bmt-outreach-system/config.json"
ROUTE = "/api/email-outreach/research-worker"
TARGET = 250
WORKERS = 6


def research_day(moment):
    local = moment.astimezone(LOCAL)
    if local.hour >= 20:
        return (local.date() + timedelta(days=1)).isoformat()
    if local.hour < 5:
        return local.date().isoformat()
    return None


class SameOrigin(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl)[:2] != urlsplit(req.full_url)[:2]:
            raise ValueError("The CRM redirected outside its configured origin.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class CRM:
    def __init__(self, config):
        self.base = config["base_url"].rstrip("/")
        if not self.base.startswith("https://"):
            raise ValueError("The CRM connection must use HTTPS.")
        self.key = config["key"]
        self.opener = build_opener(SameOrigin(), HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.csrf = None

    def call(self, query=None, payload=None):
        if not self.csrf:
            with self.opener.open(self.base + "/", timeout=30) as response:
                page = response.read(3000000).decode()
            token = re.search(r'name="csrf" content="([^"]+)"', page)
            if not token:
                raise ValueError("The CRM did not return its session token.")
            self.csrf = token[1]
        url = self.base + ROUTE + ("?" + urlencode(query) if query else "")
        req = Request(
            url,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={
                "Content-Type": "application/json",
                "X-BMT-Outreach-Key": self.key,
                "X-CSRF-Token": self.csrf,
            },
        )
        try:
            with self.opener.open(req, timeout=45) as response:
                return json.load(response)
        except HTTPError as exc:
            raise ValueError("CRM research endpoint returned HTTP " + str(exc.code) + ".") from None


def connect(path):
    db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    db.executescript("""CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY,v TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sites(host TEXT PRIMARY KEY,seed TEXT NOT NULL,priority INTEGER NOT NULL,
          state TEXT NOT NULL DEFAULT 'new',checked TEXT NOT NULL DEFAULT '',payload TEXT);
        CREATE TABLE IF NOT EXISTS seen(host TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS images(digest TEXT PRIMARY KEY,host TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS sites_queue ON sites(state,priority DESC,host);
        CREATE TABLE IF NOT EXISTS runs(day TEXT PRIMARY KEY,inspected INTEGER NOT NULL DEFAULT 0, complete INTEGER NOT NULL DEFAULT 0);""")
    return db


def setting(db, key, default):
    row = db.execute("SELECT v FROM settings WHERE k=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def set_value(db, key, value):
    db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, json.dumps(value)))


def seed_rows(db, rows):
    added = 0
    for value in rows:
        if not isinstance(value, dict):
            continue
        website = discovery.trustworthy_site(value.get("website", ""))
        name = sites.clean(value.get("company_name"), 180)
        city = sites.clean(value.get("city"), 140)
        state = normalize_state(value.get("state"))
        if not (website and name and city and state):
            continue
        seed = dict(website=website, company_name=name, city=city, state=state)
        source = sites.site_url(value.get("discovery_source_url", ""))
        if source:
            seed.update(
                discovery_source_url=source, discovery_credit=sites.clean(value.get("discovery_credit"), 700)
            )
        priority = int(value.get("priority") or 0)
        domain = sites.host(website)
        added += db.execute(
            """INSERT OR IGNORE INTO sites(host,seed,priority)
            SELECT ?,?,? WHERE NOT EXISTS(SELECT 1 FROM seen WHERE host=?)""",
            (domain, json.dumps(seed), max(0, min(300, priority)), domain),
        ).rowcount
    db.commit()
    return added


def eligible_pool(db):
    return db.execute("SELECT count(*) FROM sites WHERE state IN ('new','qualified')").fetchone()[0]


def maintain_cache(db, day):
    if setting(db, "maintenance_day", "") == day:
        return
    # The CRM remains the permanent deduplication record. These local indexes
    # accelerate public research and can be trimmed without losing a draft.
    db.execute("""DELETE FROM sites WHERE rowid IN (
        SELECT rowid FROM sites WHERE state NOT IN ('new','qualified')
        ORDER BY checked DESC, rowid DESC LIMIT -1 OFFSET 18000)""")
    db.execute(
        "DELETE FROM seen WHERE rowid IN (SELECT rowid FROM seen ORDER BY rowid DESC LIMIT -1 OFFSET 50000)"
    )
    db.execute(
        "DELETE FROM images WHERE rowid IN (SELECT rowid FROM images ORDER BY rowid DESC LIMIT -1 OFFSET 30000)"
    )
    db.execute("DELETE FROM runs WHERE day IN (SELECT day FROM runs ORDER BY day DESC LIMIT -1 OFFSET 120)")
    for name in ("status.log", "errors.log"):
        log = DATA / name
        if log.is_file() and log.stat().st_size > 1024 * 1024:
            log.replace(DATA / (name + ".previous"))
    set_value(db, "maintenance_day", day)
    db.commit()


def top_up(db, cfg, c, day):
    maintain_cache(db, day)
    loc = cfg.get("sources_file")
    if loc and Path(loc).is_file():
        file = Path(loc)
        version = [file.stat().st_size, file.stat().st_mtime_ns]
        if setting(db, "source_version", []) != version:
            seed_rows(db, json.loads(file.read_text()))
            set_value(db, "source_version", version)
            db.commit()
    if setting(db, "crm_sync", "") != day:
        after = setting(db, "seen_after", 0)
        while True:
            previous = c.call(query={"sources": "seen", "after": after})
            db.executemany("INSERT OR IGNORE INTO seen VALUES(?)", [(h,) for h in previous["hosts"]])
            db.execute(
                "UPDATE sites SET state='saved',payload=NULL WHERE state IN ('new','qualified') AND host IN (SELECT host FROM seen)"
            )
            after = previous.get("next_after")
            if not after:
                break
            set_value(db, "seen_after", after)
            db.commit()
        after = 0
        while True:
            snap = c.call(query={"sources": "crm", "after": after})
            seed_rows(db, snap["sources"])
            after = snap.get("next_after")
            if not after:
                break
        set_value(db, "crm_sync", day)
        db.commit()
    if not cfg.get("overture") or eligible_pool(db) >= 800:
        return
    index = discovery.catalog(setting(db, "catalog", {}))
    set_value(db, "catalog", index)
    cursor = setting(db, "cursor", {})
    position = cursor.get("position") if cursor.get("release") == index["release"] else None
    for seeds, position in discovery.read_groups(index, position, 45):
        seed_rows(db, seeds)
        set_value(db, "cursor", {"position": position, "release": index["release"]})
        db.commit()
        if eligible_pool(db) >= 1150:
            break


def progress(c, db, day, state, note):
    count = db.execute("SELECT inspected FROM runs WHERE day=?", (day,)).fetchone()[0]
    return c.call(
        payload=dict(
            action="status",
            planned_date=day,
            state=state,
            inspected=count,
            source_remaining=eligible_pool(db),
            note=note,
        )
    )


def upload(c, db, day):
    rows = db.execute(
        "SELECT host,payload FROM sites WHERE state='qualified' ORDER BY priority DESC,host LIMIT 35"
    ).fetchall()
    if not rows:
        return None
    result = c.call(payload=dict(action="import", planned_date=day, rows=[json.loads(r["payload"]) for r in rows]))
    supplied = {r["host"] for r in rows}
    outcomes = {host: status for host, status in result.get("outcomes", []) if host in supplied}
    if set(outcomes) != supplied:
        raise ValueError("Incomplete CRM acknowledgement; saved research will retry.")
    for h, state in outcomes.items():
        if state == "deferred":
            continue
        if state not in ("saved", "duplicate", "excluded"):
            raise ValueError("Unrecognized CRM acknowledgement.")
        db.execute("UPDATE sites SET state=?,payload=NULL WHERE host=?", (state, h))
    db.commit()
    return result["total"]


def inspect_chunk(db, day):
    rows = db.execute(
        "SELECT host,seed FROM sites WHERE state='new' ORDER BY priority DESC,host LIMIT 30"
    ).fetchall()
    if not rows:
        return 0

    def get(row):
        try:
            return sites.inspect(json.loads(row["seed"]), STATE_NAMES)
        except (ValueError, OSError, UnicodeError, OverflowError):
            return None

    stamp = sites.now()
    with ThreadPoolExecutor(WORKERS) as pool:
        for row, record in zip(rows, pool.map(get, rows)):
            if record:
                digest = record.pop("photo_file_hash", None)
                if digest:
                    db.execute("INSERT OR IGNORE INTO images VALUES(?,?)", (digest, row["host"]))
                    if (
                        db.execute("SELECT host FROM images WHERE digest=?", (digest,)).fetchone()[0]
                        != row["host"]
                    ):
                        for k in tuple(record):
                            if k.startswith("photo_"):
                                record.pop(k)
                db.execute(
                    "UPDATE sites SET state='qualified',payload=?,checked=?,priority=priority+? WHERE host=?",
                    (json.dumps(record), stamp, 10 * bool(record.get("photo_url")), row["host"]),
                )
            else:
                db.execute("UPDATE sites SET state='unqualified',checked=? WHERE host=?", (stamp, row["host"]))
            db.execute("UPDATE runs SET inspected=inspected+1 WHERE day=?", (day,))
            db.commit()
    return len(rows)


def run(cfg, db, c, day, clock=lambda: datetime.now(timezone.utc), budget_seconds=690):
    db.execute("INSERT OR IGNORE INTO runs(day) VALUES(?)", (day,))
    db.commit()
    if db.execute("SELECT complete FROM runs WHERE day=?", (day,)).fetchone()[0]:
        return "complete"
    status = c.call(query={"date": day})
    if status.get("paused"):
        return "paused"
    if status["total"] >= TARGET:
        progress(c, db, day, "complete", f"{status['total']} researched companies are saved for this date.")
        db.execute("UPDATE runs SET complete=1 WHERE day=?", (day,))
        db.commit()
        return "complete"
    deadline = time.monotonic() + budget_seconds
    count = status["total"]
    progress(c, db, day, "running", "Checking public company sources.")
    try:
        top_up(db, cfg, c, day)
    except Exception as exc:
        if not eligible_pool(db):
            progress(
                c, db, day, "error", "Source refresh unavailable. The Mac will retry during the research window."
            )
            raise
        print("Source refresh deferred (" + type(exc).__name__ + ").", flush=True)
    while time.monotonic() < deadline and research_day(clock()) == day:
        amount = upload(c, db, day)
        if amount is not None:
            count = amount
            if count >= TARGET:
                progress(c, db, day, "complete", f"{count} researched companies are saved for this date.")
                db.execute("UPDATE runs SET complete=1 WHERE day=?", (day,))
                db.commit()
                return "complete"
        if amount is None and not inspect_chunk(db, day):
            break
        if amount is not None and c.call(query={"date": day}).get("paused"):
            return "paused"
    remaining = eligible_pool(db)
    note = f"{count} of {TARGET} saved. " + (
        "The Mac will continue during the research window."
        if remaining or cfg.get("overture")
        else "Add contractor websites to the source pool."
    )
    progress(c, db, day, "partial", note)
    return "partial"


def tick():
    if not SETTINGS.is_file():
        return "disabled"
    cfg = json.loads(SETTINGS.read_text())
    if cfg.get("enabled") is not True or not (cfg.get("overture") or cfg.get("sources_file")):
        return "disabled"
    day = research_day(datetime.now(timezone.utc))
    if not day:
        return "outside window"
    DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (DATA / "worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return "running"
        db = connect(DATA / "research.sqlite3")
        try:
            crm = CRM(json.loads(AUTH.read_text()))
            try:
                return run(cfg, db, crm, day)
            except Exception:
                if db.execute("SELECT 1 FROM runs WHERE day=?", (day,)).fetchone():
                    try:
                        progress(
                            crm,
                            db,
                            day,
                            "error",
                            "Research was interrupted. The Mac will retry during the research window.",
                        )
                    except Exception:
                        pass
                raise
        finally:
            db.close()


if __name__ == "__main__":
    os.umask(0o077)
    try:
        state = tick()
        if state not in ("disabled", "outside window", "complete"):
            print(sites.now(), state, flush=True)
    except Exception as exc:
        print(
            sites.now(),
            "Research check failed (" + type(exc).__name__ + "). Will retry.",
            file=sys.stderr,
            flush=True,
        )
        sys.exit(1)
