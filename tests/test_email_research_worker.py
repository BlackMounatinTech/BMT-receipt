import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import crm_email_intake as intake
import crm_store as store
import crm_web
from email_research_worker import discovery, runner, sites


def record(i):
    url = f"https://site{i}.example.test"
    return dict(
        company_name=f"Stoneworks {i}",
        website=url,
        phone=f"424-555-{i:04d}",
        city="Aurora",
        state="CO",
        service="paver patios",
        email=f"office@site{i}.example.test",
        evidence_url=url + "/patios",
        email_source_url=url + "/contact",
        outreach_angle="I would try an ad focused on paver patios with a finished photo from the yard.",
    )


class AgentServer:
    def __init__(self, client, headers):
        self.client, self.headers = client, headers
        self.paths = []

    def call(self, query=None, payload=None):
        self.paths.append((query, payload and payload["action"]))
        result = (
            self.client.post(runner.ROUTE, json=payload, headers=self.headers)
            if payload
            else self.client.get(runner.ROUTE, query_string=query)
        )
        assert result.status_code == 200, result.get_data(as_text=True)
        return result.get_json()


class NightlyResearchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name)
        env = patch.dict(
            os.environ, BMT_DATA_DIR=str(self.temp / "crm"), INSTANTLY_API_KEY="", INSTANTLY_AUTO_ENROLL=""
        )
        env.start()
        self.addCleanup(env.stop)
        self.client = crm_web.app.test_client()
        with self.client.session_transaction() as s:
            s.update(csrf="csrf", outreach_operator=True)
        self.c = AgentServer(self.client, {"X-CSRF-Token": "csrf"})
        self.db = runner.connect(self.temp / "research.db")
        self.addCleanup(self.db.close)
        self.day = "2026-12-09"
        self.now = lambda: datetime.fromisoformat("2026-12-09T03:30:00+00:00")

    def test_night_boundary_catchup_and_summer_winter_zone(self):
        for src, expected in [
            ("2026-12-09T02:59:00+00:00", None),
            ("2026-12-09T03:00:00+00:00", self.day),
            ("2026-12-09T11:59:59+00:00", self.day),
            ("2026-12-09T12:00:00+00:00", None),
            ("2026-06-12T03:00:00+00:00", "2026-06-12"),
        ]:
            self.assertEqual(runner.research_day(datetime.fromisoformat(src)), expected)

    def test_local_off_without_source_or_outside_window(self):
        local = self.temp / "cfg.json"
        with (
            patch.object(runner, "SETTINGS", local),
            patch.object(runner, "CRM", side_effect=AssertionError("unexpected network")),
        ):
            self.assertEqual(runner.tick(), "disabled")
            local.write_text(json.dumps({"enabled": True, "overture": False}))
            self.assertEqual(runner.tick(), "disabled")

    def test_open_data_records_use_us_primary_site_and_credit(self):
        origin = "https://stac.overturemaps.org/release/item.json"
        row = dict(
            id="example-id",
            names={"primary": "Miller Excavation"},
            taxonomy={"primary": "excavation_contractor"},
            confidence=0.89,
            operating_status="open",
            websites=["https://facebook.com/miller", "https://miller.example.org"],
            addresses=[dict(locality="Denver", region="US-CO", country="US")],
            sources=[dict(dataset="Example", license="CC0")],
        )
        good = discovery.source_record(row, origin, "sample")
        self.assertEqual((good["website"], good["state"]), ("https://miller.example.org", "CO"))
        self.assertIn("CC0", good["discovery_credit"])
        for bad in (
            dict(row, operating_status="closed"),
            dict(row, websites=["https://facebook.com"]),
            dict(row, addresses=[dict(locality="Vancouver", region="CA-BC", country="CA")]),
            dict(row, names={"primary": "Miller Concrete Supply"}),
        ):
            self.assertIsNone(discovery.source_record(bad, origin, "sample"))

    def test_anonymous_site_proof_uses_primary_source_and_skips_optouts(self):
        seed = dict(record(1), website="https://stoneworks-one.test")
        host = seed["website"]
        hit = []
        body = """<html><head><title>Stoneworks 1</title></head><body><h1>Stoneworks 1</h1>
            <h2>Paver patios</h2><p>We design and install paver patios in Aurora, CO 80010.</p>
            <a href="mailto:office@stoneworks-one.test">Contact</a><a href="tel:+14245550001">(424) 555-0001</a></body></html>"""

        def probe(url, allowed, kind="html", limit=4000000):
            hit.append(url)
            self.assertTrue(allowed(sites.host(url)))
            if url.endswith("/robots.txt"):
                return 404, url, b""
            return 200, url, body.encode()

        with (
            patch.object(sites, "fetch", side_effect=probe),
            patch.object(sites, "accepts_mail", return_value=True),
        ):
            found = sites.inspect(seed, {"CO": "Colorado"})
            self.assertEqual(
                (found["email"], found["email_source_url"], found["service"]),
                ("office@stoneworks-one.test", host + "/", "paver patios"),
            )
            self.assertNotIn("photo_url", found)
            body = body.replace("<h2>", "<p>No solicitations.</p><h2>")
            self.assertIsNone(sites.inspect(seed, {"CO": "Colorado"}))
        self.assertTrue(all(u.startswith(host) for u in hit))

    def test_worker_only_import_is_capped_and_suppresses_prospects(self):
        intake.import_batch(dict(planned_date=self.day, rows=[record(i) for i in range(1, 248)]))
        excluded = record(248)
        store.add_lead(
            excluded["company_name"], phone=excluded["phone"], email=excluded["email"], stage="Prospect"
        )
        chunk = [excluded, record(249), record(250), record(251), record(252)]
        answer = self.c.call(payload=dict(action="import", planned_date=self.day, rows=chunk))
        self.assertEqual(answer["excluded"], 1)
        self.assertEqual(answer["total"], 249)
        answer = self.c.call(payload=dict(action="import", planned_date=self.day, rows=[record(251), record(252)]))
        self.assertEqual((answer["total"], answer["imported"]), (250, 1))
        self.assertIn(["site252.example.test", "deferred"], answer["outcomes"])
        self.assertEqual(intake.worker_info(self.day)["total"], 250)
        self.assertEqual(len(store.list_leads()), 1)

    def test_bad_public_record_cannot_block_other_eligible_companies(self):
        bad = dict(record(7), email="invalid")
        result = self.c.call(payload=dict(action="import", planned_date=self.day, rows=[bad, record(8)]))
        self.assertEqual((result["total"], result["excluded"]), (1, 1))
        self.assertEqual(dict(result["outcomes"])[sites.host(bad["website"])], "excluded")

    def test_pause_suspends_research_and_inflight_import(self):
        self.c.call(payload=dict(action="pause", paused=True))
        result = self.c.call(payload=dict(action="import", planned_date=self.day, rows=[record(1)]))
        self.assertEqual((result["imported"], result["outcomes"]), (0, [["site1.example.test", "deferred"]]))
        with patch.object(runner, "top_up", side_effect=AssertionError("started while paused")):
            self.assertEqual(runner.run({}, self.db, self.c, self.day, self.now), "paused")
        self.c.call(payload=dict(action="pause", paused=False))
        self.assertFalse(intake.worker_info(self.day)["paused"])

    def test_replay_and_pause_prevent_external_sends(self):
        seeds = self.temp / "source.json"
        seeds.write_text(json.dumps([record(i) for i in range(1, 256)]))
        cfg = {"sources_file": str(seeds), "overture": False}

        def inspect_seed(seed, _states):
            i = int(seed["company_name"].split()[-1])
            return record(i)

        with (
            patch.object(sites, "inspect", side_effect=inspect_seed),
            patch("requests.sessions.Session.request", side_effect=AssertionError("unapproved provider")),
        ):
            self.assertEqual(runner.run(cfg, self.db, self.c, self.day, self.now), "complete")
            self.assertEqual(runner.run(cfg, self.db, self.c, self.day, self.now), "complete")
            info = intake.worker_info(self.day)
            self.assertEqual(info["total"], 250)
            self.assertEqual(info["worker"]["state"], "complete")
            self.assertLessEqual(info["worker"]["inspected"], 255)
            self.assertEqual(intake.browse(self.day, mode="sent")["total"], 0)
            self.assertEqual(len(store.list_leads()), 0)
            self.assertEqual(self.client.get("/api/email-outreach").json["drafts"], [])
            self.assertFalse(any(action not in ("status", "import", None) for _, action in self.c.paths))
            with store.connect() as con:
                self.assertEqual(con.execute("SELECT count(*) FROM crm_email_staging").fetchone()[0], 0)

    def test_unacknowledged_batch_retries_without_duplicate_storage(self):
        seed = record(1)
        runner.seed_rows(self.db, [seed])
        self.db.execute("UPDATE sites SET state='qualified',payload=?", (json.dumps(seed),))
        self.db.commit()
        original = self.c.call

        def unreliable(query=None, payload=None):
            original(query, payload)
            raise TimeoutError("Lost response")

        self.c.call = unreliable
        with self.assertRaises(TimeoutError):
            runner.upload(self.c, self.db, self.day)
        self.assertEqual(self.db.execute("SELECT state FROM sites").fetchone()[0], "qualified")
        self.c.call = original
        self.assertEqual(runner.upload(self.c, self.db, self.day), 1)
        self.assertEqual(self.db.execute("SELECT state FROM sites").fetchone()[0], "duplicate")
        self.assertEqual(intake.worker_info(self.day)["total"], 1)

    def test_private_routes_and_status_counts_for_250_done(self):
        self.assertEqual(self.client.post(runner.ROUTE, json={"action": "pause", "paused": True}).status_code, 403)
        anonymous = crm_web.app.test_client()
        for path in (runner.ROUTE, runner.ROUTE + "?sources=seen", runner.ROUTE + "?sources=crm"):
            self.assertEqual(anonymous.get(path).status_code, 403)
        intake.import_batch(dict(planned_date=self.day, rows=[record(1)]))
        self.assertEqual(self.c.call(query={"sources": "seen"})["hosts"], ["site1.example.test"])
        self.assertEqual(self.c.call(query={"sources": "crm"})["sources"], [])
        self.c.call(
            payload=dict(
                action="status",
                state="partial",
                inspected=12,
                source_remaining=8,
                planned_date=self.day,
                note="12 checked.",
            )
        )
        self.assertEqual(intake.browse(self.day)["worker"]["inspected"], 12)


if __name__ == "__main__":
    unittest.main()
