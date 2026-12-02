import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import crm_calling as calling
import crm_priorities as priorities
import crm_stats as stats
import crm_store as store


NOW = datetime(2026, 12, 2, 16, tzinfo=timezone.utc)


class PriorityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'BMT_DATA_DIR': self.temp.name})
        self.env.start()
        self.sequence = 0

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def lead(self, company=None, status='New', paid=None, booked=None, start=None, test=False, phone=None):
        self.sequence += 1
        lid = store.add_lead(company or 'Contractor '+str(self.sequence),
                             phone=phone or str(2025551000+self.sequence), is_test=test)
        with store.connect() as con:
            con.execute('UPDATE crm_leads SET status=?,booked_at=?,call_start_utc=? WHERE id=?', (status,booked,start,lid))
            if paid:
                con.execute('CREATE TABLE IF NOT EXISTS crm_customer_profiles (lead_id INTEGER PRIMARY KEY,data TEXT NOT NULL,revision INTEGER NOT NULL,updated_at TEXT NOT NULL)')
                con.execute('INSERT INTO crm_customer_profiles VALUES(?,?,1,?)',
                            (lid,json.dumps({'paid_at':paid,'payment_plan':'Full upfront'}),store.now()))
        return lid

    def call(self, lid, stamp, key):
        with store.connect() as con:
            calling.schema(con)
            calling.record_event(con,key,lid,'No answer',stamp)

    def manual(self, **settings):
        current = priorities.config(NOW)
        return priorities.save({'revision':current['revision'],'settings':settings})

    def test_default_contract_and_january_goal_not_twenty_five_in_december(self):
        with patch.object(priorities,'_activity',side_effect=AssertionError('config must not read activity')):
            config = priorities.config(NOW)
        self.assertTrue(config['settings']['enabled'])
        self.assertTrue(config['settings']['follow_vision'])
        self.assertEqual(config['settings']['push_time'],'04:45')
        result = priorities.read(NOW)
        self.assertEqual(result['effective_goal']['target_clients'],25)
        self.assertEqual(result['effective_goal']['target_date'],'2027-01-31')
        self.assertEqual(result['metrics']['remaining_clients'],25)
        self.assertLess(result['periods']['month']['target_clients'],25)
        self.assertEqual(result['periods']['week']['period'],'2026-11-30')
        self.assertEqual(result['periods']['month']['period'],'2026-12-01')
        plan = priorities.plan(NOW)
        self.assertEqual(set(plan),{'plan_date','periods'})
        self.assertEqual(plan['plan_date'],'2026-12-02')
        for period in plan['periods'].values():
            self.assertEqual(set(period),{'period','tasks'})
            self.assertEqual([t['key'] for t in period['tasks']],['main','support'])
            self.assertTrue(all(t['text'].startswith('BMT: ') for t in period['tasks']))

    def test_saved_settings_revision_validation_and_manual_override(self):
        priorities.config(NOW)
        saved = self.manual(target_clients=30,daily_focus='Review <the offer>',push_time='05:15')
        self.assertFalse(saved['settings']['follow_vision'])
        self.assertEqual(saved['effective_goal']['target_clients'],30)
        self.assertEqual(priorities.config()['settings']['daily_focus'],'Review <the offer>')
        with self.assertRaises(store.Conflict):
            priorities.save({'revision':0,'settings':{'target_clients':40}})
        revision = saved['revision']
        invalid = [{'extra':1},{'enabled':1},{'follow_vision':'yes'},{'target_clients':True},
                   {'target_clients':0},{'target_clients':100001},{'target_date':'2025-12-31'},
                   {'target_date':'2036-01-01'},{'target_date':'2027-02-30'},
                   {'push_time':'4:45'},{'push_time':'24:00'},{'daily_focus':'x'*161},
                   {'weekly_focus':'First\nSecond'},{'monthly_focus':'Bad\x00text'}]
        for settings in invalid:
            with self.subTest(settings=settings),self.assertRaises(ValueError):
                priorities.save({'revision':revision,'settings':settings})
        self.assertEqual(priorities.config()['revision'],revision)

    def test_vision_advances_without_rewriting_manual_goal_and_stops_at_2027(self):
        first = priorities.read(datetime(2027,1,31,16,tzinfo=timezone.utc))
        self.assertEqual(first['effective_goal']['target_clients'],25)
        feb = priorities.read(datetime(2027,2,1,16,tzinfo=timezone.utc))
        self.assertEqual(feb['effective_goal']['target_clients'],35)
        self.assertEqual(feb['effective_goal']['target_date'],'2027-02-28')
        self.assertEqual(feb['settings']['target_clients'],25)
        self.assertEqual(feb['settings']['target_date'],'2027-01-31')
        after = priorities.read(datetime(2028,1,2,16,tzinfo=timezone.utc))
        self.assertEqual(after['effective_goal']['target_clients'],1081)
        self.assertEqual(after['effective_goal']['target_date'],'2027-12-31')
        self.assertTrue(after['metrics']['overdue'])
        self.assertEqual(len(after['vision_milestones']),12)
        manual = self.manual(target_clients=44,target_date='2027-06-15')
        self.assertFalse(manual['settings']['follow_vision'])
        self.assertEqual(priorities.read(datetime(2027,2,1,16,tzinfo=timezone.utc))['effective_goal']['target_clients'],44)

    def test_only_unique_non_test_confirmed_won_customers_count_as_paying(self):
        self.lead('Paid company','Won',paid='2026-12-01',phone='2025550100')
        self.lead('Paid duplicate','Won',paid='2026-12-02',phone='+1 (202) 555-0100')
        self.lead('Unverified win','Won')
        self.lead('Test win','Won',paid='2026-12-01',test=True)
        self.lead('Not a customer','Contacted',paid='2026-12-01')
        lid = self.lead('Confirmed close','Won')
        with store.connect() as con:
            con.execute('CREATE TABLE crm_sales_close (lead_id INTEGER PRIMARY KEY,data TEXT NOT NULL)')
            con.execute('INSERT INTO crm_sales_close VALUES(?,?)',(lid,json.dumps({'payment_confirmed':'2026-12-02T08:00:00Z','payment_reference':'verified-reference'})))
            stats.schema(con)
            for i in range(2):
                con.execute('INSERT INTO crm_stats_discovery VALUES(?,?,?,?,?,?,?,?,?,?)',
                            (str(i),'2026-12-02','Manual Closed only',20,'Closed',None,1,0,'',0))
        result = priorities.read(NOW)
        self.assertEqual(result['metrics']['paying_clients'],2)
        self.assertEqual(result['metrics']['unverified_won'],1)
        self.assertEqual(result['metrics']['remaining_clients'],23)
        self.assertEqual(result['periods']['today']['actual_clients'],1)
        self.assertEqual(result['periods']['today']['actual_held'],2)

    def test_real_activity_ignores_header_reset_and_duplicate_booking_rows(self):
        lid = self.lead('Booked real','Call booked',booked='2026-12-02T08:00:00Z',start='2026-12-03T18:00:00Z')
        test = self.lead('Booked test','Call booked',booked='2026-12-02T08:00:00Z',start='2026-12-03T18:00:00Z',test=True)
        self.call(lid,'2026-12-02T07:01:00Z','one')
        self.call(lid,'2026-12-02T09:00:00Z','two')
        self.call(lid,'2026-12-02T06:59:00Z','prior-day')
        self.call(lid,'2026-12-03T08:00:00Z','future')
        self.call(test,'2026-12-02T09:00:00Z','test')
        with store.connect() as con:
            stats.schema(con)
            stats.record_booking(con,lid,'2026-12-02T08:00:00Z')
            con.execute("INSERT INTO crm_call_day_reset VALUES('2026-12-02',999,'2026-12-02T10:00:00Z')")
        result = priorities.read(NOW)
        self.assertEqual(result['periods']['today']['actual_calls'],2)
        self.assertEqual(result['periods']['today']['actual_bookings'],1)
        self.assertEqual(result['metrics']['upcoming_booked_calls'],1)
        self.assertEqual(result['periods']['tomorrow']['actual_calls'],0)

    def test_existing_upcoming_bookings_reduce_required_new_outreach(self):
        self.manual(target_clients=1)
        for i in range(5):
            self.lead('Upcoming '+str(i),'Call booked',start='2026-12-03T18:00:00Z')
        result = priorities.read(NOW)
        self.assertEqual(result['metrics']['paying_clients'],0)
        self.assertEqual(result['metrics']['remaining_booking_gap'],0)
        self.assertIn('Convert the booked sales pipeline',result['periods']['today']['tasks'][0]['text'])

    def test_period_quota_includes_prior_activity_and_then_stays_fixed(self):
        lid = self.lead('Earlier calls')
        for i in range(10):
            self.call(lid,'2026-12-01T16:00:00Z','early-'+str(i))
            self.lead('Earlier booking '+str(i),'Call booked',booked='2026-12-01T16:00:00Z',start='2027-01-05T18:00:00Z')
        first = priorities.read(NOW)
        week = first['periods']['week']
        self.assertEqual(week['actual_bookings'],10)
        self.assertGreater(week['target_bookings'],10)
        self.assertGreater(week['target_calls'],10)
        for i in range(week['gap_bookings']):
            self.lead('New booking '+str(i),'Call booked',booked='2026-12-02T12:00:00Z',start='2027-01-06T18:00:00Z')
        self.call(lid,'2026-12-02T12:00:00Z','new-call')
        second = priorities.read(NOW)
        self.assertEqual(second['periods']['week']['target_bookings'],week['target_bookings'])
        self.assertEqual(second['periods']['week']['target_calls'],week['target_calls'])
        self.assertEqual(second['periods']['week']['gap_bookings'],0)
        self.assertIn('Convert the booked sales pipeline',second['periods']['week']['tasks'][0]['text'])
        self.manual(weekly_focus='Review delivery costs')
        self.assertEqual(priorities.read(NOW)['periods']['week']['target_bookings'],week['target_bookings'])
        changed = self.manual(target_clients=30)
        self.assertGreater(changed['periods']['week']['target_bookings'],week['target_bookings'])

    def test_tomorrow_is_preview_until_started_then_quota_freezes(self):
        first = priorities.read(NOW)
        for i in range(24):
            self.lead('Paid '+str(i),'Won',paid='2026-12-02')
        preview = priorities.read(NOW)
        self.assertLess(preview['periods']['tomorrow']['target_bookings'],first['periods']['tomorrow']['target_bookings'])
        tomorrow = datetime(2026,12,3,16,tzinfo=timezone.utc)
        frozen = priorities.read(tomorrow)['periods']['today']['target_calls']
        lid = self.lead('Tomorrow caller')
        for i in range(frozen):
            self.call(lid,'2026-12-03T12:00:00Z','tomorrow-'+str(i))
        after = priorities.read(tomorrow)['periods']['today']
        self.assertEqual(after['target_calls'],frozen);self.assertEqual(after['gap_calls'],0)
        self.assertIn('calls already logged',after['tasks'][0]['text'])

    def test_due_actions_or_practice_and_explicit_support_focus(self):
        initial = priorities.read(NOW)
        self.assertIn('20 minutes',initial['periods']['today']['tasks'][1]['text'])
        self.assertEqual(initial['periods']['week']['tasks'][1]['text'],
                         'BMT: Review this week’s calls and sales meetings. Improve the weakest step for next week.')
        self.assertEqual(initial['periods']['month']['tasks'][1]['text'],
                         'BMT: Review client results, retention and capacity. Decide what to delegate next.')
        self.assertTrue(all(';' not in task['text'] for p in initial['periods'].values() for task in p['tasks']))
        callback = self.lead('Callback','Follow-up')
        self.lead('Sales call','Call booked',start='2026-12-02T18:00:00Z')
        with store.connect() as con:
            con.execute("UPDATE crm_leads SET follow_up='2026-12-02' WHERE id=?",(callback,))
        before = store.list_leads()
        result = priorities.read(NOW)
        self.assertEqual(result['periods']['today']['due_followups'],1)
        self.assertEqual(result['periods']['today']['upcoming_sales_calls'],1)
        self.assertIn('1 booked sales call',result['periods']['today']['tasks'][1]['text'])
        self.manual(daily_focus='BMT: Practise the pricing discussion')
        updated = priorities.read(NOW)
        self.assertEqual(updated['periods']['today']['tasks'][1]['text'],'BMT: Practise the pricing discussion')
        self.assertEqual(store.list_leads(),before)

    def test_reporting_day_uses_existing_fixed_utc_minus_seven_boundary(self):
        before = priorities.plan(datetime(2026,12,2,6,59,tzinfo=timezone.utc))
        after = priorities.plan(datetime(2026,12,2,7,0,tzinfo=timezone.utc))
        self.assertEqual(before['plan_date'],'2026-12-01')
        self.assertEqual(after['plan_date'],'2026-12-02')
        self.assertEqual(after['periods']['tomorrow']['period'],'2026-12-03')

    def test_final_weekend_reviews_deadline_instead_of_impossible_weekday_plan(self):
        for day in (30,31):
            result = priorities.read(datetime(2027,1,day,16,tzinfo=timezone.utc))
            self.assertEqual(result['effective_goal']['target_date'],'2027-01-31')
            self.assertEqual(result['metrics']['remaining_weekdays'],0)
            self.assertEqual(result['periods']['today']['target_calls'],0)
            main = result['periods']['today']['tasks'][0]['text']
            self.assertIn('review the 2027-01-31 deadline',main)
            self.assertNotIn('next weekday',main)


if __name__ == '__main__':
    unittest.main()
