import base64
import csv
import io
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from unittest.mock import patch

import crm_calling
import crm_email_intake as intake
import crm_email_outreach as outreach
import crm_store as store
import crm_web


def fixture(index):
    url = f"https://contractor-{index}.example.test"
    return dict(
        company_name=f"Stone Business {index}",
        email=f"info@contractor-{index}.example.test",
        website=url,
        phone=f"415-555-{index:04d}",
        city="Sacramento",
        state="CA",
        service="stamped patios",
        evidence_url=url + "/patios",
        evidence_excerpt="Stamped patios and walkways.",
        email_source_url=url + "/contact",
        photo_url=url + "/patio.jpg",
        photo_source_url=url + "/gallery",
        outreach_angle="I’d try a stamped patio ad with a finished job photo and ask for the homeowner’s town.",
    )


class IntakeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(
            os.environ,
            BMT_DATA_DIR=temp.name,
            INSTANTLY_CAMPAIGN_ID="test-intake",
            INSTANTLY_API_KEY="",
            INSTANTLY_STAGING_LIST_ID="",
            INSTANTLY_AUTO_ENROLL="",
        )
        env.start()
        self.addCleanup(env.stop)
        self.client = crm_web.app.test_client()
        self.api = "/api/email-outreach/scraped-leads"
        self.headers = {"X-CSRF-Token": "csrf"}
        with self.client.session_transaction() as session:
            session["csrf"] = "csrf"

    def owner(self):
        with self.client.session_transaction() as session:
            session["outreach_operator"] = True

    def batch(self, rows, day="2026-12-09"):
        return intake.import_batch(dict(rows=rows, planned_date=day))

    def test_date_scheduling_winter_summer_and_dst(self):
        for src, expected in [
            ("2026-12-09T11:59:00+00:00", "2026-12-09"),
            ("2026-12-09T12:00:00+00:00", "2026-12-10"),
            ("2026-06-07T11:59:00+00:00", "2026-06-07"),
            ("2026-06-07T12:00:00+00:00", "2026-06-08"),
            ("2026-11-01T09:30:00+00:00", "2026-11-01"),
        ]:
            self.assertEqual(intake.next_batch_day(datetime.fromisoformat(src)), expected)

    def test_authenticated_csv_import_pagination_sources_and_search(self):
        self.assertEqual(self.client.get(self.api).status_code, 403)
        self.assertEqual(
            self.client.post(self.api, json=dict(rows=[fixture(1)]), headers=self.headers).status_code, 403
        )
        self.owner()
        csvbuf = io.StringIO()
        w = csv.DictWriter(csvbuf, fixture(1).keys())
        w.writeheader()
        w.writerows(fixture(n) for n in range(1, 251))
        batch = dict(csv=csvbuf.getvalue(), planned_date="2026-12-09")
        self.assertEqual(self.client.post(self.api, json=batch).status_code, 403)
        r = self.client.post(self.api, json=batch, headers=self.headers)
        self.assertEqual((r.status_code, r.json["imported"]), (200, 250))
        result = self.client.get(self.api + "?date=2026-12-09&page=11").json
        self.assertEqual((result["total"], result["pages"], len(result["rows"])), (250, 11, 10))
        row = result["rows"][-1]
        self.assertEqual(
            (row["company_name"], row["first_sent_at"], row["status"]), ("Stone Business 250", None, "Researched")
        )
        self.assertEqual(row["photo_source_url"], fixture(250)["photo_source_url"])
        self.assertEqual(self.client.get(self.api + "?q=Business+240").json["total"], 1)
        self.assertEqual(self.client.get(self.api + "?q=%25").json["total"], 0)
        self.assertEqual(self.client.get(self.api + "?mode=sent").json["total"], 0)
        for query in ("?date=2026-02-30", "?page=abc", "?mode=unknown"):
            self.assertEqual(self.client.get(self.api + query).status_code, 400)
        self.assertEqual(intake.browse("2026-12-09", page=100)["page"], 11)

    def test_private_thumbnail_and_retry_enrichment(self):
        from PIL import Image

        preview = io.BytesIO()
        Image.new("RGB", (160, 120), "green").save(preview, format="JPEG")
        row = fixture(1)
        self.batch([row])
        with_photo = dict(row, thumbnail_jpeg_base64=base64.b64encode(preview.getvalue()).decode())
        self.assertEqual(self.batch([with_photo])["duplicates"], 1)
        rec = intake.browse()["rows"][0]
        url = rec["thumbnail_url"]
        self.assertTrue(url.endswith("/photo"))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.owner()
        response = self.client.get(url)
        self.assertEqual(response.mimetype, "image/jpeg")
        with Image.open(io.BytesIO(response.data)) as small:
            self.assertEqual(small.size, (160, 120))
        with self.assertRaisesRegex(ValueError, "JPEG preview"):
            self.batch([dict(fixture(2), thumbnail_jpeg_base64="not valid jpeg")])

    def test_import_retry_and_two_concurrent_uploads_preserve_original_date_and_evidence(self):
        rows = [fixture(n) for n in range(1, 31)]
        self.batch([rows[0]])
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: self.batch(rows, "2026-12-10"), range(2)))
        self.assertEqual(sum(r["imported"] for r in results), 29)
        self.assertEqual(sum(r["duplicates"] for r in results), 31)
        self.assertEqual(intake.browse("2026-12-09")["rows"][0]["email"], rows[0]["email"])
        self.assertEqual(intake.browse("2026-12-10")["total"], 29)

    def test_invalid_row_rolls_back_entire_batch(self):
        for change in (
            {"email_source_url": ""},
            {"email": "not an address"},
            {"photo_source_url": ""},
            {"state": "Canada"},
            {"website": "https://127.0.0.1/test"},
            {"evidence_url": "javascript:alert(1)"},
            {"photo_url": "https://user:password@images.example.org/a.jpg"},
        ):
            bad = dict(fixture(2), **change)
            with self.assertRaisesRegex(ValueError, "Lead 2"):
                self.batch([fixture(1), bad])
            self.assertEqual(intake.browse()["total"], 0)

    def test_existing_contact_status_and_privacy_are_preserved(self):
        row = fixture(1)
        lid = store.add_lead(row["company_name"], phone=row["phone"], stage="Cold", location="Sacramento, CA")
        self.batch([row])
        self.assertEqual(store.get_lead(lid)["email"], "")
        with store.connect() as con:
            self.assertEqual(intake.linked_contact(con, row["email"])["id"], lid)
            self.assertEqual(intake.candidate_material(con)[lid]["email_source_url"], row["email_source_url"])
        self.assertEqual(intake.browse()["rows"][0]["lead_id"], lid)
        self.assertTrue(intake.preview(1)["available"])
        blocked = fixture(2)
        store.add_lead(blocked["company_name"], phone=blocked["phone"], email=blocked["email"], stage="Prospect")
        self.batch([blocked])
        self.assertFalse(intake.preview(2)["available"])
        self.assertEqual(intake.browse()["rows"][1]["status"], "On hold")

    def test_identity_conflict_is_retained_and_blocked(self):
        a, b = fixture(7), fixture(8)
        store.add_lead(a["company_name"], phone=a["phone"], email=a["email"], stage="Cold")
        store.add_lead(b["company_name"], phone=b["phone"], email=b["email"], stage="Cold")
        payload = dict(fixture(9), phone=a["phone"], email=b["email"])
        self.assertEqual(self.batch([payload])["identity_holds"], 1)
        rx = intake.browse()["rows"][0]
        self.assertIsNone(rx["lead_id"])
        self.assertFalse(intake.preview(rx["id"])["available"])
        with store.connect() as con:
            self.assertIsNone(intake.linked_contact(con, b["email"]))
        other = dict(fixture(10), phone=a["phone"])
        self.assertEqual(self.batch([other])["duplicates"], 1)

    def test_private_research_not_in_pipeline_and_no_real_sends(self):
        with patch("requests.sessions.Session.request", side_effect=AssertionError("Network access on intake")):
            self.batch([fixture(1)])
            row = intake.browse()["rows"][0]
            lid = row["lead_id"]
            draft = intake.preview(row["id"])
            self.assertIn(fixture(1)["outreach_angle"], draft["body"])
            self.assertIn("388,917.18", draft["body"])
            self.assertEqual(len(draft["steps"]), 4)
            self.assertTrue(draft["available"])
            shared_paths = (
                "/api/leads",
                "/api/followups",
                "/api/booking/jobs",
                "/api/outreach-inbox",
                "/api/calling/called",
                "/api/calling/lists",
                "/api/calling/lists/schedule:research",
                "/api/customers",
            )
            for path in shared_paths:
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200, path)
                self.assertNotIn("Stone Business", response.get_data(as_text=True), path)
                self.assertNotIn("contractor-1.example", response.get_data(as_text=True), path)
            for path in (
                f"/api/leads/{lid}/notes",
                f"/api/leads/{lid}/appointment-email",
                f"/api/leads/{lid}/sales-call",
                f"/api/leads/{lid}/presentation-data",
                f"/api/customers/{lid}",
                f"/sales-presentation/{lid}",
                self.api + "/1/preview",
            ):
                self.assertIn(self.client.get(path).status_code, (403, 404), path)
            self.assertEqual(
                self.client.post(f"/api/leads/{lid}/seen", json={}, headers=self.headers).status_code, 404
            )
            self.assertEqual(
                store.counts([store.get_lead(lid)], datetime.now(timezone.utc).date()),
                dict(new=0, due=0, booked=0),
            )
            with store.connect() as con:
                for table in ("crm_email_events", "crm_email_staging", "crm_notes"):
                    self.assertEqual(con.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)

    def test_first_confirmed_sends_group_by_actual_local_day(self):
        self.batch([fixture(1), fixture(2)])
        addr = fixture(1)["email"]
        events = [
            ("real1", "initial", "2026-12-10T06:58:00+00:00", addr),
            ("real2", "initial", "2026-12-10T07:02:00+00:00", addr),
            ("followup", "followup", "2026-12-16T20:00:00+00:00", addr),
            ("unknown", "sent_unknown", "2026-12-11T06:00:00+00:00", fixture(2)["email"]),
        ]
        with store.connect() as con:
            outreach.schema(con)
            for key, kind, stamp, email in events:
                con.execute(
                    "INSERT INTO crm_email_events VALUES(?,?,?,?,?,?,?)",
                    (key, "test-intake", email, kind, stamp, None, ""),
                )
        self.assertEqual(intake.browse("2026-12-09", "sent")["total"], 1)
        self.assertEqual(intake.browse("2026-12-10", "sent")["total"], 0)
        self.assertEqual(intake.browse("2026-12-09")["rows"][1]["status"], "Previous email activity")
        self.assertFalse(intake.preview(1)["available"])

    def test_explicit_later_call_list_import_uses_shared_source_fields(self):
        row = fixture(1)
        self.batch([row])
        lid = intake.browse()["rows"][0]["lead_id"]
        l = crm_calling.import_list(
            "New calling sheet",
            [
                dict(
                    company=row["company_name"],
                    phone=row["phone"],
                    email="",
                    location="Sacramento, CA",
                    need="From calling sheet",
                    website="",
                    contact="Michael",
                    call_zone="",
                )
            ],
            commit=True,
        )
        self.assertEqual((l["new"], l["existing"]), (0, 1))
        shared = store.get_lead(lid)
        self.assertEqual((shared["stage"], shared["email"], shared["need"]), ("Cold", "", "From calling sheet"))
        self.assertEqual(intake.browse()["rows"][0]["email"], row["email"])


if __name__ == "__main__":
    unittest.main()
