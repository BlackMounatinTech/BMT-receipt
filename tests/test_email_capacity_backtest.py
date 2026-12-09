"""Replay a synthetic contractor pipeline through the real CRM accounting functions."""
import json
import os
import tempfile
import unittest
from collections import Counter, deque
from datetime import datetime, timedelta
from unittest.mock import patch

import crm_email_dispatch as dispatch
import crm_email_outreach as outreach
import crm_store as store


def simulate(days, total_cap, monthly_limit, contact_limit, supplied=250, external_daily=0):
    first_day = datetime(2026, 12, 9, 5, tzinfo=outreach.LOCAL)
    waits = (3, 4, 5)
    next_due, step_index = {}, {}
    rolling = deque()
    daily, workspace_daily, sent_steps = [], [], Counter()
    first_count = 0
    inventory = dict(status=1, daily_limit=total_cap, stop_on_reply=True, stop_on_auto_reply=True,
                     complete=True, mailboxes=[dict(status=1, daily_limit=total_cap//25) for _ in range(25)])
    with tempfile.TemporaryDirectory() as path, patch.dict(os.environ, BMT_DATA_DIR=path,
            INSTANTLY_CAMPAIGN_ID='backtest', INSTANTLY_API_KEY='synthetic', INSTANTLY_AUTO_ENROLL='',
            INSTANTLY_PAID_VERIFICATION=''):
        outreach.set_plan(dict(daily_limit=total_cap, followup_count=3))
        with store.connect() as con:
            outreach.schema(con)
            dispatch.schema(con)
        for day_index in range(days):
            moment = first_day + timedelta(days=day_index)
            date = moment.date()
            with store.connect() as con:
                con.execute('INSERT OR REPLACE INTO crm_email_sync VALUES(?,?,NULL,NULL,?)',
                            ('backtest', outreach.iso(moment), json.dumps(inventory)))
            snap = outreach.snapshot(now=moment)
            due = sorted((scheduled, contact) for contact, scheduled in next_due.items() if scheduled <= date)
            assert len(due) == snap['followups_due'], (day_index, len(due), snap['followups_due'])
            assert snap['available_new'] == max(0, total_cap-len(due))
            assert snap['reserved_followups'] == sum(3-step_index[n] for n in next_due)
            if len(rolling) == 31:
                rolling.popleft()
            allowable = monthly_limit - sum(rolling)
            other_sent = min(external_daily, allowable)
            remaining = allowable - other_sent
            budget = dict(contact_slots=contact_limit-first_count,remaining_sends=max(0, remaining))
            with store.connect() as con:
                new = dispatch._capacity(con, 'backtest', snap, budget)
            new = min(new, supplied*(day_index+1)-first_count)
            selected = [(contact, step_index[contact]+1) for _,contact in due[:max(0,min(total_cap,remaining))]]
            selected += [(n,0) for n in range(first_count, first_count+new)]
            if day_index in (10, 11):
                # Delivery paused for a weekend, so the next run must drain overdue steps.
                selected, new = [], 0
            first_count += new
            events = []
            for contact, step in selected:
                key = f'{contact}-{step}'
                event = dict(id=key, campaign_id='backtest',email=f'office{contact}@example.test',
                             occurred_at=outreach.iso(moment),step=step,kind='initial' if step==0 else 'followup')
                events.append(event)
                sent_steps[step]+=1
                next_due.pop(contact,None)
                step_index[contact]=step
                response=None
                if step==0:
                    if contact%13==0:
                        response=('reply','Yes, call me.')
                    elif contact%37==0:
                        response=('bounce','')
                    elif contact%59==0:
                        response=('auto_reply','Away from the office.')
                elif step==1 and contact%17==0:
                    response=('reply','Hi Michael,\nPlease unsubscribe.')
                if response:
                    kind,body=response
                    events.append(dict(event,id='r-'+key,kind=kind,step=None,body=body))
                elif step<3:
                    next_due[contact]=date+timedelta(days=waits[step])
            with store.connect() as con:
                outreach.ingest(con,'backtest',events)
                outreach.ingest(con,'backtest',events[:3])  # provider overlap
            daily.append(len(selected))
            workspace_daily.append(len(selected)+other_sent)
            rolling.append(workspace_daily[-1])
            assert daily[-1]<=total_cap and first_count<=contact_limit and sum(rolling)<=monthly_limit
        with store.connect() as con:
            counts=dict(con.execute('SELECT kind,count(*) FROM crm_email_events GROUP BY kind'))
            assert counts['initial']==first_count
            assert counts['followup']==sum(sent_steps[n] for n in (1,2,3))
            assert not con.execute("""SELECT 1 FROM crm_email_events WHERE kind='initial'
                                GROUP BY email HAVING count(*)>1 LIMIT 1""").fetchone()
            assert not con.execute("""SELECT 1 FROM crm_email_events c JOIN crm_email_events stop ON c.email=stop.email
                WHERE c.kind IN ('initial','followup') AND stop.kind IN ('reply','bounce','auto_reply','unsubscribe')
                AND c.occurred_at>stop.occurred_at LIMIT 1""").fetchone()
    return dict(days=days, first_date=first_day.date().isoformat(), last_date=date.isoformat(),
                synthetic_leads_supplied=days*supplied, daily_cap=total_cap, monthly_cap=monthly_limit,
                contact_cap=contact_limit, external_sends_per_day=external_daily, peak_daily_sends=max(daily),
                external_actual_sends=sum(workspace_daily)-sum(daily),
                peak_rolling_31_day_workspace_sends=max(sum(workspace_daily[max(0,i-30):i+1])
                    for i in range(len(daily))), first_emails=first_count, followups=sum(daily)-first_count,
                total_campaign_sends=sum(daily), counts=counts, paused_days=2,
                remaining_supplied=days*supplied-first_count)


class CapacityReplayTests(unittest.TestCase):
    def test_growth_capacity_with_finite_contacts_and_all_followups(self):
        result=simulate(40,225,5000,1000)
        self.assertEqual(result['first_emails'],1000)
        self.assertGreater(result['followups'],2000)
        self.assertEqual(result['peak_daily_sends'],225)

    def test_competing_workspace_activity_and_monthly_reservations(self):
        result=simulate(45,225,1200,5000,external_daily=10)
        self.assertLessEqual(result['peak_rolling_31_day_workspace_sends'],1200)
        self.assertGreater(result['first_emails'],0)
        self.assertLess(result['first_emails'],5000)
