import os
import tempfile
import unittest
from contextlib import contextmanager
from unittest.mock import patch

import crm_booking as booking
import crm_calling as calling
import crm_store as store
import crm_web


class ProspectFollowupCompleteTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name});self.env.start()
        self.client=crm_web.app.test_client();self.client.get('/')
        with self.client.session_transaction() as session:self.headers={'X-CSRF-Token':session['csrf']}
        self.n=store.add_lead('Excavation fixture','Owner','2505550100','owner@example.test',stage='Prospect')
        lead=store.get_lead(self.n)
        store.update_lead(self.n,lead['revision'],company=lead['company'],contact=lead['contact'],phone=lead['phone'],
            email=lead['email'],need='Excavation advertising',status='Follow-up',follow_up='2000-01-01',
            note='Owner is preparing for a storm; call back in a few weeks.',author='Michael',prospect_tier=1)

    def tearDown(self):
        self.env.stop();self.tmp.cleanup()

    def lead(self):return store.get_lead(self.n)

    def complete(self, **changes):
        payload={'revision':self.lead()['revision']};payload.update(changes)
        return self.client.post(f'/api/leads/{self.n}/followup-complete',json=payload,headers=self.headers)

    def returned_meeting(self):
        lead=self.lead();url='https://us05web.zoom.us/j/123456789?pwd=existing'
        store.update_lead(self.n,lead['revision'],company=lead['company'],contact=lead['contact'],phone=lead['phone'],
            email=lead['email'],need=lead['need'],status='Call booked',call_date='2030-12-03',call_time='08:00',call_zone='Mountain',zoom_url=url)
        with store.connect() as con:
            booking.schema(con)
            con.execute("INSERT INTO crm_booking_jobs(id,lead_id,payload,state,zoom_url,event_id,updated_at) VALUES(?,?,?,'complete',?,?,?)",('complete-job',self.n,'{}',url,'existing-event',store.now()))
        lead=self.lead();store.meeting_followup(self.n,lead['revision'],'reschedule_pending',1,'2000-01-01')
        lead=self.lead()
        response=self.client.patch(f'/api/leads/{self.n}',json={**lead,'note':'Owner said to reconnect after storm preparation.','author':'Michael'},headers=self.headers)
        self.assertEqual(response.status_code,200,response.get_json())

    def test_list_returns_latest_note_author_date_and_deterministic_same_second_order(self):
        other=store.add_lead('No profile notes',phone='2505550101')
        stamp='2030-01-01T12:00:00+00:00'
        with store.connect() as con:
            con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',(self.n,'Closer','Earlier note',stamp))
            latest=con.execute('INSERT INTO crm_notes(lead_id,author,text,created_at) VALUES(?,?,?,?)',(self.n,'Michael','Latest owner note',stamp)).lastrowid
        leads={lead['id']:lead for lead in self.client.get('/api/leads').json['leads']}
        self.assertEqual(leads[self.n]['latest_note'],{'id':latest,'text':'Latest owner note','author':'Michael','created_at':stamp})
        self.assertIsNone(leads[other]['latest_note'])
        self.assertEqual(leads[self.n]['latest_note']['id'],store.notes_for(self.n)[0]['id'])

    def test_latest_note_is_fetched_in_one_query_and_patch_returns_saved_note_immediately(self):
        for i in range(12):store.add_lead('Other '+str(i),phone='2505550101')
        original=store.connect;statements=[]
        @contextmanager
        def traced():
            with original() as con:
                con.set_trace_callback(statements.append)
                yield con
        with patch.object(store,'connect',traced):self.assertEqual(len(store.list_leads()),13)
        self.assertEqual(sum(sql.lstrip().upper().startswith('SELECT ') for sql in statements),1)
        response=self.client.patch(f'/api/leads/{self.n}',json={**self.lead(),'note':'Freshly saved next step','author':'Michael'},headers=self.headers)
        self.assertEqual(response.status_code,200,response.get_json())
        saved=response.json['lead']
        self.assertEqual(saved['latest_note']['text'],'Freshly saved next step');self.assertEqual(saved['latest_note']['author'],'Michael')
        self.assertEqual(saved,self.lead())
        self.assertEqual(next(row for row in self.client.get('/api/leads').json['leads'] if row['id']==self.n)['latest_note'],saved['latest_note'])

    def test_completion_clears_due_and_undated_followup_without_overwriting_real_note(self):
        for day in ('2000-01-01',None):
            with self.subTest(follow_up=day):
                with store.connect() as con:con.execute("UPDATE crm_leads SET status='Follow-up',follow_up=? WHERE id=?",(day,self.n))
                before=self.lead();notes=store.notes_for(self.n);counts=calling.call_counts()
                with patch.object(booking.requests,'request') as network,patch('tools.email_sender.send_email') as sender,patch.object(store,'now',return_value='2030-01-02T12:30:00+00:00'):
                    result=self.complete()
                    network.assert_not_called();sender.assert_not_called()
                self.assertEqual(result.status_code,200,result.get_json());after=result.json['lead']
                self.assertEqual((after['stage'],after['status'],after['prospect_tier'],after['follow_up']),('Prospect','Contacted',1,None))
                self.assertEqual(after['revision'],before['revision']+1)
                self.assertEqual(after['follow_up_completed_at'],'2030-01-02T12:30:00+00:00')
                self.assertEqual(after['latest_note'],before['latest_note']);self.assertEqual(store.notes_for(self.n),notes)
                self.assertEqual(calling.call_counts(),counts)
                self.assertEqual(self.lead(),after)
                for key in ('contact_method','last_contacted_at','need','phone','email'):
                    self.assertEqual(after[key],before[key],key)

    def test_completion_retains_existing_non_followup_status(self):
        with store.connect() as con:con.execute("UPDATE crm_leads SET status='New' WHERE id=?",(self.n,))
        response=self.complete();self.assertEqual(response.status_code,200,response.get_json())
        self.assertEqual(response.json['lead']['status'],'New');self.assertIsNone(response.json['lead']['follow_up'])

    def test_returned_booking_keeps_meeting_history_link_and_saved_note(self):
        self.returned_meeting();before=self.lead();job=booking.get_job('complete-job')
        result=self.complete();self.assertEqual(result.status_code,200,result.get_json());after=result.json['lead']
        for key in ('stage','prospect_tier','meeting_followup_reason','call_date','call_time','call_zone','call_start_utc','zoom_url','booked_at','booking_version','confirmation_sent_at','confirmed_at','reminder_sent_at','latest_note'):
            self.assertEqual(after[key],before[key],key)
        self.assertEqual(after['status'],'Contacted');self.assertIsNone(after['follow_up'])
        self.assertEqual(booking.get_job('complete-job'),job)

    def test_pending_or_busy_booking_operations_block_completion_without_changes(self):
        self.returned_meeting()
        for state,busy in (('creating',0),('complete',1)):
            with self.subTest(state=state,busy=busy):
                with store.connect() as con:con.execute('UPDATE crm_booking_jobs SET state=?,busy=? WHERE id=?',(state,busy,'complete-job'))
                before=self.lead();response=self.complete()
                self.assertEqual(response.status_code,400,response.get_json());self.assertEqual(self.lead(),before)
        with store.connect() as con:
            con.execute("UPDATE crm_booking_jobs SET state='complete',busy=0 WHERE id='complete-job'")
            booking.correction_schema(con)
            con.execute("INSERT INTO crm_booking_corrections(lead_id,version,old_email,email,state) VALUES(?,?,?,?, 'pending')",(self.n,1,'owner@example.test','new@example.test'))
        before=self.lead();response=self.complete()
        self.assertEqual(response.status_code,400,response.get_json());self.assertEqual(self.lead(),before)
        with store.connect() as con:
            con.execute("UPDATE crm_booking_corrections SET state='complete' WHERE lead_id=?",(self.n,))
            booking.reschedule_schema(con)
            con.execute("INSERT INTO crm_booking_reschedules(lead_id,job_id,revision,target,state,updated_at) VALUES(?,?,?,?, 'pending',?)",(self.n,'complete-job',before['revision'],'{}',store.now()))
        response=self.complete()
        self.assertEqual(response.status_code,400,response.get_json());self.assertEqual(self.lead(),before)

    def test_completion_rejects_stale_invalid_or_out_of_pipeline_requests(self):
        before=self.lead()
        for revision,code in ((999,409),(True,400),('1',400),(None,400)):
            response=self.complete(revision=revision)
            self.assertEqual(response.status_code,code,response.get_json());self.assertEqual(self.lead(),before)
        for stage,status,is_test in (('Cold','Follow-up',0),('Outreach','Follow-up',0),('Archived','Follow-up',0),('Prospect','Won',0),('Prospect','Lost',0),('Prospect','Call booked',0),('Prospect','Follow-up',1)):
            with self.subTest(stage=stage,status=status,is_test=is_test):
                with store.connect() as con:con.execute('UPDATE crm_leads SET stage=?,status=?,is_test=? WHERE id=?',(stage,status,is_test,self.n))
                before=self.lead();response=self.complete()
                self.assertEqual(response.status_code,400,response.get_json());self.assertEqual(self.lead(),before)
        self.assertEqual(self.client.post(f'/api/leads/{self.n}/followup-complete',json={'revision':before['revision']}).status_code,403)
        self.assertEqual(self.client.post('/api/leads/99999/followup-complete',json={'revision':0},headers=self.headers).status_code,404)


if __name__=='__main__':unittest.main()
