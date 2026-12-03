import unittest,json
import test_outreach_system as base
import crm_outreach_inbox as inbox
import crm_store as store
import crm_outreach_system as machine
from datetime import datetime,timezone,timedelta
import crm_calling as calling
from unittest.mock import patch

class InboxTests(unittest.TestCase):
    setUp=base.OutreachSystemTests.setUp
    tearDown=base.OutreachSystemTests.tearDown
    post=base.OutreachSystemTests.post
    claim=base.OutreachSystemTests.claim
    candidate=base.OutreachSystemTests.candidate
    def test_unanswered_filing_is_reversible_and_compact_rows_keep_reply_metadata(self):
        now=datetime.now(timezone.utc)
        n=store.add_lead('Old DM',phone='5555550100',stage='Outreach',contact_method='Facebook DM',last_contacted_at=(now-timedelta(days=4)).isoformat())
        row=inbox.snapshot(now=now)['conversations'][0]
        self.assertTrue(row['outreach_archived'])
        self.assertFalse(inbox.snapshot(now=now-timedelta(days=2))['conversations'][0]['outreach_archived'])
        self.assertNotIn('conversation',inbox.snapshot(compact=True)['conversations'][0])
        self.post({'op':'request-inbox-check'});run=self.post({'op':'claim'}).json['run']
        self.post(dict(op='inbox-check-result',run_id=run,lead_id=n,channel='Facebook',source_url='https://www.facebook.com/demo',proof='Read the complete live thread and verified the inbound speaker.',messages=[dict(text='Yes, can you call me?',classification='Interested',external_key='late-reply')]))
        row=inbox.snapshot()['conversations'][0];self.assertFalse(row['outreach_archived']);self.assertTrue(row['new_reply']);self.assertTrue(row['has_human_reply'])
        inbox.mark_read(n,row['inbound_sequence'])
        with store.connect() as con:con.execute("UPDATE crm_ai_messages SET state='answered' WHERE direction='inbound'")
        self.assertFalse(inbox.snapshot(now=now+timedelta(days=10))['conversations'][0]['outreach_archived'])

    def test_manual_dm_handoff_is_single_lead_has_context_and_does_not_log_a_call(self):
        n=store.add_lead('Warm DM',phone='',email='owner@example.com',stage='Outreach',contact_method='Instagram DM',last_contacted_at='2026-11-24')
        payload=dict(revision=0,phone='+1 (555) 555-0100',summary='Owner agreed to a short call Thursday about driveway projects.',agreed=True)
        route=f'/api/outreach-inbox/{n}/call-list'
        self.assertEqual(self.client.post(route,json=payload).status_code,403)
        self.assertEqual(self.client.post(route,json={**payload,'agreed':False},headers=self.csrf).status_code,400)
        self.assertEqual(self.client.post(route,json={**payload,'phone':'123'},headers=self.csrf).status_code,400)
        self.assertEqual(self.client.post(route,json=payload,headers=self.csrf).status_code,400)
        hours={'weekly':{str(i):[[420,1320]] for i in range(7)},'source':'Official website: open daily 7 AM–10 PM','source_url':'https://example.com/contact','checked_at':'2026-11-29T19:00:00+00:00'}
        with store.connect() as con:con.execute('UPDATE crm_leads SET lead_timezone=?,business_hours=? WHERE id=?',('America/Chicago',json.dumps(hours),n))
        before=calling.call_counts()['total']
        self.assertEqual(self.client.post(route,json=payload,headers=self.csrf).status_code,200)
        self.assertTrue(self.client.post(route,json=payload,headers=self.csrf).json['duplicate'])
        self.assertEqual(len(store.list_leads()),1);self.assertEqual(calling.call_counts()['total'],before)
        lead=calling.items('dm-leads')[0];self.assertEqual(lead['id'],n);self.assertEqual(lead['phone'],'555-555-0100');self.assertEqual(lead['dm_context'],payload['summary'])
        self.assertEqual(lead['lead_timezone'],'America/Chicago');self.assertEqual(json.loads(lead['business_hours'])['weekly']['0'],[[420,1320]])
        self.assertEqual(lead['stage'],'Cold')
        self.assertTrue(next(x for x in calling.lists() if x['id']=='dm-leads')['scheduled'])
        import crm_schedules
        self.assertEqual(crm_schedules.imported(),[])
        row=inbox.snapshot()['conversations'][0];self.assertTrue(row['dm_call_handoff']);self.assertFalse(row['outreach_archived'])
        calling.outcome('dm-leads',n,lead['revision'],'Follow up','Permission to call the owner Monday, without interest yet.','2026-12-07')
        self.assertEqual(calling.items('dm-leads'),[])
        import crm_followups
        callback=next(x for x in crm_followups.rows() if x['id']==n)
        self.assertEqual(callback['stage'],'Cold');self.assertEqual(callback['follow_up'],'2026-12-07')
        self.assertEqual(inbox.snapshot()['conversations'][0]['contact_method'],'Instagram DM')
        self.post({'op':'request-inbox-check'});run=self.post({'op':'claim'}).json['run']
        self.post(dict(op='inbox-check-result',run_id=run,lead_id=n,channel='Instagram',source_url='https://www.instagram.com/fictional',proof='Isolated test of the known original Instagram thread after a phone call.',messages=[dict(text='Can you call me Friday morning instead?',classification='Question',external_key='after-call')]))
        updated=inbox.snapshot()['conversations'][0]
        self.assertTrue(updated['new_reply']);self.assertEqual(updated['last_dm_contacted_at'],'2026-11-24')
        self.assertEqual(next(x for x in store.list_leads() if x['id']==n)['stage'],'Cold')
        self.post(dict(op='inbox-check-result',run_id=run,lead_id=n,channel='Instagram',source_url='https://www.instagram.com/fictional',proof='Verified a new reply explicitly asking for advertising help.',messages=[dict(text='I am interested in having you handle our advertising.',classification='Interested',external_key='explicit-interest')]))
        self.assertEqual(next(x for x in store.list_leads() if x['id']==n)['stage'],'Prospect')

    def test_call_handoff_preserves_existing_explicit_interest(self):
        run=self.claim()
        hours={'weekly':{},'source':'Hours unknown: not published','source_url':'https://example.com/contact','checked_at':'2026-11-29T19:00:00+00:00'}
        for manual in (False,True):
            with self.subTest(manually_selected=manual):
                phone='555555010'+str(int(manual))
                pid=self.post(self.candidate(run,name='Interested '+str(manual),site='https://interested'+str(int(manual))+'.example',phone=phone)).json['id']
                self.post({'op':'begin-send','id':pid,'run_id':run})
                n=self.post({'op':'send-result','id':pid,'state':'sent','proof':'Verified outgoing message in the isolated test thread.'}).json['lead_id']
                self.post(dict(op='reply',id=pid,text='We want your help with our advertising.',classification='Interested',source_url='https://www.facebook.com/messages/t/123'))
                with store.connect() as con:con.execute('UPDATE crm_leads SET lead_timezone=?,business_hours=?,prospect_tier=1 WHERE id=?',('America/Chicago',json.dumps(hours),n))
                current=next(x for x in store.list_leads() if x['id']==n)
                payload=dict(revision=current['revision'],phone=phone,summary='They explicitly want help with their advertising.',agreed=not manual,manually_selected=manual)
                result=inbox.push_to_call_list(n,payload)
                lead=next(x for x in calling.items(result['list_id']) if x['id']==n)
                self.assertEqual(lead['stage'],'Prospect');self.assertEqual(lead['prospect_tier'],1)

    def test_dm_list_exists_empty_and_closed_or_stale_leads_cannot_be_handed_off(self):
        self.assertEqual(next(x for x in calling.lists() if x['id']=='dm-leads')['total'],0)
        n=store.add_lead('Closed',phone='5555550100',stage='Outreach',last_contacted_at='2026-11-24')
        with store.connect() as con:con.execute("UPDATE crm_leads SET status='Lost' WHERE id=?",(n,))
        p=dict(revision=0,phone='5555550100',summary='Call agreed',agreed=True)
        with self.assertRaises(ValueError):inbox.push_to_call_list(n,p)
        m=store.add_lead('Stale',phone='5555550100',stage='Outreach',last_contacted_at='2026-11-24')
        with self.assertRaises(store.Conflict):inbox.push_to_call_list(m,{**p,'revision':9})

    def test_operator_selected_handoff_records_selection_without_agreement_or_call(self):
        run=self.claim();pid=self.post(self.candidate(run)).json['id']
        self.post({'op':'begin-send','id':pid,'run_id':run})
        n=self.post({'op':'send-result','id':pid,'state':'sent','proof':'Verified outgoing message in the isolated test thread.'}).json['lead_id']
        hours={'weekly':{},'source':'Hours unknown: not published on the official contact page','source_url':'https://democoncrete.example/contact','checked_at':'2026-11-29T19:00:00+00:00'}
        before_calls=calling.call_counts()['total']
        with store.connect() as con:
            con.execute('UPDATE crm_leads SET lead_timezone=?,business_hours=? WHERE id=?',('America/Phoenix',json.dumps(hours),n))
            before_lead=dict(con.execute('SELECT * FROM crm_leads WHERE id=?',(n,)).fetchone())
            before_prospect=dict(con.execute('SELECT * FROM crm_ai_prospects WHERE id=?',(pid,)).fetchone())
            before_messages=[dict(r) for r in con.execute('SELECT * FROM crm_ai_messages')]
            before_events=[dict(r) for r in con.execute('SELECT * FROM crm_call_events')]
        payload=dict(revision=before_lead['revision'],phone='5555550100',summary='Michael selected this company for a Monday call about driveway projects.',manually_selected=True,agreed=False)
        response=self.client.post(f'/api/outreach-inbox/{n}/call-list',json=payload,headers=self.csrf)
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(response.json['list_id'],'warm-leads')
        disclaimer='Manually selected by Michael; no phone-call agreement recorded'
        lead=calling.items('warm-leads')[0];self.assertEqual(calling.items('dm-leads'),[])
        self.assertEqual(lead['id'],n);self.assertEqual(lead['dm_context'],disclaimer+'\n'+payload['summary'])
        self.assertEqual(lead['status'],before_lead['status']);self.assertEqual(lead['last_contacted_at'],before_lead['last_contacted_at'])
        self.assertEqual(lead['stage'],'Cold');self.assertEqual(lead['revision'],before_lead['revision']+1)
        self.assertEqual(calling.call_counts()['total'],before_calls);self.assertEqual(len(store.list_leads()),1)
        with store.connect() as con:
            self.assertEqual(dict(con.execute('SELECT * FROM crm_ai_prospects WHERE id=?',(pid,)).fetchone()),before_prospect)
            self.assertEqual([dict(r) for r in con.execute('SELECT * FROM crm_ai_messages')],before_messages)
            self.assertEqual([dict(r) for r in con.execute('SELECT * FROM crm_call_events')],before_events)
            handoff=dict(con.execute('SELECT * FROM crm_outreach_call_handoffs WHERE lead_id=?',(n,)).fetchone())
            note=con.execute('SELECT text FROM crm_notes WHERE lead_id=? ORDER BY id DESC',(n,)).fetchone()['text']
        self.assertEqual(handoff['summary'],lead['dm_context'])
        self.assertEqual(note,disclaimer+' — added to Warm Leads.\n'+payload['summary']);self.assertNotIn('DM call agreed',note)
        row=inbox.snapshot(lead_id=n)['conversations'][0]
        self.assertFalse(row['has_human_reply']);self.assertEqual(row['conversation_state'],'Waiting on them')
        self.assertEqual(row['dm_call_handoff']['list_id'],'warm-leads')
        self.assertEqual(next(x for x in calling.lists() if x['id']=='dm-leads')['description'],'Companies that agreed to a phone call in outreach. Newest handoffs first.')

    def test_manual_handoff_requires_explicit_true_and_keeps_research_guards(self):
        n=store.add_lead('Operator selection',phone='5555550100',stage='Outreach',last_contacted_at='2026-11-24')
        p=dict(revision=0,phone='5555550100',summary='Michael selected this company for a call.',agreed=False)
        for flag in (None,False,1,'true'):
            candidate=dict(p)
            if flag is not None:candidate['manually_selected']=flag
            with self.subTest(manually_selected=flag):
                with self.assertRaisesRegex(ValueError,'explicitly select'):inbox.push_to_call_list(n,candidate)
        p['manually_selected']=True
        with self.assertRaisesRegex(ValueError,'DM leads requires'):inbox.push_to_call_list(n,{**p,'list_id':'dm-leads'})
        for target in ('other-list',None,[],True):
            with self.subTest(list_id=target):
                with self.assertRaisesRegex(ValueError,'Choose Warm Leads or DM leads'):inbox.push_to_call_list(n,{**p,'list_id':target})
        with self.assertRaisesRegex(ValueError,'phone number'):inbox.push_to_call_list(n,{**p,'phone':'123'})
        with self.assertRaisesRegex(ValueError,'Refresh'):inbox.push_to_call_list(n,{**p,'revision':False})
        with self.assertRaises(store.Conflict):inbox.push_to_call_list(n,{**p,'revision':9})
        with self.assertRaisesRegex(ValueError,'time zone'):inbox.push_to_call_list(n,p)
        with self.assertRaisesRegex(ValueError,'business hours'):inbox.push_to_call_list(n,{**p,'zone':'America/Chicago'})
        hours={'weekly':{},'source':'Hours unknown: not published','source_url':'https://example.com/contact','checked_at':'2026-11-29T19:00:00+00:00'}
        with store.connect() as con:con.execute('UPDATE crm_leads SET business_hours=? WHERE id=?',(json.dumps(hours),n))
        with self.assertRaisesRegex(ValueError,'time zone'):inbox.push_to_call_list(n,{**p,'zone':'Invalid/Zone'})
        self.assertEqual(calling.items('dm-leads'),[]);self.assertEqual(calling.items('warm-leads'),[])
        lead=store.list_leads()[0];self.assertEqual(lead['stage'],'Outreach');self.assertEqual(lead['revision'],0)

    def test_manual_handoff_cannot_override_optout_even_with_stale_snapshot(self):
        n=store.add_lead('Opted out',phone='5555550100',stage='Outreach',contact_method='Facebook DM',last_contacted_at='2026-11-24')
        open_row=inbox.snapshot(lead_id=n)['conversations'][0]
        self.post({'op':'request-inbox-check'});run=self.post({'op':'claim'}).json['run']
        self.post(dict(op='inbox-check-result',run_id=run,lead_id=n,channel='Facebook',source_url='https://www.facebook.com/demo',proof='Read the correct live thread and verified their opt-out.',messages=[dict(text='Do not contact me again.',classification='Not interested',external_key='opt-out')]))
        hours={'weekly':{},'source':'Hours unknown: not published','source_url':'https://example.com/contact','checked_at':'2026-11-29T19:00:00+00:00'}
        with store.connect() as con:
            con.execute('UPDATE crm_leads SET lead_timezone=?,business_hours=? WHERE id=?',('America/Chicago',json.dumps(hours),n))
            before_lead=dict(con.execute('SELECT * FROM crm_leads WHERE id=?',(n,)).fetchone())
            before_notes=[dict(r) for r in con.execute('SELECT * FROM crm_notes WHERE lead_id=?',(n,))]
        p=dict(revision=before_lead['revision'],phone='5555550199',summary='Michael selected this company for a call.',manually_selected=True,agreed=False)
        with self.assertRaisesRegex(ValueError,'Closed or opted-out'):inbox.push_to_call_list(n,p)
        with patch.object(inbox,'snapshot',return_value={'conversations':[open_row]}):
            with self.assertRaisesRegex(ValueError,'has opted out'):inbox.push_to_call_list(n,p)
        self.assertEqual(calling.items('dm-leads'),[]);self.assertEqual(calling.items('warm-leads'),[])
        with store.connect() as con:
            self.assertEqual(dict(con.execute('SELECT * FROM crm_leads WHERE id=?',(n,)).fetchone()),before_lead)
            self.assertEqual([dict(r) for r in con.execute('SELECT * FROM crm_notes WHERE lead_id=?',(n,))],before_notes)
            self.assertIsNone(con.execute('SELECT 1 FROM crm_outreach_call_handoffs WHERE lead_id=?',(n,)).fetchone())
            self.assertIsNone(con.execute('SELECT 1 FROM crm_call_events WHERE lead_id=?',(n,)).fetchone())

    def test_handoff_requires_researched_hours_and_saves_explicit_zone_atomically(self):
        n=store.add_lead('Plano company',phone='5555550100',stage='Outreach',location='Plano, TX',last_contacted_at='2026-11-24')
        p=dict(revision=0,phone='5555550100',summary='Call agreed',agreed=True,zone='America/Chicago')
        with self.assertRaisesRegex(ValueError,'business hours'):inbox.push_to_call_list(n,p)
        self.assertEqual(calling.items('dm-leads'),[])
        self.assertEqual(store.list_leads()[0]['stage'],'Outreach')
        hours={'weekly':{},'source':'Hours unverified: not published on official contact page','source_url':'https://example.com/contact','checked_at':'2026-11-29T19:00:00+00:00'}
        with store.connect() as con:con.execute('UPDATE crm_leads SET business_hours=? WHERE id=?',(json.dumps(hours),n))
        with self.assertRaisesRegex(ValueError,'time zone'):inbox.push_to_call_list(n,{**p,'zone':'Invalid/Zone'})
        self.assertTrue(inbox.push_to_call_list(n,p)['ok'])
        lead=calling.items('dm-leads')[0];self.assertEqual(lead['lead_timezone'],'America/Chicago');self.assertEqual(json.loads(lead['business_hours'])['weekly'],{})

    def test_legacy_handoff_migrates_to_dm_queue_without_changing_contact_history(self):
        n=store.add_lead('Existing callback',phone='5555550100',stage='Prospect',last_contacted_at='2026-11-24')
        with store.connect() as con:
            calling.schema(con)
            con.execute('DROP TABLE IF EXISTS crm_outreach_call_handoffs')
            con.execute('CREATE TABLE crm_outreach_call_handoffs(lead_id INTEGER PRIMARY KEY,pushed_at TEXT NOT NULL,summary TEXT NOT NULL,channel TEXT NOT NULL,account TEXT NOT NULL,contacted_at TEXT)')
            con.execute('INSERT INTO crm_outreach_call_handoffs VALUES(?,?,?,?,?,?)',(n,'2026-11-29','Agreed callback','Instagram DM','Michael','2026-11-24'))
            con.execute("INSERT INTO crm_call_lists(id,name,created_at) VALUES('dm-leads','DM leads',?)",(store.now(),))
            con.execute("INSERT INTO crm_call_items(list_id,lead_id,position) VALUES('dm-leads',?,0)",(n,))
            inbox.schema(con);inbox.schema(con)
            handoff=dict(con.execute('SELECT * FROM crm_outreach_call_handoffs WHERE lead_id=?',(n,)).fetchone())
        self.assertEqual(handoff['list_id'],'dm-leads');self.assertEqual(handoff['contacted_at'],'2026-11-24')
        self.assertEqual([r['id'] for r in calling.items('dm-leads')],[n]);self.assertEqual(calling.items('warm-leads'),[])
        self.assertEqual(inbox.snapshot(lead_id=n)['conversations'][0]['dm_call_handoff']['list_id'],'dm-leads')

    def test_warm_handoff_promotes_to_agreed_dm_callback_without_duplicate_or_new_call(self):
        n=store.add_lead('Warm then agreed',phone='5555550100',stage='Outreach',contact_method='Facebook DM',last_contacted_at='2026-11-24')
        hours={'weekly':{},'source':'Hours unknown: not published','source_url':'https://example.com/contact','checked_at':'2026-11-29T19:00:00+00:00'}
        with store.connect() as con:con.execute('UPDATE crm_leads SET lead_timezone=?,business_hours=? WHERE id=?',('America/Chicago',json.dumps(hours),n))
        p=dict(revision=0,phone='5555550100',summary='Michael selected this company.',manually_selected=True,list_id='warm-leads')
        self.assertEqual(inbox.push_to_call_list(n,p)['list_id'],'warm-leads')
        duplicate=inbox.push_to_call_list(n,p);self.assertTrue(duplicate['duplicate']);self.assertEqual(duplicate['list_id'],'warm-leads')
        warm=calling.items('warm-leads')[0]
        calling.outcome('warm-leads',n,warm['revision'],'No answer','Initial warm call was not answered.')
        self.assertEqual(calling.items('warm-leads'),[])
        before_calls=calling.call_counts()['total']
        current=next(r for r in store.list_leads() if r['id']==n)
        promotion=dict(p,list_id='dm-leads',agreed=True,summary='Owner subsequently agreed to a Tuesday callback.',revision=current['revision'])
        with self.assertRaisesRegex(ValueError,'DM leads requires'):inbox.push_to_call_list(n,{**promotion,'agreed':False})
        with self.assertRaises(store.Conflict):inbox.push_to_call_list(n,{**promotion,'revision':0})
        self.assertEqual(inbox.push_to_call_list(n,promotion)['list_id'],'dm-leads')
        self.assertTrue(inbox.push_to_call_list(n,promotion)['duplicate'])
        self.assertEqual(calling.items('warm-leads'),[])
        lead=calling.items('dm-leads')[0]
        self.assertEqual(lead['id'],n);self.assertEqual(lead['stage'],'Cold');self.assertEqual(lead['dm_context'],promotion['summary'])
        self.assertEqual(lead['last_call_outcome'],'No answer');self.assertEqual(calling.call_counts()['total'],before_calls)
        with store.connect() as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM crm_outreach_call_handoffs WHERE lead_id=?',(n,)).fetchone()[0],1)
            self.assertEqual([r['list_id'] for r in con.execute('SELECT list_id FROM crm_call_items WHERE lead_id=?',(n,))],['dm-leads'])
            handoff=dict(con.execute('SELECT * FROM crm_outreach_call_handoffs WHERE lead_id=?',(n,)).fetchone())
            notes=[r['text'] for r in con.execute('SELECT text FROM crm_notes WHERE lead_id=? ORDER BY id',(n,))]
        self.assertEqual(handoff['list_id'],'dm-leads');self.assertEqual(handoff['contacted_at'],'2026-11-24');self.assertEqual(handoff['channel'],'Facebook DM')
        self.assertTrue(any(text.startswith('Manually selected by Michael; no phone-call agreement recorded') for text in notes))
        self.assertTrue(notes[-1].startswith('DM call agreed — added to DM leads.'))
        with self.assertRaisesRegex(ValueError,'already in DM leads'):inbox.push_to_call_list(n,{**p,'revision':lead['revision']})
        self.assertEqual(len(store.list_leads()),1)

    def test_both_outreach_queues_are_reusable_newest_first_and_hide_handled_rows(self):
        hours={'weekly':{},'source':'Hours unknown: not published','source_url':'https://example.com/contact','checked_at':'2026-11-29T19:00:00+00:00'}
        ids={}
        for list_id in ('dm-leads','warm-leads'):
            ids[list_id]=[]
            for index in range(2):
                n=store.add_lead(list_id+str(index),phone='5555550100',stage='Outreach',last_contacted_at='2026-11-24')
                with store.connect() as con:con.execute('UPDATE crm_leads SET lead_timezone=?,business_hours=? WHERE id=?',('America/Chicago',json.dumps(hours),n))
                inbox.push_to_call_list(n,dict(revision=0,phone='5555550100',summary='Selected for a call.',list_id=list_id,agreed=list_id=='dm-leads',manually_selected=list_id=='warm-leads'))
                ids[list_id].append(n)
            self.assertEqual([r['id'] for r in calling.items(list_id)],list(reversed(ids[list_id])))
        queues=[r for r in calling.lists() if r['id'] in ids]
        self.assertEqual([r['id'] for r in queues],['dm-leads','warm-leads'])
        self.assertEqual([r['name'] for r in queues],['DM leads','Warm Leads'])
        self.assertEqual([r['total'] for r in queues],[2,2]);self.assertTrue(all(r['scheduled'] for r in queues))
        for list_id in ids:
            lead=calling.items(list_id)[0]
            calling.outcome(list_id,lead['id'],lead['revision'],'No answer')
            self.assertEqual([r['id'] for r in calling.items(list_id)],[ids[list_id][0]])
            self.assertEqual(next(r for r in calling.lists() if r['id']==list_id)['total'],1)

    def test_legacy_followup_is_not_filed_as_unanswered(self):
        n=store.add_lead('Legacy follow-up',phone='5555550100',stage='Outreach',last_contacted_at='2026-01-01')
        with store.connect() as con:con.execute("UPDATE crm_leads SET status='Follow-up' WHERE id=?",(n,))
        row=inbox.snapshot()['conversations'][0]
        self.assertFalse(row['outreach_archived']);self.assertTrue(row['outreach_followup']);self.assertFalse(row['has_human_reply'])

    def test_auto_acknowledgements_are_not_human_replies_or_unread_pings(self):
        n=store.add_lead('Auto reply',phone='5555550100',stage='Outreach',contact_method='Facebook DM',last_contacted_at=(datetime.now(timezone.utc)-timedelta(days=5)).isoformat())
        self.post({'op':'request-inbox-check'});run=self.post({'op':'claim'}).json['run']
        self.post(dict(op='inbox-check-result',run_id=run,lead_id=n,channel='Facebook',source_url='https://www.facebook.com/fictional',proof='Isolated test of a platform automatic acknowledgement.',messages=[dict(text='Thank you for contacting us. Someone will reach out soon.',classification='Auto-reply',external_key='auto-only')]))
        row=inbox.snapshot()['conversations'][0]
        self.assertFalse(row['new_reply']);self.assertFalse(row['has_human_reply']);self.assertTrue(row['outreach_archived'])
    # Reuse isolated app setup, without inheriting the entire system test suite.
    def test_legacy_check_unread_and_answered_are_separate(self):
        n=store.add_lead('Demo',phone='5555550100',stage='Outreach',contact_method='Facebook DM',last_contacted_at='2026-11-24')
        self.post({'op':'request-inbox-check'})
        claim=self.post({'op':'claim'}).json
        self.assertEqual(claim['mode'],'check')
        self.assertFalse(machine.snapshot()['config']['enabled'])
        payload=dict(op='inbox-check-result',run_id=claim['run'],lead_id=n,channel='Facebook',source_url='https://www.facebook.com/demo',proof='Verified complete live company thread and incoming speaker.',messages=[dict(text='Can you explain the advertising fee?',classification='Question',external_key='real-message-1')])
        self.assertEqual(self.post(payload).json['new_replies'],1)
        self.assertEqual(self.post(payload).json['new_replies'],0)
        row=inbox.snapshot()['conversations'][0]
        self.assertEqual(row['conversation_state'],'Needs reply');self.assertTrue(row['new_reply'])
        self.assertTrue(row['last_checked_at'])
        inbox.mark_read(n,row['inbound_sequence'])
        row=inbox.snapshot()['conversations'][0]
        self.assertFalse(row['new_reply']);self.assertEqual(row['conversation_state'],'Needs reply')
        rejected=self.post({'op':'begin-reply','run_id':claim['run'],'id':'inbox:'+str(n)},ok=False)
        self.assertEqual(rejected.status_code,400);self.assertIn('read-only',rejected.json['error'])
        with store.connect() as con:
            con.execute("UPDATE crm_ai_messages SET state='answered' WHERE direction='inbound'")
        self.assertEqual(inbox.snapshot()['conversations'][0]['conversation_state'],'Waiting on them')
        self.post({'op':'finish','run_id':claim['run'],'summary':'Checked one thread; no outbound messages sent.'})
        self.assertFalse(machine.snapshot()['config']['enabled'])

    def test_open_cannot_hide_a_reply_arriving_after_snapshot(self):
        n=store.add_lead('Demo',phone='5555550100',stage='Outreach',contact_method='Facebook DM',last_contacted_at='2026-11-24')
        self.post({'op':'request-inbox-check'});run=self.post({'op':'claim'}).json['run']
        p=dict(op='inbox-check-result',run_id=run,lead_id=n,channel='Facebook',source_url='https://www.facebook.com/demo',proof='Read the correct live conversation.',messages=[dict(text='First question',classification='Question',external_key='1')])
        self.post(p);old=inbox.snapshot()['conversations'][0]
        p['messages']=[dict(text='Second question',classification='Question',external_key='2')];self.post(p)
        inbox.mark_read(n,old['inbound_sequence'])
        self.assertTrue(inbox.snapshot()['conversations'][0]['new_reply'])

    def test_confirmed_intro_enters_inbox_and_booking_keeps_conversation(self):
        run=self.claim();p=self.candidate(run);pid=self.post(p).json['id']
        self.post({'op':'begin-send','id':pid,'run_id':run})
        n=self.post({'op':'send-result','id':pid,'state':'sent','proof':'Verified outgoing message in live thread.'}).json['lead_id']
        row=inbox.snapshot()['conversations'][0]
        self.assertEqual(row['id'],n);self.assertEqual(row['conversation_state'],'Waiting on them')
        with store.connect() as con:con.execute("UPDATE crm_leads SET stage='Prospect',status='Call booked' WHERE id=?",(n,))
        row=inbox.snapshot()['conversations'][0]
        self.assertEqual(row['conversation_state'],'Meeting booked');self.assertTrue(row['conversation'])

    def test_booked_customer_question_still_needs_reply_and_check_stays_read_only(self):
        n=store.add_lead('Demo',phone='5555550100',stage='Outreach',contact_method='Facebook DM',last_contacted_at='2026-11-24')
        self.post({'op':'request-inbox-check'});run=self.post({'op':'claim'}).json['run']
        p=dict(op='inbox-check-result',run_id=run,lead_id=n,channel='Facebook',source_url='https://www.facebook.com/demo',proof='Read the correct live conversation.',messages=[dict(text='What should I bring to our meeting?',classification='Question',external_key='1')])
        self.post(p)
        with store.connect() as con:con.execute("UPDATE crm_leads SET status='Call booked' WHERE id=?",(n,))
        self.assertEqual(inbox.snapshot()['conversations'][0]['conversation_state'],'Needs reply')
        self.assertEqual(self.post({'op':'settings','enabled':True},ok=False).status_code,400)
        self.assertFalse(machine.snapshot()['config']['enabled'])
        self.assertEqual(self.client.post(f'/api/outreach-inbox/{n}/read',json=['invalid'],headers=self.csrf).status_code,400)

    def test_optout_is_not_reopened_by_later_batch_message(self):
        n=store.add_lead('Demo',phone='5555550100',stage='Outreach',contact_method='Facebook DM',last_contacted_at='2026-11-24')
        self.post({'op':'request-inbox-check'});run=self.post({'op':'claim'}).json['run']
        p=dict(op='inbox-check-result',run_id=run,lead_id=n,channel='Facebook',source_url='https://www.facebook.com/demo',proof='Read the correct live conversation.',messages=[dict(text='Do not contact me again.',classification='Not interested',external_key='1'),dict(text='Old question from earlier',classification='Interested',external_key='2')])
        self.post(p)
        with store.connect() as con:
            prospect=con.execute('SELECT * FROM crm_ai_prospects WHERE lead_id=?',(n,)).fetchone()
            self.assertEqual(prospect['state'],'stopped');self.assertEqual(prospect['conversation_stage'],'Not interested')
        self.assertEqual(store.list_leads()[0]['stage'],'Outreach')
        self.assertEqual(inbox.snapshot()['conversations'][0]['conversation_state'],'Closed')

    def test_manual_check_request_retry_does_not_queue_a_second_run(self):
        self.post({'op':'request-inbox-check'})
        run=self.post({'op':'claim'}).json['run']
        retry=self.post({'op':'request-inbox-check'}).json
        self.assertTrue(retry['running']);self.assertFalse(retry['queued'])
        self.post({'op':'finish','run_id':run,'summary':'Read-only test completed.'})
        self.assertIsNone(self.post({'op':'claim'}).json['run'])
