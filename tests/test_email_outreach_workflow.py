import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import crm_email_outreach as email
import crm_instantly
import crm_store
import crm_web


class EmailWorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, BMT_DATA_DIR=temp.name, INSTANTLY_CAMPAIGN_ID='sample',
                         INSTANTLY_API_KEY='test-only', INSTANTLY_STAGING_LIST_ID='')
        env.start()
        self.addCleanup(env.stop)
        self.client = crm_web.app.test_client()
        with self.client.session_transaction() as sess:
            sess['csrf']='test'
        self.headers={'X-CSRF-Token':'test'}
        self.now=datetime(2026,12,8,22,0,tzinfo=timezone.utc)
        self.inventory={'daily_limit':225,'status':1,'stop_on_reply':True,'complete':True,'mailboxes':[{'email':'sender@example.test','daily_limit':225,'status':1}]}

    def owner(self):
        with self.client.session_transaction() as sess:
            sess['outreach_operator']=True

    def event(self, id, kind, addr='buyer@example.test', day=0, step=None, label=None, text='A test message'):
        return dict(id=id,kind=kind,email=addr,occurred_at=email.iso(self.now+timedelta(days=day)),step=step,
                    campaign_id='sample',mailbox='sender@example.test',interest_status=label,body=text,subject='Ad idea')

    def observe(self, events):
        import json
        with crm_store.connect() as con:
            email.schema(con)
            con.execute('INSERT OR REPLACE INTO crm_email_sync VALUES(?,?,?,NULL,?)',
                        ('sample',email.iso(self.now),None,json.dumps(self.inventory)))
            email.ingest(con,'sample',events)

    def test_capacity_225_less_ten_replies_and_fifteen_new(self):
        events=[self.event('i'+str(i),'initial',f'b{i}@example.test',day=-5,step=0) for i in range(225)]
        events.extend(self.event('r'+str(i),'reply',f'b{i}@example.test',day=-1) for i in range(10))
        self.observe(events)
        snap=email.snapshot(now=self.now)
        self.assertEqual((snap['followups_due'],snap['available_new']),(215,10))
        self.observe([self.event('f'+str(i),'followup',f'b{i}@example.test',step=1) for i in range(10,220)])
        self.observe([self.event('r'+str(i),'reply',f'b{i}@example.test') for i in range(220,225)])
        snap=email.snapshot(now=self.now)
        self.assertEqual((snap['followups_sent'],snap['followups_due'],snap['available_new']),(210,0,15))
        self.assertEqual(snap['mailboxes'],[])

    def test_replay_inbox_matching_and_claim(self):
        lead=crm_store.add_lead('Sample contractor',phone='5550100',email='buyer@example.test',stage='Cold')
        events=[self.event('i','initial',step=0,day=-1),self.event('r','reply',label=1,text='Yes, give me a call')]
        self.observe(events+events)
        snap=email.snapshot(True,self.now)
        self.assertEqual(snap['warm_replies'][0]['original_subject'],'Ad idea')
        self.assertEqual(snap['warm_replies'][0]['lead_id'],lead)
        self.assertEqual(len(crm_store.notes_for(lead)),1)
        self.assertEqual(crm_store.get_lead(lead)['stage'],'Prospect')
        self.assertEqual(self.client.get('/api/email-outreach').json['warm_replies'],[])
        self.assertEqual(self.client.post('/api/email-outreach/review/r',json={'outcome':'handled'},headers=self.headers).status_code,403)
        self.owner()
        self.assertEqual(self.client.post('/api/email-outreach/review/r',json={'outcome':'handled'},headers=self.headers).status_code,200)
        self.assertEqual(email.snapshot(True,self.now)['warm_replies'],[])

    def test_optout_overrides_provider_positive_label_and_excludes_future_steps(self):
        self.observe([self.event('i','initial',step=0,day=-7),self.event('declined','reply',label=1,text='Please remove me from your list')])
        snap=email.snapshot(True,self.now)
        self.assertEqual((snap['warm_replies'],snap['review_replies'],snap['followups_due']),([],[],0))
        with self.assertRaises(ValueError):
            email.review('declined','interested')

    def test_classifies_authored_multiline_reply_and_excludes_quoted_history(self):
        for text in ("Hi Michael,\nPlease unsubscribe our office.", "Hi there,\nNo, thanks.",
                     "Morning, we're not interested.", "Thanks! Please don't contact me again.",
                     "Could you please remove us from this list?"):
            with self.subTest(text=text):
                self.assertEqual(email.classify(dict(body=text,interest_status=1)),'declined')
        reply = "Hey Michael,\nCall me tomorrow.\n\nOn Tue, someone wrote:\nPlease unsubscribe."
        self.assertEqual(email.classify(dict(body=reply)), 'interested')
        # A prospect asking a question should stay available for manual review.
        self.assertEqual(email.classify(dict(body="What would running the ads cost?")), 'review')
        self.assertEqual(email.classify(dict(body='Thanks for the note.', interest_status=1)), 'review')
        self.assertEqual(email.classify(dict(body='Yes, but do not call me, email only.', interest_status=1)), 'review')
        self.assertEqual(email.classify(dict(body='Hey Michael,\nYes, sounds good.', interest_status=1)), 'interested')
        self.assertEqual(email.classify(dict(body="I want to discuss the unsubscribe feature.")), 'review')

    def test_opaque_email_is_never_shown_as_the_original(self):
        self.observe([self.event('unknown','sent_unknown',day=-1,text='An older follow-up'),
                      self.event('reply','reply',label=1,text='Yes, call me.')])
        self.assertIsNone(email.snapshot(True,self.now)['warm_replies'][0]['original_body'])
        self.observe([self.event('intro','initial',day=-12,step=0,text='The confirmed first email')])
        self.assertEqual(email.snapshot(True,self.now)['warm_replies'][0]['original_body'],'The confirmed first email')

    def test_mid_second_ordering_and_same_timestamp_conflicts(self):
        base=self.event('bbb','reply',text='Can you explain?')
        older=dict(base,id='aaa',body='Yes, call me.')
        self.observe([base,older])
        with self.assertRaisesRegex(ValueError,'newer reply'):
            email.review('aaa','later')
        first=self.event('one','reply',addr='another@example.test')
        second=dict(first,id='two',occurred_at=email.iso(self.now+timedelta(microseconds=500)),body='Give me a call')
        self.observe([second,first])
        self.assertIn('two',[r['id'] for r in email.snapshot(True,self.now)['warm_replies']])

    def test_overdue_worker_prioritizes_recent_replies_then_repairs_missing_windows(self):
        previous=self.now-timedelta(days=16)
        with crm_store.connect() as con:
            email.schema(con)
            con.execute('INSERT INTO crm_email_sync(campaign,last_sync) VALUES(?,?)',('sample',email.iso(previous)))
            con.execute('INSERT INTO crm_email_history VALUES(?,?,?)',('sample',email.iso(previous),email.iso(previous)))
        windows=[]
        def collect(start,end):
            windows.append((start,end))
            return []
        with patch.object(crm_instantly,'iter_campaign_pages', side_effect=collect), \
                patch.object(crm_instantly,'iter_stop_pages',return_value=[]), \
                patch.object(crm_instantly,'delivery_summary',return_value=self.inventory), \
                patch.object(crm_instantly,'delivery_counts',return_value=None):
            self.assertTrue(email.sync(self.now))
            self.assertEqual(windows[0],(self.now-timedelta(days=2),self.now))
            self.assertEqual(windows[1],(self.now-timedelta(days=4),self.now-timedelta(days=2)))
            self.assertIsNone(email.snapshot(now=self.now)['available_new'])
            for n in range(1,9):
                email.sync(self.now+timedelta(minutes=16*n))
        self.assertIsNotNone(email.snapshot(now=self.now+timedelta(minutes=128))['available_new'])

    def test_timed_out_worker_cannot_replace_a_newer_checkpoint(self):
        later=self.now+timedelta(minutes=20)
        def collect(start,end):
            if end==self.now:
                email.sync(later)
            return []
        with patch.object(crm_instantly,'iter_campaign_pages',side_effect=collect), \
                patch.object(crm_instantly,'iter_stop_pages',return_value=[]), \
                patch.object(crm_instantly,'delivery_summary',return_value=dict(self.inventory,created_at=email.iso(self.now))), \
                patch.object(crm_instantly,'delivery_counts',return_value=None):
            self.assertFalse(email.sync(self.now))
        self.assertEqual(email.snapshot(now=later)['last_sync_at'],email.iso(later))

    def test_settings_auth_and_disconnected(self):
        with patch.dict(os.environ,INSTANTLY_API_KEY=''):
            snap=email.snapshot(True,self.now)
            self.assertEqual(snap['connection_status'],'not_connected')
            self.assertIsNone(snap['available_new'])
            self.assertFalse(email.sync(self.now))
        self.assertEqual(self.client.get('/api/email-outreach/export.csv').status_code,403)
        self.owner()
        self.assertEqual(self.client.post('/api/email-outreach/settings',headers=self.headers,json={'daily_limit':625,'followup_count':5}).status_code,200)
        self.assertEqual(email.snapshot(True,self.now)['cadence_days'],[3,4,5,7,10])
        self.assertEqual(self.client.post('/api/email-outreach/settings',headers=self.headers,json={'daily_limit':0,'followup_count':10}).status_code,400)
        self.assertIn('bmt_followup_5',self.client.get('/api/email-outreach/export.csv').get_data(as_text=True))
        self.assertEqual(self.client.post('/api/email-outreach/stage',headers=self.headers,json={'confirm':True}).status_code,400)

    def test_partial_poll_can_retry_and_dedup(self):
        evt=self.event('unique','initial',step=0)
        def partial(*args):
            yield [evt]
            raise crm_instantly.InstantlyError('Temporary failure.')
        with patch.object(crm_instantly,'iter_campaign_pages',side_effect=partial):
            self.assertFalse(email.sync(self.now))
        self.assertEqual(email.snapshot(now=self.now)['connection_status'],'sync_error')
        with patch.object(crm_instantly,'iter_campaign_pages',return_value=[[evt]]), \
             patch.object(crm_instantly,'delivery_summary',return_value=self.inventory), \
             patch.object(crm_instantly,'delivery_counts',return_value=None), \
             patch.object(crm_instantly,'iter_stop_pages',return_value=[],create=True):
            self.assertTrue(email.sync(self.now+timedelta(minutes=16)))
            self.assertFalse(email.sync(self.now+timedelta(minutes=17)))
        with crm_store.connect() as con:
            self.assertEqual(con.execute('SELECT count(*) FROM crm_email_events').fetchone()[0],1)

    def test_tz_unknown_step_and_stale_health(self):
        self.observe([self.event('opaque','sent_unknown')])
        self.assertIsNone(email.snapshot(now=self.now)['available_new'])
        self.assertEqual(email.snapshot(now=self.now)['unknown_sent'],1)
        self.assertEqual(email.snapshot(now=self.now+timedelta(hours=2))['connection_status'],'sync_error')


if __name__ == '__main__':
    unittest.main()
