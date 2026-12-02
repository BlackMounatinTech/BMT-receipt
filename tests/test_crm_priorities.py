import json
import math
import os
import tempfile
from pathlib import Path
import unittest
from datetime import date, datetime, timedelta, timezone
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
            self.assertEqual([t['key'] for t in period['tasks']],['main','main_max','support','support_max'])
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
        self.assertGreaterEqual(result['periods']['today']['min_calls'],150)
        self.assertIn('Calling MIN',result['periods']['today']['tasks'][0]['text'])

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
        for i in range(math.ceil(week['gap_bookings'])):
            self.lead('New booking '+str(i),'Call booked',booked='2026-12-02T12:00:00Z',start='2027-01-06T18:00:00Z')
        self.call(lid,'2026-12-02T12:00:00Z','new-call')
        second = priorities.read(NOW)
        self.assertEqual(second['periods']['week']['target_bookings'],week['target_bookings'])
        self.assertEqual(second['periods']['week']['target_calls'],week['target_calls'])
        self.assertEqual(second['periods']['week']['gap_bookings'],0)
        self.assertEqual(second['periods']['week']['tasks'],week['tasks'])
        self.manual(weekly_focus='Review delivery costs')
        self.assertIn('Review delivery costs',priorities.read(NOW)['periods']['week']['tasks'][2]['text'])
        changed = self.manual(target_clients=30)
        self.assertEqual(changed['effective_goal']['target_clients'],30)
        self.assertEqual(changed['effective_goal']['source'],'manual')

    def test_tomorrow_snapshot_rolls_to_today_and_keeps_period_texts_fixed(self):
        first=priorities.read(NOW)
        for i in range(25):
            self.lead('Paid '+str(i),'Won',paid='2026-12-02')
        tomorrow=datetime(2026,12,3,16,tzinfo=timezone.utc)
        current=priorities.read(tomorrow)
        self.assertEqual(current['effective_goal']['target_clients'],75)
        self.assertEqual(current['periods']['today']['tasks'],first['periods']['tomorrow']['tasks'])
        self.assertEqual(current['periods']['today']['generated_at'],first['periods']['tomorrow']['generated_at'])
        self.assertEqual(current['periods']['today']['label'],'Today')
        for period in ('week','month'):
            self.assertEqual(current['periods'][period]['tasks'],first['periods'][period]['tasks'])
            self.assertEqual(current['periods'][period]['generated_at'],first['periods'][period]['generated_at'])
        self.assertNotEqual(current['periods']['tomorrow']['period'],first['periods']['tomorrow']['period'])

    def test_due_actions_or_practice_and_explicit_support_focus(self):
        initial=priorities.read(NOW)
        tasks={t['key']:t['text'] for t in initial['periods']['today']['tasks']}
        self.assertIn('20 minutes',tasks['support']);self.assertIn('45 minutes',tasks['support_max'])
        self.assertIn('30 minutes',initial['periods']['week']['tasks'][2]['text'])
        self.assertIn('90 minutes',initial['periods']['week']['tasks'][3]['text'])
        self.assertIn('45 minutes',initial['periods']['month']['tasks'][2]['text'])
        self.assertIn('120 minutes',initial['periods']['month']['tasks'][3]['text'])
        callback=self.lead('Callback','Follow-up')
        self.lead('Sales call','Call booked',start='2026-12-02T18:00:00Z')
        with store.connect() as con:con.execute("UPDATE crm_leads SET follow_up='2026-12-02' WHERE id=?",(callback,))
        before=store.list_leads()
        result=priorities.read(NOW)
        self.assertEqual(result['periods']['today']['tasks'],initial['periods']['today']['tasks'])
        self.assertEqual(result['periods']['today']['due_followups'],1)
        self.assertEqual(result['periods']['today']['upcoming_sales_calls'],1)
        self.manual(daily_focus='BMT: Practise the pricing discussion')
        updated=priorities.read(NOW)
        self.assertIn('Practise the pricing discussion',updated['periods']['today']['tasks'][2]['text'])
        self.assertIn('25-minute',updated['periods']['today']['tasks'][2]['text'])
        self.assertIn('60-minute',updated['periods']['today']['tasks'][3]['text'])
        self.assertEqual(updated['periods']['week']['tasks'],initial['periods']['week']['tasks'])
        self.assertEqual(updated['periods']['month']['tasks'],initial['periods']['month']['tasks'])
        self.assertEqual(store.list_leads(),before)

    def test_reporting_day_uses_vancouver_winter_boundary(self):
        midnight=datetime(2026,12,2,tzinfo=priorities.LOCAL).astimezone(timezone.utc)
        before = priorities.plan(midnight.replace(minute=59,hour=midnight.hour-1))
        after = priorities.plan(midnight)
        self.assertEqual(before['plan_date'],'2026-12-01')
        self.assertEqual(after['plan_date'],'2026-12-02')
        self.assertEqual(after['periods']['tomorrow']['period'],'2026-12-03')

    def test_weekend_keeps_calling_floor_and_exposes_required_team_pace(self):
        for day in (30,31):
            result=priorities.read(datetime(2027,1,day,16,tzinfo=timezone.utc))
            period=result['periods']['today']
            self.assertEqual(result['metrics']['remaining_weekdays'],0)
            self.assertGreaterEqual(period['min_calls'],150)
            self.assertGreaterEqual(period['max_calls'],max(500,2*period['min_calls']))
            self.assertEqual(period['operating_scope'],'team')
            self.assertNotIn('next weekday',period['tasks'][0]['text'])

    def test_tomorrow_has_a_real_fourteen_hour_plan_and_separate_funnel(self):
        result=priorities.read(NOW);tomorrow=result['periods']['tomorrow']
        self.assertGreaterEqual(tomorrow['min_calls'],150);self.assertGreaterEqual(tomorrow['max_calls'],500)
        self.assertEqual(tomorrow['target_calls'],tomorrow['min_calls'])
        self.assertEqual(tomorrow['target_bookings'],tomorrow['min_bookings'])
        self.assertEqual(tomorrow['expected_bookings'],round(tomorrow['min_calls']*.05,3))
        self.assertEqual(tomorrow['expected_held'],round(tomorrow['min_calls']*.05*.75,3))
        self.assertEqual(tomorrow['expected_wins'],round(tomorrow['min_calls']*.05*.75*.3,3))
        self.assertEqual(tomorrow['actual_clients'],0);self.assertEqual(tomorrow['upcoming_sales_calls'],0)
        self.assertIn('eventual',tomorrow['forecast_basis'])
        budget=tomorrow['workload'];self.assertEqual(budget['available_hours'],14)
        self.assertEqual(budget['calling_hours'],8);self.assertEqual(budget['capacity_calls'],250)
        self.assertEqual(sum(budget[k] for k in ('calling_hours','meetings_hours','follow_up_hours','onboarding_hours','prep_hours','review_hours','break_hours')),14)
        self.assertEqual(result['effective_goal']['target_clients'],25);self.assertEqual(len(result['roadmap']),14)

    def test_eight_booking_shortfall_needs_one_hundred_sixty_dials(self):
        self.manual(target_clients=2)
        for i in range(2):
            self.lead('Already scheduled '+str(i),'Call booked',start='2026-12-04T18:00:00Z')
        result=priorities.read(NOW)
        self.assertEqual(result['metrics']['remaining_booking_gap'],8)
        self.assertEqual(result['metrics']['minimum_calls_for_booking_gap'],160)
        self.assertEqual(priorities.calls_for_bookings(8),160)
        self.assertEqual(result['periods']['today']['target_calls'],150)
        self.assertEqual(result['periods']['today']['additional_expected_bookings'],7.5)

    def test_logged_dials_do_not_imply_unchanged_booking_shortfall_is_forecast(self):
        first=priorities.read(NOW)['periods']['today'];lid=self.lead('No bookings yet')
        for i in range(65):self.call(lid,'2026-12-02T12:00:00Z','in-progress-'+str(i))
        current=priorities.read(NOW)['periods']['today']
        self.assertEqual(current['min_calls'],first['min_calls'])
        self.assertEqual(current['gap_calls'],first['min_calls']-65)
        self.assertEqual(current['additional_expected_bookings'],round(current['gap_calls']*.05,3))
        self.assertEqual(current['gap_bookings'],first['target_bookings'])
        self.assertEqual(current['tasks'],first['tasks'])

    def test_old_quotas_are_invalidated_by_algorithm_version(self):
        first=priorities.read(NOW)
        old_goal=json.dumps({k:first['effective_goal'][k] for k in ('target_clients','target_date','source')},sort_keys=True)
        with store.connect() as con:
            con.execute('INSERT INTO crm_priority_quotas VALUES(?,?,?,?,?)',('today','2026-12-02',old_goal,json.dumps({'target_calls':60,'target_bookings':8,'target_clients':1}),store.now()))
        self.assertEqual(priorities.read(NOW)['periods']['today']['min_calls'],first['periods']['today']['min_calls'])
        with store.connect() as con:self.assertEqual(con.execute('SELECT COUNT(*) FROM crm_priority_plans').fetchone()[0],4)
        with patch.object(priorities,'PLAN_VERSION','next-algorithm'),patch.object(priorities,'DIALS_PER_HOUR',40):
            changed=priorities.read(NOW)['periods']['today']
            self.assertEqual(changed['workload']['capacity_calls'],160)
            self.assertEqual(changed['expected_bookings'],round(changed['min_calls']*.05,3))
        with store.connect() as con:self.assertEqual(con.execute('SELECT COUNT(*) FROM crm_priority_plans').fetchone()[0],8)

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
        self.assertEqual(priorities.read(NOW)['periods']['tomorrow']['workload']['capacity_calls'],187)
        self.assertEqual(changed['settings']['availability_hours'],12)

    def test_monthly_and_weekly_requirements_use_whole_year_not_january_quota(self):
        result=priorities.read(datetime(2027,5,3,16,tzinfo=timezone.utc))
        may=next(row for row in result['roadmap'] if row['month_start']=='2027-05-01')
        month=result['periods']['month']
        self.assertEqual(month['roadmap_target_calls'],priorities._roadmap_targets(date(2027,5,1),date(2027,5,31))['calls'])
        self.assertIn('7 days earlier',month['roadmap_activity_basis'])
        self.assertGreater(month['target_calls'],month['founder_capacity_calls'])
        self.assertGreater(month['capacity_shortfall_calls'],0)
        self.assertEqual(month['operating_scope'],'team')
        self.assertIn('team total',month['tasks'][0]['text'])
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
        self.assertGreaterEqual(tomorrow['min_calls'],150)
        self.assertEqual(tomorrow['founder_capacity_calls'],187)
        self.assertEqual(tomorrow['actual_clients'],0)
        self.assertEqual(tomorrow['actual_held'],0)

    def test_finishing_january_early_unlocks_february_not_zero_outreach(self):
        for i in range(25):
            self.lead('Paid '+str(i),'Won',paid='2026-12-02')
        result=priorities.read(NOW)
        self.assertEqual(result['effective_goal']['target_clients'],75)
        self.assertEqual(result['effective_goal']['target_date'],'2027-02-28')
        self.assertGreaterEqual(result['periods']['tomorrow']['min_calls'],150)

    def test_new_meetings_update_capacity_without_capping_frozen_goals(self):
        self.manual(target_clients=2,daily_min_calls=300)
        tomorrow=datetime(2026,12,3,16,tzinfo=timezone.utc)
        initial=priorities.read(tomorrow)['periods']['today'];self.assertEqual(initial['min_calls'],300)
        for i in range(6):self.lead('Added appointment '+str(i),'Call booked',start='2026-12-03T18:00:00Z')
        revised=priorities.read(tomorrow)['periods']['today']
        self.assertEqual(revised['planned_target_calls'],300);self.assertEqual(revised['min_calls'],300)
        self.assertEqual(revised['founder_capacity_calls'],187);self.assertEqual(revised['capacity_shortfall_calls'],113)
        self.assertEqual(revised['additional_expected_bookings'],15)
        self.assertEqual(revised['tasks'],initial['tasks'])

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
            self.assertGreaterEqual(result['periods']['week']['min_calls'],750)
            self.assertEqual(result['periods']['month']['roadmap_target_calls'],1125)
            self.assertGreaterEqual(result['periods']['tomorrow']['min_calls'],150)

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
            self.assertEqual(priorities.read(NOW)['periods']['week']['min_calls'],750)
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
            self.assertGreaterEqual(result['periods']['week']['min_calls'],750)
            self.assertGreaterEqual(result['periods']['tomorrow']['min_calls'],150)

    def test_notes_contract_has_four_bounded_plain_text_alternatives(self):
        for now in (NOW,datetime(2027,5,3,16,tzinfo=timezone.utc)):
            plan=priorities.plan(now)
            for period in plan['periods'].values():
                self.assertEqual(len(period['tasks']),4)
                for task in period['tasks']:
                    self.assertLessEqual(len(task['text']),500)
                    self.assertNotIn('\n',task['text'])
                    self.assertTrue(task['text'].startswith('BMT: '))

    def test_configurable_call_floors_cover_seven_days_and_are_alternatives(self):
        with patch.object(priorities,'_now',return_value=NOW):
            result=self.manual(target_clients=1,target_date='2035-12-31',daily_min_calls=200,daily_max_calls=700)
        for key,days in (('today',1),('tomorrow',1),('week',5),('month',30)):
            period=result['periods'][key]
            self.assertEqual(period['min_calls'],200*days)
            self.assertEqual(period['max_calls'],700*days)
            self.assertEqual(period['target_calls'],period['min_calls'])
            self.assertEqual(period['min_bookings'],round(period['min_calls']*.05,3))
            self.assertEqual(period['max_bookings'],round(period['max_calls']*.05,3))
            self.assertEqual(period['operating_scope'],'personal')
            self.assertNotIn('shared team',period['tasks'][1]['text'])
            self.assertIn('instead of the minimum',period['tasks'][1]['text'])
        saturday=priorities.read(datetime(2026,12,5,16,tzinfo=timezone.utc))['periods']['today']
        self.assertEqual(saturday['min_calls'],200)
        self.assertEqual(saturday['max_calls'],700)
        self.assertEqual(saturday['workload']['capacity_calls'],0)
        self.assertEqual(saturday['capacity_shortfall_calls'],200)
        with patch.object(priorities,'_now',return_value=NOW):
            higher=self.manual(daily_min_calls=400,daily_max_calls=500)['periods']['today']
        self.assertEqual(higher['min_calls'],400);self.assertEqual(higher['max_calls'],800)
        self.assertEqual(higher['operating_scope'],'team')

    def test_daily_call_floor_validation_rejects_bad_types_bounds_and_order(self):
        current=priorities.config(NOW)
        for settings in ({'daily_min_calls':True},{'daily_min_calls':0},{'daily_min_calls':1.5},
                         {'daily_max_calls':'500'},{'daily_max_calls':100001},
                         {'daily_min_calls':600,'daily_max_calls':500}):
            with self.subTest(settings=settings),self.assertRaises(ValueError):
                priorities.save({'revision':current['revision'],'settings':settings})
        self.assertEqual(priorities.config(NOW),current)

    def test_noop_clock_enabled_and_other_period_focus_do_not_replan(self):
        first=priorities.read(NOW)
        with patch.object(priorities,'_now',return_value=NOW+timedelta(minutes=1)):
            unchanged=priorities.save({'revision':first['revision'],'settings':first['settings']})
        self.assertEqual(unchanged['revision'],first['revision'])
        with patch.object(priorities,'_now',return_value=NOW+timedelta(minutes=2)):
            clock=self.manual(enabled=False,push_time='05:15')
        for key in first['periods']:
            self.assertEqual(clock['periods'][key]['tasks'],first['periods'][key]['tasks'])
            self.assertEqual(clock['periods'][key]['generated_at'],first['periods'][key]['generated_at'])
            self.assertNotEqual(clock['periods'][key]['next_refresh_at'],first['periods'][key]['next_refresh_at'])
        with patch.object(priorities,'_now',return_value=NOW+timedelta(minutes=3)):
            daily=self.manual(daily_focus='Practise the same pricing concern')
        for key in ('today','tomorrow'):
            self.assertNotEqual(daily['periods'][key]['generated_at'],first['periods'][key]['generated_at'])
            self.assertIn('Practise the same pricing concern',daily['periods'][key]['tasks'][2]['text'])
        for key in ('week','month'):
            self.assertEqual(daily['periods'][key]['tasks'],first['periods'][key]['tasks'])
            self.assertEqual(daily['periods'][key]['generated_at'],first['periods'][key]['generated_at'])
        with patch.object(priorities,'_now',return_value=NOW+timedelta(minutes=4)):
            weekly=self.manual(weekly_focus='Review quote follow-through')
        self.assertIn('Review quote follow-through',weekly['periods']['week']['tasks'][2]['text'])
        self.assertEqual(weekly['periods']['month']['generated_at'],first['periods']['month']['generated_at'])

    def test_daily_followup_pair_is_same_focus_and_does_not_replace_period_reviews(self):
        for i in range(12):
            lid=self.lead('Follow-up '+str(i),'Follow-up')
            with store.connect() as con:con.execute("UPDATE crm_leads SET follow_up='2026-12-02' WHERE id=?",(lid,))
        result=priorities.read(NOW)
        day={t['key']:t['text'] for t in result['periods']['today']['tasks']}
        self.assertIn('5 due follow-ups',day['support'])
        self.assertIn('all 12 due follow-ups',day['support_max'])
        self.assertIn('Record each next step',day['support_max'])
        self.assertIn('30 minutes',result['periods']['week']['tasks'][2]['text'])
        self.assertIn('90 minutes',result['periods']['week']['tasks'][3]['text'])
        self.assertIn('45 minutes',result['periods']['month']['tasks'][2]['text'])
        self.assertIn('120 minutes',result['periods']['month']['tasks'][3]['text'])
        self.assertNotIn('due follow-up',result['periods']['week']['tasks'][2]['text'])

    def test_booked_call_pair_preserves_focus_and_adds_recorded_review_for_max(self):
        self.lead('Booked call','Call booked',start='2026-12-02T18:00:00Z')
        result=priorities.read(NOW)['periods']['today']
        tasks={t['key']:t['text'] for t in result['tasks']}
        self.assertIn('Prepare for and attend 1 booked sales call',tasks['support'])
        self.assertIn('Prepare for and attend 1 booked sales call',tasks['support_max'])
        self.assertIn('Record the outcomes and review',tasks['support_max'])
        for key in ('generated_at','next_refresh_at'):
            self.assertIsNotNone(datetime.fromisoformat(result[key]).tzinfo)


if __name__ == '__main__':
    unittest.main()
