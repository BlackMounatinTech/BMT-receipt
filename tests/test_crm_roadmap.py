import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import crm_roadmap as model


class RoadmapTests(unittest.TestCase):
    def test_full_dated_horizon_and_fixed_milestones(self):
        rows = model.monthly_plan()
        self.assertEqual(len(rows), 14)
        self.assertEqual(rows[0]['month_start'], '2026-12-01')
        self.assertEqual(rows[-1]['month_end'], '2028-01-31')
        self.assertEqual(rows[0]['new_clients'], 5)
        self.assertEqual(rows[1]['active_floor'], 25)
        self.assertEqual(rows[1]['new_clients'], 21)
        self.assertGreaterEqual(rows[1]['ending_clients'], 25)
        self.assertEqual(rows[1]['target_date'], '2027-01-31')
        self.assertEqual(rows[12]['active_floor'], 1000)

    def test_every_month_backsolves_clients_and_rounds_the_funnel(self):
        opening = 0
        for row in model.monthly_plan():
            self.assertAlmostEqual(row['opening_clients'], opening)
            self.assertAlmostEqual(row['ending_clients'], opening * .98 + row['new_clients'])
            self.assertGreaterEqual(row['ending_clients'], row['active_floor'])
            self.assertLess(row['ending_clients'] - row['active_floor'], 1.000001)
            self.assertGreaterEqual(row['held'] * .30, row['new_clients'])
            self.assertGreaterEqual(row['bookings'] * .75, row['held'])
            self.assertGreaterEqual(row['dials'] * .05, row['bookings'])
            self.assertEqual(row['new_clients'], row['gross_new_clients'])
            opening = row['ending_clients']
        self.assertEqual(model.funnel(25), {'held_meetings': 84, 'held': 84,
                         'bookings': 112, 'dials': 2240, 'minimum_held_meetings': 84,
                         'minimum_bookings': 112, 'minimum_dials': 2240})

    def test_plan_is_frontloaded_and_not_300_clients_in_month_one(self):
        rows = model.monthly_plan()
        self.assertGreaterEqual(rows[6]['ending_clients'], 650)
        self.assertGreaterEqual(rows[10]['ending_clients'], 1000)
        self.assertTrue(all(row['new_clients'] < 300 for row in rows))
        self.assertLess(sum(row['new_clients'] for row in rows[10:13]), 100)

    def test_staff_is_retained_and_hiring_dates_precede_productivity(self):
        previous = {key: 0 for key in model.monthly_plan()[0]['staffing']}
        for row in model.monthly_plan():
            for key, count in row['staffing'].items():
                self.assertGreaterEqual(count, previous[key])
            previous = row['staffing']
            for event in row['hire_events']:
                self.assertLessEqual(event['recruit_start'], event['paid_start'])
                self.assertLess(event['paid_start'], event['productive_date'])
                self.assertEqual(event['paid_start'][:7], row['month_key'])

    def test_daily_frontload_distinguishes_activity_from_downstream_results(self):
        day = model.roadmap()['daily_frontload']
        self.assertEqual(sum(day['time_budget_minutes'].values()), 14 * 60)
        self.assertEqual(day['target_dials'], 250)
        self.assertEqual(day['expected_bookings'], 250 * .05)
        self.assertEqual(day['dials_for_eight_expected_bookings'], 160)
        self.assertIn('not same-day promises', day['timing_note'])

    def test_january_has_paid_closer_cover_for_founder_calendar_capacity(self):
        rows = model.monthly_plan()
        january = rows[1]
        capacity = january['sales_capacity_required']
        self.assertAlmostEqual(capacity['founder_held_meeting_capacity'], 21 * 3 * .85 * .75)
        self.assertEqual(january['staffing']['sales_closers'], .5)
        hired_held_capacity = january['staffing']['sales_closers'] * 21 * 5 * .85
        self.assertGreaterEqual(capacity['founder_held_meeting_capacity'] + hired_held_capacity,
                                january['held_meetings'])
        event = next(e for e in rows[0]['hire_events'] if e['role'] == 'sales_closers')
        self.assertEqual(event['new_fte'], .5)
        self.assertEqual(event['paid_start'], '2026-12-18')
        self.assertEqual(event['productive_date'], '2027-01-01')

    def test_export_matches_the_canonical_model(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / 'plan.json'
            model.export_plan(p)
            self.assertEqual(json.loads(p.read_text()), model.roadmap())
        source = Path(__file__).resolve().parents[1] / 'crm_static' / 'roadmap-plan.json'
        self.assertEqual(json.loads(source.read_text()), model.roadmap())


if __name__ == '__main__':
    unittest.main()
