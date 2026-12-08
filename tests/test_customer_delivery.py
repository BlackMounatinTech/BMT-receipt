"""Customer history and delivery records share confirmed facts without losing answers."""
import io,json,os,sqlite3,tempfile,unittest
from contextlib import contextmanager
from unittest.mock import patch
from werkzeug.datastructures import FileStorage
import crm_store as store,crm_customers as customers,crm_sales_close as close,crm_onboarding as onboarding


class Provider:
    def __init__(self):self.free_calls=0;self.zooms=0;self.calendars=0;self.fail_calendar=False;self.busy=False
    def free(self,details):
        self.free_calls+=1
        if self.busy:raise ValueError('Host is now busy')
    def zoom(self,details):self.zooms+=1;return 'fixture-zoom','https://zoom.us/j/fixture'
    def calendar(self,details,identity,url):
        self.calendars+=1
        if self.fail_calendar:raise ValueError('Calendar unavailable')
        return 'fixture-event','https://calendar.google.com/fixture'


class CustomerDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name});self.env.start()
        self.lid=store.add_lead('Delivery fixture',contact='Pat',phone='6025550100',email='pat@example.com',location='Phoenix, AZ')
        with store.connect() as con:con.execute("UPDATE crm_leads SET status='Call booked',call_start_utc='2030-01-01T15:00:00+00:00',call_date='2030-01-01',call_time='08:00',call_zone='Arizona' WHERE id=?",(self.lid,))
    def tearDown(self):self.env.stop();self.tmp.cleanup()
    def pay(self):
        record=close.save(self.lid,dict(revision=0,data=dict(email='pat@example.com',payment_plan='50% deposit',payment_reference='fixture-reference',host_id='michael',date='2030-01-02',time='10:00',zone='Arizona')))
        return close.confirm_payment(self.lid,dict(revision=record['revision'],payment_received=True))
    def save_profile(self,data):
        return customers.save(self.lid,dict(revision=customers.read(self.lid)['revision'],data=data))

    def test_results_preserve_periods_and_same_period_corrections(self):
        self.pay()
        january=dict(results_from='2029-01-01',results_to='2029-01-31',qualified_leads='6',job_revenue='12000')
        february=dict(results_from='2029-02-01',results_to='2029-02-28',qualified_leads='9',job_revenue='18000')
        self.save_profile(january);self.save_profile(february)
        record=self.save_profile(dict(february,qualified_leads='10'))
        self.assertEqual([r['data']['qualified_leads'] for r in record['results_history']],['10','9','6'])
        self.assertEqual(record['data']['payment_reference'],'fixture-reference')
        self.save_profile({'notes':'No results changed'})
        self.assertEqual(len(customers.read(self.lid)['results_history']),3)
        with self.assertRaises(ValueError):self.save_profile({'results_to':'2028-01-01'})
        self.assertEqual(len(customers.read(self.lid)['results_history']),3)

    def test_first_edit_archives_legacy_profile_results(self):
        self.pay();legacy=dict(results_from='2028-01-01',results_to='2028-01-31',qualified_leads='4')
        with store.connect() as con:con.execute('UPDATE crm_customer_profiles SET data=?,revision=4 WHERE lead_id=?',(json.dumps(legacy),self.lid))
        self.assertTrue(customers.read(self.lid)['results_history'][0]['legacy'])
        record=self.save_profile(dict(results_from='2028-02-01',results_to='2028-02-29',qualified_leads='7'))
        self.assertEqual([r['data']['qualified_leads'] for r in record['results_history']],['7','4'])

    def test_signed_upload_archives_legacy_results_with_original_timestamp(self):
        self.pay();stamp='2028-02-01T12:00:00+00:00'
        with store.connect() as con:con.execute('UPDATE crm_customer_profiles SET data=?,updated_at=? WHERE lead_id=?',(json.dumps({'qualified_leads':'4'}),stamp,self.lid))
        record=customers.attach(self.lid,'Signed contract',FileStorage(stream=io.BytesIO(b'%PDF-1.4 signed'),filename='signed.pdf'))
        self.assertEqual(record['results_history'][0]['created_at'],stamp);self.assertNotIn('legacy',record['results_history'][0])

    def test_signed_contract_is_explicit_shared_and_used_by_close(self):
        self.pay()
        customers.attach(self.lid,'Contract',FileStorage(stream=io.BytesIO(b'%PDF-1.4 unsigned'),filename='unsigned.pdf'))
        self.assertEqual(close.read(self.lid)['contract_status'],'Awaiting signature')
        signed=b'%PDF-1.4 explicitly signed fixture'
        profile=customers.attach(self.lid,'Signed contract',FileStorage(stream=io.BytesIO(signed),filename='signed.pdf'))
        self.assertEqual(profile['contract_status'],'Signed')
        self.assertEqual(close.read(self.lid)['contract_status'],'Signed')
        self.assertTrue(next(d for d in close.read(self.lid)['documents'] if d['kind']=='Contract')['signed'])
        self.assertEqual(close.document(self.lid,'Contract')['body'],signed)
        worksheet=onboarding.read(self.lid)
        self.assertEqual(worksheet['data']['contract'],'Yes');self.assertEqual(worksheet['system_fields']['contract'],'Yes')

    def test_confirmed_metadata_is_projected_readonly_without_losing_answers(self):
        self.pay()
        onboarding.save(self.lid,dict(revision=0,data=dict(project='Intentional patios',budget='2750',onboarding_date='2032-01-01')))
        close.book(self.lid,dict(revision=close.read(self.lid)['revision']),provider=Provider())
        record=onboarding.read(self.lid)
        self.assertEqual(record['data']['payment'],'$1,500 USD deposit received')
        self.assertEqual(record['data']['onboarding_date'],'2030-01-02')
        self.assertEqual(record['data']['onboarding_time'],'10:00')
        self.assertEqual(record['data']['onboarding_zone'],'Arizona')
        self.assertEqual(record['data']['onboarding_zoom'],'https://zoom.us/j/fixture')
        saved=onboarding.save(self.lid,dict(revision=record['revision'],data=dict(onboarding_date='2039-01-01',payment='Not received')))
        self.assertEqual(saved['data']['onboarding_date'],'2030-01-02');self.assertEqual(saved['data']['project'],'Intentional patios');self.assertEqual(saved['data']['budget'],'2750')
        with store.connect() as con:stored=json.loads(con.execute('SELECT data FROM crm_onboarding WHERE lead_id=?',(self.lid,)).fetchone()[0])
        self.assertEqual(stored['onboarding_date'],'2032-01-01')

    def test_explicit_signed_status_does_not_request_another_signature(self):
        self.pay();self.save_profile({'contract_status':'Signed'})
        close.book(self.lid,dict(revision=close.read(self.lid)['revision']),provider=Provider())
        close.upload(self.lid,'Receipt',FileStorage(stream=io.BytesIO(b'%PDF-1.4 receipt'),filename='receipt.pdf'))
        message=close.preview(self.lid,'package')
        self.assertIn('recorded as signed',message['body']);self.assertNotIn('Please complete and sign',message['body'])

    def test_shared_signed_image_download_keeps_its_mime_type(self):
        import crm_web
        from PIL import Image
        self.pay();body=io.BytesIO();Image.new('RGB',(20,20),'white').save(body,'PNG')
        customers.attach(self.lid,'Signed contract',FileStorage(stream=io.BytesIO(body.getvalue()),filename='signed.png'))
        response=crm_web.app.test_client().get(f'/api/leads/{self.lid}/sales-close/document/Contract')
        self.assertEqual(response.status_code,200);self.assertEqual(response.mimetype,'image/png');self.assertEqual(response.data,body.getvalue())

    def test_package_sends_only_attachment_bytes_approved_before_concurrent_upload(self):
        self.pay();close.book(self.lid,dict(revision=close.read(self.lid)['revision']),provider=Provider())
        close.upload(self.lid,'Receipt',FileStorage(stream=io.BytesIO(b'%PDF-1.4 receipt'),filename='receipt.pdf'))
        approved=b'%PDF-1.4 approved signed A';replacement=b'%PDF-1.4 newer signed B'
        customers.attach(self.lid,'Signed contract',FileStorage(stream=io.BytesIO(approved),filename='signed-A.pdf'))
        message=close.preview(self.lid,'package');original=tempfile.TemporaryDirectory;sent=[]
        @contextmanager
        def after_claim(*args,**kwargs):
            # Sending has been claimed, but the SMTP call has not begun.
            customers.attach(self.lid,'Signed contract',FileStorage(stream=io.BytesIO(replacement),filename='signed-B.pdf'))
            with original(*args,**kwargs) as folder:yield folder
        def sender(to,subject,body,attachments):sent.extend(path.read_bytes() for path in attachments);return {'ok':True}
        with patch.object(close.tempfile,'TemporaryDirectory',side_effect=after_claim):close.send(self.lid,'package',{'digest':message['digest']},sender=sender)
        self.assertIn(approved,sent);self.assertNotIn(replacement,sent)
        self.assertEqual(close.document(self.lid,'Contract')['body'],replacement)

    def test_booking_rechecks_revision_after_initial_read(self):
        self.pay();original=close.read;provider=Provider()
        def racing_read(lid):
            result=original(lid)
            with store.connect() as con:con.execute('UPDATE crm_sales_close SET revision=revision+1 WHERE lead_id=?',(lid,))
            return result
        revision=original(self.lid)['revision']
        with patch.object(close,'read',side_effect=racing_read),self.assertRaises(store.Conflict):close.book(self.lid,dict(revision=revision),provider=provider)
        self.assertEqual(provider.zooms,0)
        with store.connect() as con:self.assertEqual(con.execute('SELECT COUNT(*) FROM crm_sales_onboarding_jobs').fetchone()[0],0)

    def test_calendar_retry_rechecks_availability_and_reuses_zoom(self):
        self.pay();provider=Provider();provider.fail_calendar=True
        close.book(self.lid,dict(revision=close.read(self.lid)['revision']),provider=provider)
        provider.fail_calendar=False;provider.busy=True
        result=close.book(self.lid,dict(revision=close.read(self.lid)['revision']),provider=provider)
        self.assertEqual(result['meeting']['state'],'failed');self.assertEqual(provider.free_calls,2);self.assertEqual(provider.zooms,1);self.assertEqual(provider.calendars,1)
        provider.busy=False;result=close.book(self.lid,dict(revision=close.read(self.lid)['revision']),provider=provider)
        self.assertEqual(result['meeting']['state'],'complete');self.assertEqual(provider.zooms,1);self.assertEqual(provider.calendars,2)

    def test_only_unused_failed_onboarding_draft_can_be_released(self):
        self.pay();provider=Provider();provider.busy=True
        failed=close.book(self.lid,dict(revision=close.read(self.lid)['revision']),provider=provider)
        self.assertTrue(failed['meeting']['can_abandon']);old_id=failed['meeting']['id']
        profile=customers.read(self.lid)['data'].copy()
        with self.assertRaises(store.Conflict):close.abandon_booking(self.lid,dict(revision=failed['revision']-1))
        released=close.abandon_booking(self.lid,dict(revision=failed['revision'],job_id=old_id))
        self.assertEqual(released['meeting']['state'],'abandoned');self.assertEqual(customers.read(self.lid)['data'],profile)
        updated=close.save(self.lid,dict(revision=released['revision'],data={'date':'2030-01-03'}))
        provider.busy=False;booked=close.book(self.lid,dict(revision=updated['revision']),provider=provider)
        self.assertEqual(booked['meeting']['state'],'complete');self.assertNotEqual(booked['meeting']['id'],old_id)
        with store.connect() as con:
            archived=con.execute('SELECT * FROM crm_sales_onboarding_history WHERE job_id=?',(old_id,)).fetchone()
            self.assertEqual(archived['state'],'abandoned');self.assertIn('2030-01-02',archived['payload'])

    def test_onboarding_draft_with_zoom_cannot_be_released(self):
        self.pay();provider=Provider();provider.fail_calendar=True
        failed=close.book(self.lid,dict(revision=close.read(self.lid)['revision']),provider=provider)
        self.assertFalse(failed['meeting']['can_abandon'])
        with self.assertRaises(ValueError):close.abandon_booking(self.lid,dict(revision=failed['revision']))
        self.assertEqual(close.read(self.lid)['meeting']['zoom_url'],'https://zoom.us/j/fixture')

    def test_release_unused_draft_api_requires_csrf_and_current_revision(self):
        import crm_web
        self.pay();provider=Provider();provider.busy=True
        failed=close.book(self.lid,dict(revision=close.read(self.lid)['revision']),provider=provider)
        client=crm_web.app.test_client();client.get('/')
        with client.session_transaction() as session:headers={'X-CSRF-Token':session['csrf']}
        path=f'/api/leads/{self.lid}/sales-close/abandon-booking';payload=dict(revision=failed['revision'],job_id=failed['meeting']['id'])
        self.assertEqual(client.post(path,json=payload).status_code,403)
        self.assertEqual(client.post(path,json=dict(payload,revision=payload['revision']-1),headers=headers).status_code,409)
        response=client.post(path,json=payload,headers=headers)
        self.assertEqual(response.status_code,200);self.assertEqual(response.json['meeting']['state'],'abandoned')

    def test_zoom_persistence_failure_requires_review_before_retry(self):
        self.pay();provider=Provider();original=store.connect;failed=[False]
        class Connection:
            def __init__(self,con):self.con=con
            def __getattr__(self,name):return getattr(self.con,name)
            def execute(self,sql,*args):
                if 'UPDATE crm_sales_onboarding_jobs SET zoom_id=' in sql and not failed[0]:failed[0]=True;raise sqlite3.OperationalError('Fixture interrupted write')
                return self.con.execute(sql,*args)
        @contextmanager
        def connection():
            with original() as con:yield Connection(con)
        with patch.object(store,'connect',connection):result=close.book(self.lid,dict(revision=close.read(self.lid)['revision']),provider=provider)
        self.assertEqual(result['meeting']['state'],'review')
        with self.assertRaises(ValueError):close.book(self.lid,dict(revision=close.read(self.lid)['revision']),provider=provider)
        self.assertEqual(provider.zooms,1)


if __name__=='__main__':unittest.main()
