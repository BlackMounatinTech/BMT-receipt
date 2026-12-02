import json
import os
import tempfile
from pathlib import Path
import unittest
from datetime import date, datetime, timezone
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
                   {'weekly_focus':'First\nSecond'},{'monthly_focus':'Bad\x00text'},{'day_hours':True},{'day_hours':5},
                   {'availability_hours':17},{'availability_hours':float('nan')},
                   {'availability_date':'2027-02-30'}]
        for settings in invalid:
            with self.subTest(settings=settings),self.assertRaises(ValueError):
                priorities.save({'revision':revision,'settings':settings})
        self.assertEqual(priorities.config()['revision'],revision)

    def test_vision_advances_without_rewriting_manual_goal_and_stops_at_2027(self):
        first = priorities.read(datetime(2027,1,31,16,tzinfo=timezone.utc))
        self.assertEqual(first['effective_goal']['target_clients'],25)
        feb = priorities.read(datetime(2027,2,1,16,tzinfo=timezone.utc))
        self.assertEqual(feb['effective_goal']['target_clients'],75)
        self.assertEqual(feb['effective_goal']['target_date'],'2027-02-28')
        self.assertEqual(feb['settings']['target_clients'],25)
        self.assertEqual(feb['settings']['target_date'],'2027-01-31')
        after = priorities.read(datetime(2028,1,2,16,tzinfo=timezone.utc))
        self.assertEqual(after['effective_goal']['target_clients'],1000)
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
        self.call(lid,'2026-12-02T08:01:00Z','one')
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
        for i in range(6):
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
        self.assertIn('more dials',second['periods']['week']['tasks'][0]['text'])
        self.manual(weekly_focus='Review delivery costs')
        self.assertEqual(priorities.read(NOW)['periods']['week']['target_bookings'],week['target_bookings'])
        changed = self.manual(target_clients=30)
        self.assertEqual(changed['effective_goal']['target_clients'],30)
        self.assertEqual(changed['effective_goal']['source'],'manual')

    def test_tomorrow_is_preview_until_started_then_quota_freezes(self):
        first = priorities.read(NOW)
        for i in range(112):
            self.lead('Booked '+str(i),'Call booked',start='2027-01-05T18:00:00Z')
        preview = priorities.read(NOW)
        self.assertEqual(preview['periods']['tomorrow']['target_calls'],first['periods']['tomorrow']['target_calls'])
        self.assertTrue(preview['periods']['tomorrow']['pipeline_covers_current_milestone'])
        self.assertIn('next cohort',preview['periods']['tomorrow']['tasks'][0]['text'])
        with store.connect() as con:
            con.execute("UPDATE crm_leads SET status='Lost' WHERE status='Call booked'")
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
        self.assertIn('10h budget',initial['periods']['today']['tasks'][1]['text'])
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

    def test_reporting_day_uses_vancouver_winter_boundary(self):
        midnight=datetime(2026,12,2,tzinfo=priorities.LOCAL).astimezone(timezone.utc)
        before = priorities.plan(midnight.replace(minute=59,hour=midnight.hour-1))
        after = priorities.plan(midnight)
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


    def test_tomorrow_has_a_real_fourteen_hour_plan_and_separate_funnel(self):
        result = priorities.read(NOW)
        tomorrow = result['periods']['tomorrow']
        self.assertEqual(tomorrow['target_calls'],250)
        self.assertEqual(tomorrow['expected_bookings'],12.5)
        self.assertEqual(tomorrow['additional_expected_bookings'],12.5)
        self.assertEqual(tomorrow['expected_held'],9.375)
        self.assertEqual(tomorrow['expected_wins'],2.812)
        self.assertEqual(tomorrow['upcoming_sales_calls'],0)
        self.assertEqual(tomorrow['actual_clients'],0)
        self.assertIn('eventual',tomorrow['forecast_basis'])
        self.assertIn('12.5 additional bookings',tomorrow['tasks'][0]['text'])
        budget=tomorrow['workload']
        self.assertEqual(budget['available_hours'],14)
        self.assertEqual(budget['calling_hours'],8)
        self.assertEqual(sum(budget[key] for key in ('calling_hours','meetings_hours','follow_up_hours',
            'onboarding_hours','prep_hours','review_hours','break_hours')),14)
        self.assertEqual(result['periods']['today']['target_calls'],125)
        self.assertEqual(result['effective_goal']['target_clients'],25)
        self.assertEqual(len(result['roadmap']),14)

    def test_eight_booking_shortfall_needs_one_hundred_sixty_dials(self):
        self.manual(target_clients=2)
        for i in range(2):
            self.lead('Already scheduled '+str(i),'Call booked',start='2026-12-04T18:00:00Z')
        result=priorities.read(NOW)
        self.assertEqual(result['metrics']['remaining_booking_gap'],8)
        self.assertEqual(result['metrics']['minimum_calls_for_booking_gap'],160)
        self.assertEqual(priorities.calls_for_bookings(8),160)
        self.assertEqual(result['periods']['today']['target_calls'],125)
        self.assertEqual(result['periods']['today']['additional_expected_bookings'],6.25)

    def test_logged_dials_do_not_imply_unchanged_booking_shortfall_is_forecast(self):
        first=priorities.read(NOW)['periods']['today']
        lid=self.lead('No bookings yet')
        for i in range(65):
            self.call(lid,'2026-12-02T12:00:00Z','in-progress-'+str(i))
        current=priorities.read(NOW)['periods']['today']
        self.assertEqual(current['target_calls'],first['target_calls'])
        self.assertEqual(current['gap_calls'],60)
        self.assertEqual(current['additional_expected_bookings'],3)
        self.assertEqual(current['gap_bookings'],first['target_bookings'])
        self.assertIn('about 3 additional bookings',current['tasks'][0]['text'])
        self.assertNotIn('60 more calls and',current['tasks'][0]['text'])

    def test_old_quotas_are_invalidated_by_algorithm_version(self):
        first=priorities.read(NOW)
        old_goal=json.dumps({key:first['effective_goal'][key] for key in ('target_clients','target_date','source')},sort_keys=True)
        with store.connect() as con:
            con.execute('DELETE FROM crm_priority_quotas')
            con.execute('INSERT INTO crm_priority_quotas VALUES(?,?,?,?,?)',('today','2026-12-02',old_goal,
                json.dumps({'target_calls':60,'target_bookings':8,'target_clients':1}),store.now()))
        self.assertEqual(priorities.read(NOW)['periods']['today']['target_calls'],125)
        with store.connect() as con:
            count=con.execute('SELECT COUNT(*) FROM crm_priority_quotas').fetchone()[0]
        self.assertGreater(count,1)
        with patch.object(priorities,'PLAN_VERSION','next-algorithm'),patch.object(priorities,'DIALS_PER_HOUR',40):
            self.assertEqual(priorities.read(NOW)['periods']['today']['target_calls'],160)

    def test_old_settings_partial_save_retains_availability_defaults(self):
        priorities.config(NOW)
        old={key:value for key,value in priorities.DEFAULTS.items() if key not in ('day_hours','availability_date','availability_hours')}
        with store.connect() as con:
            con.execute('UPDATE crm_priority_settings SET data=? WHERE id=1',(json.dumps(old),))
        self.assertEqual(priorities.config(NOW)['settings']['availability_hours'],14)
        saved=self.manual(daily_focus='Keep this priority')
        self.assertEqual(saved['settings']['day_hours'],10)
        self.assertEqual(saved['settings']['availability_date'],'2026-12-03')
        self.assertEqual(saved['settings']['availability_hours'],14)
        changed=self.manual(availability_hours=12)
        self.assertEqual(priorities.read(NOW)['periods']['tomorrow']['target_calls'],187)
        self.assertEqual(changed['settings']['availability_hours'],12)

    def test_monthly_and_weekly_requirements_use_whole_year_not_january_quota(self):
        result=priorities.read(datetime(2027,5,3,16,tzinfo=timezone.utc))
        may=next(row for row in result['roadmap'] if row['month_start']=='2027-05-01')
        month=result['periods']['month']
        self.assertEqual(month['roadmap_target_calls'],priorities._roadmap_targets(date(2027,5,1),date(2027,5,31))['calls'])
        self.assertIn('7 days earlier',month['roadmap_activity_basis'])
        self.assertGreater(month['target_calls'],month['founder_capacity_calls'])
        self.assertGreater(month['capacity_shortfall_calls'],0)
        self.assertIn('Team execution target',month['tasks'][0]['text'])
        self.assertIn('hiring plan',month['tasks'][0]['text'])
        full=priorities._roadmap_targets(date(2027,5,1),date(2027,5,31))
        pieces=[priorities._roadmap_targets(date(2027,5,start),date(2027,5,end)) for start,end in ((1,7),(8,14),(15,21),(22,28),(29,31))]
        if priorities._financial_calendar():
            # API periods each round up; reconcile the underlying weighted calendar.
            exact=sum(priorities._execution_targets(date(2027,5,start),date(2027,5,end)) for start,end in ((1,7),(8,14),(15,21),(22,28),(29,31)))
            self.assertAlmostEqual(exact,priorities._execution_targets(date(2027,5,1),date(2027,5,31)))
        else:
            self.assertEqual(sum(row['calls'] for row in pieces),full['calls'])
        early=priorities._allocated(100,[date(2027,5,i) for i in range(1,11)])
        self.assertGreater(early[date(2027,5,1)],early[date(2027,5,10)])

    def test_scheduled_meetings_reduce_dial_capacity_not_forecast_clients(self):
        for i in range(6):
            self.lead('Scheduled '+str(i),'Call booked',start='2026-12-03T18:00:00Z')
        tomorrow=priorities.read(NOW)['periods']['tomorrow']
        self.assertEqual(tomorrow['upcoming_sales_calls'],6)
        self.assertEqual(tomorrow['workload']['meeting_slot_minutes'],40)
        self.assertEqual(tomorrow['workload']['meetings_hours'],4)
        self.assertEqual(tomorrow['workload']['calling_hours'],6)
        self.assertEqual(tomorrow['target_calls'],187)
        self.assertEqual(tomorrow['actual_clients'],0)
        self.assertEqual(tomorrow['actual_held'],0)

    def test_finishing_january_early_unlocks_february_not_zero_outreach(self):
        for i in range(25):
            self.lead('Paid '+str(i),'Won',paid='2026-12-02')
        result=priorities.read(NOW)
        self.assertEqual(result['effective_goal']['target_clients'],75)
        self.assertEqual(result['effective_goal']['target_date'],'2027-02-28')
        self.assertEqual(result['periods']['tomorrow']['target_calls'],250)

    def test_new_meetings_after_freeze_cannot_exceed_daily_capacity(self):
        tomorrow=datetime(2026,12,3,16,tzinfo=timezone.utc)
        initial=priorities.read(tomorrow)['periods']['today']
        self.assertEqual(initial['target_calls'],250)
        for i in range(6):
            self.lead('Added appointment '+str(i),'Call booked',start='2026-12-03T18:00:00Z')
        revised=priorities.read(tomorrow)['periods']['today']
        self.assertEqual(revised['planned_target_calls'],250)
        self.assertEqual(revised['target_calls'],187)
        self.assertEqual(revised['capacity_shortfall_calls'],63)
        self.assertEqual(revised['additional_expected_bookings'],9.35)

    def test_three_forty_minute_slots_fit_the_fourteen_hour_day(self):
        budget=priorities._workload(date(2026,12,3),priorities.DEFAULTS,3)
        self.assertEqual(budget['meetings_hours'],2)
        self.assertEqual(budget['calling_hours'],8)
        self.assertEqual(budget['capacity_calls'],250)

    def test_vancouver_timezone_follows_rules_not_a_fixed_offset(self):
        self.assertEqual(datetime(2025,12,2,7,59,tzinfo=timezone.utc).astimezone(priorities.LOCAL).day,1)

    def financial_calendar(self, version='fixture-v1', first_dials=500):
        path=Path(self.temp.name)/'roadmap-financials.json'
        path.write_text(json.dumps({'plan_version':version,'months':[], 'metadata':{},'weeks':[
            {'start':'2026-11-30','end':'2026-12-06','workdays':3,'execution_dials':first_dials,
             'bookings':6,'held':4,'new_clients':1},
            {'start':'2026-12-07','end':'2026-12-13','workdays':5,'execution_dials':625,
             'bookings':6,'held':4,'new_clients':1}]}))
        return path

    def test_workbook_execution_calendar_reconciles_weekly_and_monthly_dials(self):
        path=self.financial_calendar()
        with patch.object(priorities,'FINANCIAL_CALENDAR_PATH',path):
            first=priorities._roadmap_targets(date(2026,11,30),date(2026,12,6))
            second=priorities._roadmap_targets(date(2026,12,7),date(2026,12,13))
            month=priorities._roadmap_targets(date(2026,12,1),date(2026,12,31))
            self.assertEqual(first['calls'],500)
            self.assertEqual(second['calls'],625)
            self.assertEqual(month['calls'],1125)
            self.assertEqual(first['calls']+second['calls'],month['calls'])
            self.assertEqual(priorities._roadmap_targets(date(2026,12,3),date(2026,12,4))['calls'],334)
            self.assertEqual(priorities._roadmap_targets(date(2026,11,30),date(2026,12,1))['calls'],0)
            result=priorities.read(NOW)
            self.assertEqual(result['execution_calendar_version'],'fixture-v1')
            self.assertEqual(result['periods']['week']['target_calls'],500)
            self.assertEqual(result['periods']['month']['roadmap_target_calls'],1125)
            self.assertEqual(result['periods']['tomorrow']['target_calls'],250)

    def test_financial_calendar_allocates_cross_month_week_by_workdays(self):
        path=self.financial_calendar()
        payload=json.loads(path.read_text())
        payload['weeks']=[{'start':'2026-12-28','end':'2027-01-03','workdays':5,'execution_dials':1000}]
        path.write_text(json.dumps(payload))
        with patch.object(priorities,'FINANCIAL_CALENDAR_PATH',path):
            dec=priorities._execution_targets(date(2026,12,1),date(2026,12,31))
            jan=priorities._execution_targets(date(2027,1,1),date(2027,1,31))
            self.assertEqual(dec,800)
            self.assertEqual(jan,200)
            self.assertEqual(dec+jan,1000)

    def test_financial_snapshot_version_resets_vision_quota(self):
        path=self.financial_calendar()
        with patch.object(priorities,'FINANCIAL_CALENDAR_PATH',path):
            self.assertEqual(priorities.read(NOW)['periods']['week']['target_calls'],500)
            self.financial_calendar(version='fixture-v2',first_dials=1000)
            revised=priorities.read(NOW)
            self.assertEqual(revised['periods']['week']['target_calls'],1000)
            self.assertEqual(revised['periods']['week']['capacity_shortfall_calls'],500)

    def test_optional_financial_calendar_falls_back_and_does_not_override_manual_goal(self):
        path=Path(self.temp.name)/'missing.json'
        with patch.object(priorities,'FINANCIAL_CALENDAR_PATH',path):
            self.assertIsNone(priorities._execution_targets(date(2026,12,1),date(2026,12,31)))
            self.assertGreater(priorities._roadmap_targets(date(2026,12,1),date(2026,12,31))['calls'],0)
        path=self.financial_calendar(first_dials=10000)
        with patch.object(priorities,'FINANCIAL_CALENDAR_PATH',path):
            self.manual(target_clients=2)
            result=priorities.read(NOW)
            self.assertEqual(result['effective_goal']['source'],'manual')
            self.assertEqual(result['periods']['week']['target_calls'],500)
            self.assertEqual(result['periods']['tomorrow']['target_calls'],250)

    def test_notes_contract_remains_two_bounded_plain_text_actions(self):
        for now in (NOW,datetime(2027,5,3,16,tzinfo=timezone.utc)):
            plan=priorities.plan(now)
            for period in plan['periods'].values():
                self.assertEqual(len(period['tasks']),2)
                for task in period['tasks']:
                    self.assertLessEqual(len(task['text']),500)
                    self.assertNotIn('\n',task['text'])
                    self.assertTrue(task['text'].startswith('BMT: '))


if __name__ == '__main__':
    unittest.main()
