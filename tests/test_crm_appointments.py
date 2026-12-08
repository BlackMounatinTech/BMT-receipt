import os
import sys
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import crm_store as store
import crm_appointments as appointments


class AppointmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.old=os.environ.get('BMT_DATA_DIR')
        os.environ['BMT_DATA_DIR']=self.tmp.name
        self.n=store.add_lead('Example contractor','Alex','2505550100','alex@example.com','Website and social media')
        self.update()
        self.sent=[]

    def tearDown(self):
        if self.old is None:os.environ.pop('BMT_DATA_DIR',None)
        else:os.environ['BMT_DATA_DIR']=self.old
        self.tmp.cleanup()

    def row(self):return store.list_leads()[0]

    def update(self,clock='09:30'):
        r=self.row()
        store.update_lead(self.n,r['revision'],company=r['company'],contact=r['contact'],phone=r['phone'],email=r['email'],need=r['need'],
            status='Call booked',call_date='2030-01-02',call_time=clock,call_zone='Eastern',zoom_url='https://example.zoom.us/j/123')

    def sender(self,*args):self.sent.append(args);return {'ok':True}

    def test_time_zones_and_clock_gap(self):
        self.assertEqual(appointments.start_time('2026-11-07','09:00','Eastern'),'2026-11-07T14:00:00+00:00')
        self.assertEqual(appointments.start_time('2026-11-07','06:00','Vancouver'),'2026-11-07T13:00:00+00:00')
        with self.assertRaises(ValueError):appointments.start_time('2027-03-14','02:30','Eastern')

    def test_confirmation_reminder_and_reschedule(self):
        r=self.row();version=r['booking_version']
        message=appointments.preview(r)
        self.assertIn('9:30 AM',message['body']);self.assertIn('Eastern time',message['body']);self.assertIn('https://example.zoom.us/j/123',message['body'])
        self.assertEqual(message['subject'],'Your Zoom call with Black Mountain Technologies')
        self.assertIn('In the meeting, we’re gonna go over how we can generate more qualified leads for your company using targeted advertising.',message['body'])
        self.assertIn('With our contracting company alone, we’ve generated nearly a million dollars in quoted jobs in just the last year using solely targeted advertising.',message['body'])
        self.assertNotIn('Please reply',message['body'])
        appointments.send(self.n,version,sender=self.sender)
        with self.assertRaises(ValueError):appointments.send(self.n,version,sender=self.sender)
        appointments.run_reminders(sender=self.sender,now=datetime(2030,1,1,14,30,tzinfo=timezone.utc))
        appointments.run_reminders(sender=self.sender,now=datetime(2030,1,1,15,30,tzinfo=timezone.utc))
        self.assertEqual(len(self.sent),2);self.assertTrue(self.row()['reminder_sent_at'])
        self.update('10:00');new=self.row()
        self.assertGreater(new['booking_version'],version);self.assertIsNone(new['confirmation_sent_at']);self.assertIsNone(new['reminder_sent_at'])
        with self.assertRaises(store.Conflict):appointments.send(self.n,version,sender=self.sender)

    def test_failure_never_claims_success_or_retries_automatically(self):
        version=self.row()['booking_version']
        with self.assertRaises(ValueError):appointments.send(self.n,version,sender=lambda *args:{'ok':False})
        self.assertIsNone(self.row()['confirmation_sent_at'])
        with self.assertRaises(ValueError):appointments.send(self.n,version,sender=self.sender)
        self.assertEqual(self.sent,[])
        with self.assertRaises(ValueError):appointments.send(self.n,version,sender=self.sender,retry=True)
        appointments.send(self.n,version,sender=self.sender,retry=True,reviewed_sent_mail=True)
        self.assertTrue(self.row()['confirmation_sent_at'])

    def test_delivery_review_never_sends_and_rejects_active_or_stale_versions(self):
        version=self.row()['booking_version']
        with self.assertRaises(ValueError):appointments.send(self.n,version,sender=lambda *a:{'ok':False})
        with self.assertRaises(store.Conflict):appointments.review_delivery(self.n,version-1,'confirmation',True,'Checked exact recipient and meeting in Sent mail.')
        appointments.review_delivery(self.n,version,'confirmation',True,'Checked exact recipient and meeting in Sent mail.')
        self.assertTrue(self.row()['confirmation_sent_at'])
        self.assertEqual(self.sent,[])
        with store.connect() as con:
            con.execute("UPDATE crm_appointment_messages SET state='sending',updated_at=? WHERE lead_id=?",(store.now(),self.n))
        with self.assertRaisesRegex(ValueError,'five minutes'):
            appointments.review_delivery(self.n,version,'confirmation',False,'Checked Sent mail and confirmed it was not delivered.')

    def test_successful_ordinary_retry_finishes_calendar_synced_email_correction(self):
        import crm_booking as booking
        version=self.row()['booking_version']
        with store.connect() as con:
            booking.correction_schema(con)
            con.execute("INSERT INTO crm_booking_corrections VALUES(?,?,?,?,1,'pending',0)",
                        (self.n,version,'old@example.com',self.row()['email']))
        with self.assertRaises(ValueError):appointments.send(self.n,version,sender=lambda *a:{'ok':False})
        with store.connect() as con:
            self.assertEqual(con.execute('SELECT state FROM crm_booking_corrections WHERE lead_id=?',(self.n,)).fetchone()[0],'pending')
        appointments.send(self.n,version,sender=self.sender,retry=True,reviewed_sent_mail=True)
        with store.connect() as con:
            correction=con.execute('SELECT state,busy FROM crm_booking_corrections WHERE lead_id=?',(self.n,)).fetchone()
            self.assertEqual((correction['state'],correction['busy']),('complete',0))
        self.assertEqual(len(self.sent),1)

    def test_overlap_rejected_and_adjacent_calls_allowed(self):
        n=store.add_lead('Second lead',phone='2505550101')
        def book(clock):
            store.update_lead(n,0,company='Second lead',contact='',phone='2505550101',email='',need='',status='Call booked',call_date='2030-01-02',call_time=clock,call_zone='Eastern')
        with self.assertRaises(ValueError):book('09:45')
        book('10:00')

    def test_no_reminder_for_closed_or_short_notice_calls(self):
        r=self.row()
        with store.connect() as con:
            con.execute('UPDATE crm_leads SET confirmation_sent_at=? WHERE id=?',('2030-01-02T13:00:00+00:00',self.n))
        appointments.run_reminders(sender=self.sender,now=datetime(2030,1,2,13,30,tzinfo=timezone.utc))
        self.assertEqual(self.sent,[])
        with store.connect() as con:con.execute("UPDATE crm_leads SET status='Lost' WHERE id=?",(self.n,))
        appointments.run_reminders(sender=self.sender,now=datetime(2030,1,2,13,30,tzinfo=timezone.utc))
        self.assertEqual(self.sent,[])

    def phone_booking(self, minutes_notice):
        start = datetime.fromisoformat(self.row()['call_start_utc'])
        with store.connect() as con:
            con.execute("""UPDATE crm_leads SET booking_mode='phone',booking_phone='(214) 555-0135',
                zoom_url='',confirmation_sent_at=? WHERE id=?""",
                ((start - timedelta(minutes=minutes_notice)).isoformat(), self.n))
        return start

    def test_phone_reminder_uses_the_call_window_and_sends_once(self):
        start = self.phone_booking(24 * 60)
        for minutes in (91, 89, 76):
            appointments.run_reminders(sender=self.sender, now=start-timedelta(minutes=minutes))
        self.assertEqual(self.sent, [])
        for minutes in (75, 74, 60, 30):
            appointments.run_reminders(sender=self.sender, now=start-timedelta(minutes=minutes))
        self.assertEqual(len(self.sent), 1)
        self.assertIn('9:30 AM', self.sent[0][2])
        self.assertNotIn('Zoom', self.sent[0][2])

    def test_selected_zoom_uses_the_same_ad_examples_and_the_zoom_instructions(self):
        zoom = {**self.row(), 'booking_mode':'zoom', 'booking_ad_preview':1,
                'booking_project':'covered patios', 'booking_area':'Plano', 'phone':''}
        phone = {**zoom, 'booking_mode':'phone', 'booking_phone':'2145550110'}
        link = zoom['zoom_url']
        for kind in ('confirmation','reminder'):
            parent = appointments.preview(phone,kind,for_delivery=True)
            message = appointments.preview(zoom,kind,for_delivery=True)
            self.assertIn(link, message['body'])
            self.assertIn(f'href="{link}"', message['html'])
            self.assertIn('9:30 AM', message['body'])
            self.assertNotIn('I’ll call you at', message['body'])
            self.assertEqual(message['inline_images'], parent['inline_images'])
            self.assertEqual(message['body'].split('take you straight to Zoom.\n\n',1)[1],
                             parent['body'].split('\n\n',2)[2])
        with self.assertRaisesRegex(ValueError,'Zoom link'):
            appointments.preview({**zoom, 'zoom_url':''})

    def test_new_zoom_reminder_uses_the_selected_booking_window(self):
        start = datetime.fromisoformat(self.row()['call_start_utc'])
        with store.connect() as con:
            con.execute('UPDATE crm_leads SET booking_ad_preview=1,confirmation_sent_at=? WHERE id=?',
                        ((start-timedelta(days=2)).isoformat(), self.n))
        appointments.run_reminders(sender=self.sender, now=start-timedelta(days=1))
        self.assertEqual(self.sent, [])
        for minutes in (75, 73):
            appointments.run_reminders(sender=self.sender, now=start-timedelta(minutes=minutes))
        self.assertEqual(len(self.sent), 1)
        self.assertIn(self.row()['zoom_url'], self.sent[0][2])

    def test_phone_short_notice_and_worker_recovery(self):
        start = self.phone_booking(45)
        appointments.run_reminders(sender=self.sender, now=start-timedelta(minutes=44))
        self.assertEqual(self.sent, [])
        self.phone_booking(2 * 24 * 60)
        appointments.run_reminders(sender=self.sender, now=start-timedelta(minutes=58))
        self.assertEqual(self.sent, [])
        self.phone_booking(78)
        appointments.run_reminders(sender=self.sender, now=start-timedelta(minutes=75))
        self.assertEqual(self.sent, [])
        appointments.run_reminders(sender=self.sender, now=start-timedelta(minutes=65))
        self.assertEqual(len(self.sent), 1)

    def test_phone_confirmation_dispatches_the_rich_email(self):
        self.phone_booking(24 * 60)
        with patch('tools.email_sender.send_email', return_value={'ok':True}) as mail:
            appointments.send(self.n,self.row()['booking_version'])
        args, options = mail.call_args
        self.assertEqual(args[0], 'alex@example.com')
        self.assertIn('9:30 AM', args[2])
        self.assertNotIn('Zoom', args[2])
        self.assertIn('blackmountaintech.ca', options['body_html'])
        self.assertTrue(options['inline_images'])

if __name__=='__main__':unittest.main()
