import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import crm_web
import crm_store as store
import crm_calling as calling
import crm_booking as booking


class FakeProviders:
    def __init__(self): self.zoom_calls=0;self.calendar_calls=0;self.fail_calendar=False
    def free(self,details): pass
    def zoom(self,details):
        self.zoom_calls+=1
        return '123','https://example.zoom.us/j/123'
    def calendar(self,details,job_id,url):
        self.calendar_calls+=1
        if self.fail_calendar: raise booking.ProviderError('Calendar unavailable')
        return job_id,'https://calendar.google.com/calendar/event?eid=test'


class CallingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name})
        self.env.start()
        self.client=crm_web.app.test_client();self.client.get('/')
        with self.client.session_transaction() as s:self.headers={'X-CSRF-Token':s['csrf']}

    def tearDown(self): self.env.stop();self.tmp.cleanup()

    def test_pipeline_counters_count_wins_and_preserve_booked_wins(self):
        self.assertEqual(calling.pipeline_counts(), dict(booked=0, closes=0))
        with store.connect() as con:
            for name,status,stamp in [('Booked','Call booked','2030-01-01'),('Converted','Won','2030-01-01'),('Direct win','Won',None),('Lost test','Lost','2030-01-01'),('Pending','New',None)]:
                con.execute('INSERT INTO crm_leads(company,status,booked_at,created_at,updated_at) VALUES(?,?,?,?,?)',(name,status,stamp,store.now(),store.now()))
        self.assertEqual(calling.pipeline_counts(), dict(booked=2, closes=2))
        self.assertEqual(self.client.get('/api/calling/counts').json['booked'],2)
        counts=self.client.post('/api/calling/new-day',headers=self.headers).json
        self.assertEqual((counts['booked'],counts['closes']),(2,2))

    def correction_booking(self):
        n=store.add_lead('Correction test','Pat','2125550100',email='typo@example.com')
        with store.connect() as con:
            con.execute("UPDATE crm_leads SET status='Call booked',call_date='2030-01-02',call_time='09:00',call_zone='Eastern',call_start_utc='2030-01-02T14:00:00+00:00',zoom_url='https://example.zoom.us/j/123',booking_version=1,confirmation_sent_at=?,booked_at=? WHERE id=?",(store.now(),store.now(),n))
            booking.schema(con)
            con.execute("INSERT INTO crm_booking_jobs(id,lead_id,payload,state,event_id,zoom_url,updated_at) VALUES('original',?,?,'complete','event123','https://example.zoom.us/j/123',?)",(n,json.dumps({'email':'typo@example.com','host':{'calendar_id':'host@example.com'}}),store.now()))
        return n

    def test_correct_booking_email_resumes_calendar_failure_without_new_meeting(self):
        n=self.correction_booking()
        provider=unittest.mock.Mock()
        provider.correct_attendee.side_effect=booking.ProviderError('Calendar unavailable')
        sent=[]
        sender=lambda *args: sent.append(args) or {'ok':True}
        with self.assertRaisesRegex(ValueError,'Calendar unavailable'):
            booking.correct_email(n,1,'correct@example.com',provider,sender)
        lead=store.list_leads()[0]
        self.assertEqual((lead['email'],lead['booking_version']),('correct@example.com',2))
        self.assertEqual(sent,[])
        with self.assertRaisesRegex(ValueError,'calendar invitation'):
            __import__('crm_appointments').send(n,2,sender=sender)
        provider.correct_attendee.side_effect=None
        booking.correct_email(n,2,'correct@example.com',provider,sender)
        self.assertEqual(len(sent),1);self.assertEqual(sent[0][0],'correct@example.com')
        lead=store.list_leads()[0]
        self.assertEqual(lead['zoom_url'],'https://example.zoom.us/j/123')
        self.assertEqual(lead['call_start_utc'],'2030-01-02T14:00:00+00:00')
        self.assertTrue(lead['confirmation_sent_at'])
        with self.assertRaises(store.Conflict): booking.correct_email(n,1,'correct@example.com',provider,sender)
        self.assertEqual(len(sent),1)
        self.assertEqual(calling.pipeline_counts()['booked'],1)

    def test_correct_booking_email_smtp_retry_and_endpoint_validation(self):
        n=self.correction_booking();provider=unittest.mock.Mock()
        with self.assertRaisesRegex(ValueError,'delivery failed'):
            booking.correct_email(n,1,'correct@example.com',provider,lambda *a:{'ok':False})
        booking.correct_email(n,2,'correct@example.com',provider,lambda *a:{'ok':True},reviewed_sent_mail=True)
        self.assertEqual(provider.correct_attendee.call_count,1)
        path=f'/api/leads/{n}/booking-email'
        self.assertEqual(self.client.post(path,json={'version':2,'email':'bad'},headers=self.headers).status_code,400)
        self.assertEqual(self.client.post(path,json={'version':2,'email':'new@example.com'}).status_code,403)

    def test_calendar_email_correction_preserves_other_guests_and_recovers_patch(self):
        provider=booking.Providers();provider.google_token='mock'
        event={'attendees':[{'email':'typo@example.com'},{'email':'host@example.com','organizer':True},{'email':'closer@example.com'}]}
        details={'host':{'calendar_id':'host@example.com'}}
        with patch.object(booking,'request_json',side_effect=[event,{}]) as request:
            provider.correct_attendee(details,'event123','typo@example.com','correct@example.com')
            payload=request.call_args.kwargs['json']
            self.assertEqual({a['email'] for a in payload['attendees']},{'host@example.com','closer@example.com','correct@example.com'})
            self.assertEqual(set(payload),{'attendees'})
        event['attendees']=payload['attendees']
        with patch.object(booking,'request_json',return_value=event) as request:
            provider.correct_attendee(details,'event123','typo@example.com','correct@example.com')
            self.assertEqual(request.call_count,1)

    def upload(self,raw,commit='false'):
        return self.client.post('/api/calling/import',data={'name':'Test list','file':(io.BytesIO(raw.encode()),'leads.csv'),'commit':commit},headers=self.headers)

    def test_imported_list_is_in_fast_picker_without_building_schedules(self):
        result=self.upload('Company,Phone\nPicker fixture,9165550100\n','true').json
        with patch('crm_schedules.lists',side_effect=AssertionError('Do not build slow schedules')):
            lists=self.client.get('/api/calling/lists?summary=1').json['lists']
        self.assertEqual(next(x for x in lists if x['id']==result['list_id'])['name'],'Test list')
        self.assertNotIn('manual-leads',{x['id'] for x in lists})

    def test_archive_removes_only_reviewed_cohort_and_keeps_recovery_and_history(self):
        result=self.upload('Company,Phone\nUnrelated fixture,9165550100\nConcrete fixture,9165550101\n','true').json
        rows=calling.items(result['list_id']);selected,retained=rows
        payload={'leads':[{'id':selected['id'],'revision':selected['revision']}],'reason':'Owner requested removal after spreadsheet backup.'}
        before=calling.call_counts()
        stale={**payload,'leads':[{'id':selected['id'],'revision':selected['revision']+1}]}
        self.assertEqual(self.client.post('/api/calling/archive',headers=self.headers,json=stale).status_code,409)
        self.assertEqual(len(store.list_leads()),2)
        response=self.client.post('/api/calling/archive',headers=self.headers,json=payload)
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(response.json['removed'],1)
        self.assertEqual([x['id'] for x in store.list_leads()],[retained['id']])
        self.assertEqual([x['id'] for x in calling.items(result['list_id'])],[retained['id']])
        self.assertEqual(store.get_lead(selected['id'])['stage'],'Archived')
        self.assertEqual(calling.call_counts(),before)
        with store.connect() as con:
            recovery=json.loads(con.execute('SELECT previous_records FROM crm_archive_batches').fetchone()[0])
            self.assertEqual(recovery[0]['id'],selected['id'])
            self.assertEqual(recovery[0]['stage'],'Cold')

    def test_primary_list_is_the_only_picker_choice_and_keeps_archived_lists(self):
        old=self.upload('Company,Phone\nOld company,9165550100\n','true').json['list_id']
        new=self.upload('Company,Phone\nConcrete fixture,9165550101\n','true').json['list_id']
        before=calling.call_counts()
        response=self.client.post('/api/calling/primary-list',headers=self.headers,json={'list_id':new})
        self.assertEqual(response.status_code,200,response.json)
        for query in ('','?summary=1'):
            self.assertEqual([x['id'] for x in self.client.get('/api/calling/lists'+query).json['lists']],[new])
        self.assertIn(old,{x['id'] for x in self.client.get('/api/calling/lists?view=all').json['lists']})
        self.assertEqual(len(calling.items(old)),1)
        self.assertEqual(len(store.list_leads()),2)
        self.assertEqual(calling.call_counts(),before)
        current=self.client.get('/api/calling/cursor').json
        self.assertEqual(current['list_id'],new)
        self.assertEqual(current['lead_id'],calling.items(new)[0]['id'])

    def test_filter_list_preserves_contacts_other_lists_and_call_history(self):
        raw='Company,Phone\nConcrete fixture,9165550100\nFence fixture,9165550101\n'
        first=self.upload(raw,'true').json['list_id'];other=self.upload(raw,'true').json['list_id']
        rows=calling.items(first);ids=[x['id'] for x in rows]
        calling.outcome(first,ids[1],rows[1]['revision'],'No answer')
        before=calling.call_counts()
        path='/api/calling/lists/'+first+'/filter'
        self.assertEqual(self.client.post(path,headers=self.headers,json={'expected_ids':[ids[0]],'keep_ids':[ids[0]]}).status_code,409)
        result=self.client.post(path,headers=self.headers,json={'expected_ids':ids,'keep_ids':[ids[0]]})
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual([x['id'] for x in calling.items(first)],[ids[0]])
        self.assertEqual([x['id'] for x in calling.items(other)],ids)
        self.assertEqual(len(store.list_leads()),2)
        self.assertIn(ids[1],{x['id'] for x in calling.called()})
        self.assertEqual(calling.call_counts(),before)

    def test_every_recorded_outcome_removes_shared_lead_from_all_uncalled_lists(self):
        for index,outcome in enumerate(('Called','No answer','Not interested','Follow up')):
            with self.subTest(outcome=outcome):
                raw=f'Company,Phone,Location,Time zone\nOutcome {index},916555010{index},Sacramento CA,Pacific (US)\n'
                first=self.upload(raw,'true').json['list_id']
                second=self.upload(raw,'true').json['list_id']
                lead=self.client.get('/api/calling/lists/'+first).json['leads'][0]
                response=self.client.post(f"/api/calling/lists/{first}/{lead['id']}/outcome",
                    headers=self.headers,json={'revision':lead['revision'],'outcome':outcome,'note':'Test call outcome'})
                self.assertEqual(response.status_code,200,response.json)
                for list_id in (first,second):
                    self.assertEqual(self.client.get('/api/calling/lists/'+list_id).json['leads'],[])
                    self.assertEqual(len(self.client.get('/api/calling/lists/'+list_id+'?view=source').json['leads']),1)
                self.assertIn(lead['id'],{x['id'] for x in self.client.get('/api/calling/called').json['leads']})

    def test_preview_import_dedupe_and_call_history(self):
        n=store.add_lead('Existing','Pat','+1 212 555 0100',need='Keep these notes')
        raw='Company,Location,Phone number,Notes\nExisting,NY,(212) 555-0100,Overwrite?\nNew Co,Boston,6175550101,Concrete patios\nNew Co,Boston,+1 617 555 0101,Duplicate\n'
        result=self.upload(raw).json
        self.assertEqual((result['new'],result['existing'],result['duplicates']),(1,1,1))
        self.assertEqual(len(store.list_leads()),1)
        result=self.upload(raw,'true').json
        items=calling.items(result['list_id']);self.assertEqual(len(items),2)
        self.assertEqual(next(l for l in items if l['id']==n)['need'],'Keep these notes')
        new=next(l for l in items if l['id']!=n);self.assertEqual(new['stage'],'Cold')
        path=f"/api/calling/lists/{result['list_id']}/{new['id']}/outcome"
        payload=dict(revision=new['revision'],outcome='Follow up',follow_up='2030-02-01',note='Owner returns Friday')
        self.assertEqual(self.client.post(path,json=payload,headers=self.headers).status_code,200)
        self.assertEqual(self.client.post(path,json=payload,headers=self.headers).status_code,409)
        saved=next(l for l in store.list_leads() if l['id']==new['id'])
        self.assertEqual(saved['status'],'Follow-up');self.assertEqual(saved['follow_up'],'2030-02-01')
        self.assertIn('Owner returns Friday',store.notes_for(new['id'])[0]['text'])

    def test_import_is_atomic_and_accepts_title_rows_in_xlsx(self):
        self.assertEqual(self.upload('Company,Phone\nGood,2125550100\nBad,\n','true').status_code,400)
        self.assertEqual(store.list_leads(),[])
        from openpyxl import Workbook
        book=Workbook();s=book.active;s.append(['BMT calling']);s.append([]);s.append(['Company','Phone number']);s.append(['Sample',2125550100])
        data=io.BytesIO();book.save(data);data.seek(0)
        response=self.client.post('/api/calling/import',data={'file':(data,'leads.xlsx'),'commit':'true'},headers=self.headers)
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(response.json['new'],1)

    def test_phone_booking_resume_does_not_create_zoom_or_duplicate_confirmation(self):
        result=self.upload('Company,Phone,Location\nSample,2125550100,"Albany, NY"\n','true').json
        lead=calling.items(result['list_id'])[0]
        host=dict(id='michael',name='Michael',email='michael@example.com',zoom_user='michael@example.com',calendar_id='michael@example.com')
        provider=FakeProviders();provider.fail_calendar=True
        data=dict(revision=lead['revision'],contact='Pat',email='pat@example.com',date='2030-01-02',time='09:00',zone='Eastern',host_id='michael',list_id=result['list_id'],note='Needs consistent project posts')
        with patch.object(booking,'connection_status',return_value={'ready':True}),patch.object(booking,'hosts',return_value=[host]),patch.object(booking,'Providers',return_value=provider):
            job=booking.create(lead['id'],data)
        self.assertEqual(job['state'],'failed');self.assertFalse(job['zoom_url'])
        self.assertEqual(job['booking_mode'],'phone');self.assertEqual(job['phone'],'2125550100')
        self.assertNotEqual(store.list_leads()[0]['status'],'Call booked')
        provider.fail_calendar=False
        with patch('tools.email_sender.send_email',return_value={'ok':False}):
            job=booking.resume(job['id'],provider)
        self.assertEqual(job['state'],'confirmation_failed')
        self.assertEqual(store.list_leads()[0]['status'],'Call booked')
        sender=lambda *args: {'ok':True}
        job=booking.resume(job['id'],provider,lambda *a:self.fail('Must review Sent mail before retrying'))
        self.assertEqual(job['state'],'confirmation_failed')
        job=booking.resume(job['id'],provider,sender,reviewed_sent_mail=True)
        self.assertEqual(job['state'],'complete');self.assertEqual(provider.zoom_calls,0)
        self.assertEqual(provider.calendar_calls,2)
        job=booking.resume(job['id'],provider,lambda *a:self.fail('Duplicate send'))
        self.assertEqual(job['state'],'complete')
        self.assertEqual(calling.items(result['list_id'])[0]['outcome'],'Booked')
        self.assertEqual(calling.call_counts()['total'],1)
        # Closing a completed call must release its CRM-only slot reservation.
        with store.connect() as con:
            con.execute("UPDATE crm_leads SET status='Lost' WHERE id=?",(lead['id'],))
        next_id=store.add_lead('Another company','Pat','2125550101',location='Albany, NY')
        data.update(revision=0,list_id=None)
        with patch.object(booking,'connection_status',return_value={'ready':True}),patch.object(booking,'hosts',return_value=[host]),patch.object(booking,'Providers',return_value=provider),patch('tools.email_sender.send_email',return_value={'ok':True}):
            self.assertEqual(booking.create(next_id,data)['state'],'complete')

    def test_uncertain_zoom_and_concurrent_claim_block_retry(self):
        n=store.add_lead('Test','Pat','2125550100')
        details=dict(host={'id':'michael','name':'Michael'},start='2030-01-02T14:00:00+00:00')
        with store.connect() as con:
            booking.schema(con)
            con.execute("INSERT INTO crm_booking_jobs(id,lead_id,payload,state,updated_at) VALUES('job',?,?, 'pending',?)",(n,json.dumps(details),store.now()))
        provider=FakeProviders()
        provider.zoom=lambda d: (_ for _ in ()).throw(booking.ProviderError('Interrupted',uncertain=True))
        job=booking.resume('job',provider)
        self.assertEqual(job['state'],'review')
        with self.assertRaises(ValueError):booking.resume('job',provider)

    def test_connections_required_and_csrf(self):
        with patch.object(booking,'connection_status',return_value={'ready':False}):
            response=self.client.post('/api/leads/1/book',json={},headers=self.headers)
            self.assertEqual(response.status_code,400)
        self.assertEqual(self.client.post('/api/calling/import').status_code,403)

    def test_failed_draft_can_be_released_but_created_meeting_cannot(self):
        n=store.add_lead('Test','Pat','2125550100')
        with store.connect() as con:
            booking.schema(con)
            con.execute("INSERT INTO crm_booking_jobs(id,lead_id,payload,state,updated_at) VALUES('a',?,'{}','failed',?)",(n,store.now()))
            con.execute("INSERT INTO crm_booking_jobs(id,lead_id,payload,state,zoom_id,updated_at) VALUES('b',?,'{}','failed','123',?)",(n,store.now()))
        booking.abandon('a');self.assertEqual(booking.get_job('a')['state'],'abandoned')
        with self.assertRaises(ValueError):booking.abandon('b')

    def test_calendar_recovers_existing_event_without_sending_another_invitation(self):
        provider=booking.Providers();provider.google_token='test-token'
        response=type('Response',(),{'status_code':200,'json':lambda self:{'htmlLink':'https://calendar.google.com/test'}})()
        with patch('crm_booking.requests.get',return_value=response),patch('crm_booking.request_json') as create:
            event_id,url=provider.calendar({'host':{'calendar_id':'michael@example.com'}},'abc123','https://example.zoom.us/j/123')
            self.assertEqual(event_id,'bmtabc123');self.assertTrue(url);create.assert_not_called()

    def test_calendar_rechecks_availability_before_recovery_insert(self):
        provider=booking.Providers();provider.google_token='test-token'
        response=type('Response',(),{'status_code':404})()
        details={'host':{'calendar_id':'host@example.com'},'start':'2030-01-02T14:00:00+00:00'}
        with patch('crm_booking.requests.get',return_value=response),patch.object(provider,'free',side_effect=ValueError('Host became busy')) as free,patch('crm_booking.request_json') as insert:
            with self.assertRaisesRegex(ValueError,'became busy'):provider.calendar(details,'abc123','https://example.zoom.us/j/123')
            free.assert_called_once_with(details);insert.assert_not_called()

    def test_confirmation_review_reconciles_delivery_without_duplicate_send(self):
        n=store.add_lead('Review fixture',contact='Pat',phone='2125550100',email='pat@example.com',location='Albany, NY')
        host=dict(id='michael',name='Michael',email='host@example.com',zoom_user='host@example.com',calendar_id='host@example.com')
        accepted=[]
        def ambiguous(*args,**kwargs):accepted.append(args);return {'ok':False}
        with patch.object(booking,'connection_status',return_value={'ready':True}),patch.object(booking,'hosts',return_value=[host]),patch.object(booking,'Providers',return_value=FakeProviders()),patch('tools.email_sender.send_email',side_effect=ambiguous):
            job=booking.create(n,dict(revision=0,contact='Pat',email='pat@example.com',date='2030-01-02',time='09:00',zone='Eastern',host_id='michael'))
        self.assertEqual(job['state'],'confirmation_failed');self.assertEqual(len(accepted),1)
        job=booking.resume(job['id'],FakeProviders(),lambda *a:self.fail('Unreviewed resend'))
        self.assertEqual(job['state'],'confirmation_failed')
        with store.connect() as con:con.execute("UPDATE crm_leads SET status='Won' WHERE id=?",(n,))
        with self.assertRaisesRegex(ValueError,'closed'):
            booking.resume(job['id'],FakeProviders(),lambda *a:self.fail('Closed company must not be reopened'),reviewed_sent_mail=True)
        self.assertEqual(store.list_leads()[0]['status'],'Won')
        job=booking.review_confirmation(job['id'],dict(version=job['booking_version'],delivered=True,proof='Found the exact recipient, subject and meeting in Sent mail.'))
        self.assertEqual(job['state'],'complete')
        booking.resume(job['id'],FakeProviders(),lambda *a:self.fail('Delivery already confirmed'))
        self.assertEqual(len(accepted),1)

    def test_interrupted_confirmation_can_only_be_reviewed_after_safety_window(self):
        n=self.correction_booking()
        with store.connect() as con:
            details=dict(start='2030-01-02T14:00:00+00:00',host={'id':'michael','name':'Michael','calendar_id':'host@example.com'})
            con.execute("UPDATE crm_booking_jobs SET state='sending_confirmation',busy=1,zoom_id='123',payload=?,updated_at=? WHERE id='original'",(json.dumps(details),store.now()))
        payload=dict(version=1,delivered=False,proof='Checked Sent mail for this recipient and exact confirmation; not delivered.')
        with self.assertRaisesRegex(ValueError,'five minutes'):booking.review_confirmation('original',payload)
        with store.connect() as con:
            con.execute("UPDATE crm_booking_jobs SET updated_at='2020-01-01T00:00:00+00:00' WHERE id='original'")
            con.execute('UPDATE crm_leads SET confirmation_sent_at=NULL WHERE id=?',(n,))
        # This interruption happened before an email claim was created.
        self.assertEqual(booking.review_confirmation('original',payload)['state'],'confirmation_failed')
        with store.connect() as con:
            self.assertIsNone(con.execute('SELECT confirmation_sent_at FROM crm_leads WHERE id=?',(n,)).fetchone()[0])

    def test_zoom_result_persistence_failure_requires_review_without_recreation(self):
        n=store.add_lead('Persistence test',contact='Pat',email='pat@example.com')
        details=dict(host={'id':'michael','name':'Michael'},start='2030-01-02T14:00:00+00:00')
        with store.connect() as con:
            booking.schema(con)
            con.execute("INSERT INTO crm_booking_jobs(id,lead_id,payload,state,updated_at) VALUES('persist',?,?,'pending',?)",(n,json.dumps(details),store.now()))
        provider=FakeProviders();real_save=booking.save_job
        def fail_result(job_id,**values):
            if 'zoom_id' in values:raise OSError('Simulated failed local result write')
            return real_save(job_id,**values)
        with patch.object(booking,'save_job',side_effect=fail_result):job=booking.resume('persist',provider)
        self.assertEqual(job['state'],'review');self.assertEqual(provider.zoom_calls,1)
        with self.assertRaises(ValueError):booking.resume('persist',provider)
        self.assertEqual(provider.zoom_calls,1)

    def test_daily_counter_reset_preserves_total_and_follows_vancouver_midnight(self):
        result=self.upload('Company,Phone\nSample,2125550100\n','true').json
        lead=calling.items(result['list_id'])[0]
        first='2030-01-02T06:59:00+00:00' # Jan 1, 11:59 p.m. Vancouver
        second='2030-01-02T07:01:00+00:00' # Jan 2, 12:01 a.m. Vancouver
        with patch.object(store,'now',return_value=first):
            calling.outcome(result['list_id'],lead['id'],lead['revision'],'No answer')
        before=datetime.fromisoformat(first)
        self.assertEqual(calling.call_counts(instant=before),dict(total=1,today=1,day='2030-01-01'))
        self.assertEqual(calling.call_counts(reset=True,instant=before)['today'],0)
        self.assertEqual(calling.call_counts(instant=before)['total'],1)
        fresh=calling.items(result['list_id'])[0]
        with patch.object(store,'now',return_value=second):
            calling.outcome(result['list_id'],lead['id'],fresh['revision'],'Called')
        counts=calling.call_counts(instant=datetime.fromisoformat(second))
        self.assertEqual(counts,dict(total=2,today=1,day='2030-01-02'))
        # Repeated reads/backfills never count the same event twice.
        self.assertEqual(calling.call_counts(instant=datetime.fromisoformat(second)),counts)

    def test_counter_backfill_and_reset_endpoint_are_safe(self):
        n=store.add_lead('Existing','Pat','2125550100')
        with store.connect() as con:
            con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',
                (n,'Michael','Phone: No answer\nOlder recorded call',store.now()))
            con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',
                (n,'Michael','Instagram DM sent',store.now()))
        self.assertEqual(self.client.get('/api/calling/counts').json['total'],1)
        self.assertEqual(self.client.get('/api/calling/counts').json['total'],1)
        self.assertEqual(self.client.post('/api/calling/new-day').status_code,403)
        counts=self.client.post('/api/calling/new-day',headers=self.headers).json
        self.assertEqual(counts['total'],1);self.assertEqual(counts['today'],0)

    def test_call_notes_survive_navigation_reload_and_conflicting_edits(self):
        result=self.upload('Company,Phone\nFirst,2125550100\nSecond,2125550101\n','true').json
        first=calling.items(result['list_id'])[0]
        path=f"/api/calling/leads/{first['id']}/notes"
        response=self.client.post(path,json={'text':'Owner wants a call Friday.','version':0},headers=self.headers)
        self.assertEqual(response.status_code,200)
        # Re-reading the queue uses disk data, not the browser's textarea.
        reread=self.client.get('/api/calling/lists/'+result['list_id']).json['leads']
        self.assertEqual(reread[0]['call_notes'],'Owner wants a call Friday.')
        self.assertEqual(reread[1]['call_notes'],'')
        self.assertEqual(reread[0]['revision'],first['revision'])
        self.assertEqual(calling.call_counts()['total'],0)
        retry=self.client.post(path,json={'text':'Owner wants a call Friday.','version':0},headers=self.headers)
        self.assertEqual(retry.status_code,200)
        conflict=self.client.post(path,json={'text':'Stale overwrite','version':0},headers=self.headers)
        self.assertEqual(conflict.status_code,409)
        self.assertEqual(calling.items(result['list_id'])[0]['call_notes'],'Owner wants a call Friday.')
        self.assertEqual(self.client.post(path,json={'text':'No CSRF','version':1}).status_code,403)

    def test_undated_followup_preserves_history(self):
        result=self.upload('Company,Phone\nFirst,2125550100\n','true').json
        lead=calling.items(result['list_id'])[0]
        path=f"/api/calling/lists/{result['list_id']}/{lead['id']}/outcome"
        payload=dict(revision=lead['revision'],outcome='Follow up',follow_up='',note='')
        payload['note']='Disconnected. Try again tomorrow.'
        self.assertEqual(self.client.post(path,json=payload,headers=self.headers).status_code,200)
        saved=calling.items(result['list_id'])[0]
        self.assertEqual(saved['status'],'Follow-up');self.assertIsNone(saved['follow_up'])
        self.assertIn('Try again tomorrow.',saved['call_notes'])
        self.assertEqual(calling.call_counts()['total'],1)
        self.assertEqual(self.client.post(path,json=payload,headers=self.headers).status_code,409)
        self.assertEqual(self.client.get('/api/booking/jobs').json['jobs'],[])

    def test_undated_followup_without_note_counts_once(self):
        result=self.upload('Company,Phone\nFirst,2125550100\n','true').json
        lead=calling.items(result['list_id'])[0]
        path=f"/api/calling/lists/{result['list_id']}/{lead['id']}/outcome"
        payload=dict(revision=lead['revision'],outcome='Follow up',follow_up='',note='')
        self.assertEqual(self.client.post(path,json=payload,headers=self.headers).status_code,200)
        saved=calling.items(result['list_id'])[0]
        self.assertEqual(saved['status'],'Follow-up')
        self.assertIsNone(saved['follow_up'])
        self.assertEqual(calling.call_counts()['total'],1)
        self.assertEqual(self.client.post(path,json=payload,headers=self.headers).status_code,409)
        self.assertEqual(calling.call_counts()['total'],1)

    def test_follow_up_preserves_notes_and_future_date_without_booking(self):
        result=self.upload('Company,Phone\nFirst,2125550100\n','true').json
        lead=calling.items(result['list_id'])[0]
        calling.save_notes(lead['id'],'Ask for Alex.',0)
        calling.outcome(result['list_id'],lead['id'],lead['revision'],'Follow up','Ask for Alex.','2030-02-01')
        saved=calling.items(result['list_id'])[0]
        self.assertEqual(saved['follow_up'],'2030-02-01');self.assertEqual(saved['call_notes'],'Ask for Alex.')
        self.assertEqual(saved['stage'],'Cold');self.assertEqual(saved['status'],'Follow-up')
        self.assertFalse(saved['call_start_utc'])
        self.assertEqual(self.client.get('/api/booking/jobs').json['jobs'],[])

    def test_previous_call_history_notes_are_visible_in_calling(self):
        result=self.upload('Company,Phone\nFirst,2125550100\n','true').json
        lead=calling.items(result['list_id'])[0]
        calling.outcome(result['list_id'],lead['id'],lead['revision'],'Called','Previously saved note')
        self.assertEqual(calling.items(result['list_id'])[0]['call_notes'],'Previously saved note')

    def test_manual_company_timezone_route_is_removed(self):
        result=self.upload('Company,Phone,Location\nFirst,2125550100,"Albany, NY"\n','true').json
        lead=calling.items(result['list_id'])[0]
        path=f"/api/calling/leads/{lead['id']}/timezone"
        self.assertEqual(self.client.post(path,json={'zone':'America/Chicago'},headers=self.headers).status_code,404)
        saved=calling.items(result['list_id'])[0]
        self.assertEqual(saved['company_timezone'],'America/New_York')
        self.assertEqual(saved['revision'],lead['revision']);self.assertFalse(saved['call_zone'])
        self.assertEqual(calling.call_counts()['total'],0)


if __name__=='__main__':unittest.main()
