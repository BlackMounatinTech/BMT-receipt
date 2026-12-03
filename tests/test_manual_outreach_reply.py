import json
import os
import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from unittest.mock import patch

import crm_calling as calling
import crm_outreach_inbox as inbox
import crm_outreach_system as machine
import crm_store as store
import crm_web


class ManualOutreachReplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name});self.env.start()
        self.client=crm_web.app.test_client();self.client.get('/')
        with self.client.session_transaction() as session:self.headers={'X-CSRF-Token':session['csrf']}
        self.now=datetime.now(timezone.utc).replace(microsecond=0)
        self.source='https://www.instagram.com/direct/t/17848750572248782/'
        self.n=store.add_lead('Excavation conversation','Austin','4175550100',stage='Outreach',
            contact_method='Instagram DM',contact_account='mickeymackrell',last_contacted_at=(self.now-timedelta(days=1)).isoformat())
        self.pid='inbox:'+str(self.n)
        with store.connect() as con:
            machine.schema(con);inbox.schema(con)
            con.execute('''INSERT INTO crm_ai_prospects(id,identity,lead_id,company,location,trade,channel,
                profile_url,website,phone,email,ad_url,issue,improvement,scale_evidence,evidence,
                checked_at,message,state,created_at,sent_at,source_type)
                VALUES(?,?,?,'Excavation conversation','Missouri','Excavation','Instagram',?,'https://example.test',
                '4175550100','','','','','','',?,'Original advertising introduction','sent',?,?,'existing_conversation')''',
                (self.pid,self.pid,self.n,self.source,self.now.isoformat(),self.now.isoformat(),(self.now-timedelta(days=1)).isoformat()))
        self.incoming=self.add_inbound('I may need advertising later; I can choose my jobs now.','first-inbound',self.now-timedelta(minutes=2))
        self.payload=dict(reply_to=self.incoming,text='Appreciate the reply, Austin. Happy to leave it there for now. Feel free to reach out when you want to build the pipeline.',
            sent_at=(self.now-timedelta(minutes=1)).isoformat(),source_url=self.source,
            proof='Native Instagram thread showed the exact outgoing text from mickeymackrell; Sending disappeared and outgoing message actions were visible.',
            external_key='instagram:thread-17848750572248782:outgoing-1')

    def tearDown(self):self.env.stop();self.tmp.cleanup()

    def add_inbound(self,text,key,when,classification='Other'):
        with store.connect() as con,patch.object(machine,'stamp',return_value=when.isoformat()):
            row=con.execute('SELECT * FROM crm_ai_prospects WHERE id=?',(self.pid,)).fetchone()
            return machine.intelligence.inbound(con,dict(text=text,classification=classification,source_url=self.source,external_key=key),row)['id']

    def post(self,payload=None,lead_id=None,headers=None):
        return self.client.post(f'/api/outreach-inbox/{self.n if lead_id is None else lead_id}/manual-reply',json=self.payload if payload is None else payload,headers=self.headers if headers is None else headers)

    def conversation(self):return self.client.get(f'/api/outreach-inbox/{self.n}').json['conversation']

    def state(self):
        with store.connect() as con:
            return {table:[dict(r) for r in con.execute('SELECT * FROM '+table+' ORDER BY rowid')] for table in
                ('crm_leads','crm_notes','crm_ai_messages','crm_ai_config','crm_ai_runs','crm_call_events','crm_outreach_events','crm_outreach_read')}

    def test_confirmed_manual_reply_logs_once_and_clears_answered_and_unread_without_sending(self):
        before=self.state();self.assertEqual(self.conversation()['conversation_state'],'Needs reply')
        with patch.object(machine,'live_run',side_effect=AssertionError('Manual logging must not need a run')),patch('tools.email_sender.send_email') as email:
            response=self.post();email.assert_not_called()
        self.assertEqual(response.status_code,200,response.get_json());self.assertFalse(response.json['duplicate'])
        after=self.state();out=next(row for row in after['crm_ai_messages'] if row['id']==response.json['message_id'])
        self.assertEqual((out['direction'],out['classification'],out['state'],out['reply_to']),('outbound','Reply','sent',self.incoming))
        self.assertEqual(out['text'],self.payload['text']);self.assertEqual(out['observed_at'],self.payload['sent_at']);self.assertEqual(out['external_key'],self.payload['external_key']);self.assertEqual(out['run_id'],'')
        self.assertEqual(next(row for row in after['crm_ai_messages'] if row['id']==self.incoming)['state'],'answered')
        for table in ('crm_ai_config','crm_ai_runs','crm_call_events','crm_outreach_events'):self.assertEqual(after[table],before[table],table)
        old=before['crm_leads'][0];lead=after['crm_leads'][0]
        for key in ('stage','status','prospect_tier','booked_at','booking_version','zoom_url','call_date','call_time'):self.assertEqual(lead[key],old[key],key)
        self.assertEqual(lead['revision'],old['revision']+1);self.assertEqual(lead['last_contacted_at'],self.payload['sent_at'])
        self.assertEqual(lead['contact_method'],'Instagram DM');self.assertEqual(lead['contact_account'],'mickeymackrell')
        self.assertEqual(after['crm_notes'][-1]['author'],'Michael');self.assertIn(self.payload['text'],after['crm_notes'][-1]['text']);self.assertIn(self.payload['proof'],after['crm_notes'][-1]['text'])
        conversation=self.conversation();self.assertEqual(conversation['conversation_state'],'Waiting on them');self.assertFalse(conversation['new_reply']);self.assertEqual(conversation['last_message']['id'],out['id'])

    def test_duplicate_same_inbound_and_text_never_adds_notes_or_changes_newer_messages(self):
        first=self.post();self.assertEqual(first.status_code,200,first.get_json())
        later=self.add_inbound('Actually, which projects would you advertise?','later',self.now)
        before=self.state()
        for key in (self.payload['external_key'],'another-client-key-for-the-same-send'):
            response=self.post({**self.payload,'external_key':key})
            self.assertEqual(response.status_code,200,response.get_json());self.assertTrue(response.json['duplicate']);self.assertEqual(response.json['message_id'],first.json['message_id']);self.assertEqual(self.state(),before)
        self.assertEqual(self.conversation()['conversation_state'],'Needs reply');self.assertTrue(self.conversation()['new_reply'])
        self.assertEqual(next(row for row in self.state()['crm_ai_messages'] if row['id']==later)['state'],'received')

    def test_later_inbound_is_not_answered_or_marked_read_when_logging_an_earlier_send(self):
        later=self.add_inbound('I have another question about the campaign.','later-before-log',self.now)
        response=self.post();self.assertEqual(response.status_code,200,response.get_json())
        state=self.state();self.assertEqual(next(row for row in state['crm_ai_messages'] if row['id']==later)['state'],'received')
        conversation=self.conversation();self.assertEqual(conversation['conversation_state'],'Needs reply');self.assertTrue(conversation['new_reply'])
        self.assertEqual(conversation['last_message']['id'],later)

    def test_conflicting_text_or_reused_key_and_already_handled_inbound_are_rejected(self):
        self.assertEqual(self.post().status_code,200)
        response=self.post({**self.payload,'text':'A different message must not replace the confirmed send.'})
        self.assertEqual(response.status_code,409,response.get_json())
        later=self.add_inbound('Can we discuss concrete jobs?','second-inbound',self.now-timedelta(seconds=30))
        before=self.state()
        response=self.post({**self.payload,'reply_to':later,'sent_at':(self.now-timedelta(seconds=10)).isoformat()})
        self.assertEqual(response.status_code,409,response.get_json());self.assertEqual(self.state(),before)
        with store.connect() as con:con.execute("UPDATE crm_ai_messages SET state='ignored' WHERE id=?",(later,))
        before=self.state()
        response=self.post({**self.payload,'reply_to':later,'external_key':'new-outgoing-key','sent_at':self.now.isoformat()})
        self.assertEqual(response.status_code,409,response.get_json());self.assertEqual(self.state(),before)

    def test_wrong_lead_missing_inbound_or_outbound_as_reply_target_is_rejected(self):
        other=store.add_lead('Different business',phone='4175550101',stage='Outreach')
        before=self.state();response=self.post(lead_id=other)
        self.assertEqual(response.status_code,400,response.get_json());self.assertEqual(self.state(),before)
        response=self.post({**self.payload,'reply_to':'not-a-real-inbound'})
        self.assertEqual(response.status_code,400,response.get_json());self.assertEqual(self.state(),before)
        out=self.post().json['message_id'];before=self.state()
        response=self.post({**self.payload,'reply_to':out,'external_key':'different-key'})
        self.assertEqual(response.status_code,400,response.get_json());self.assertEqual(self.state(),before)

    def test_invalid_time_url_text_or_proof_cannot_partially_update_history(self):
        before=self.state()
        invalid=[{'sent_at':'2026-12-03T11:52:00'},{'sent_at':None},{'sent_at':(self.now+timedelta(days=1)).isoformat()},
            {'sent_at':(self.now-timedelta(days=2)).isoformat()},{'source_url':'https://example.test/thread'},
            {'source_url':'https://www.facebook.com/messages/t/123/'},{'source_url':'https://www.instagram.com/direct/t/different/'},
            {'source_url':'http://www.instagram.com/direct/t/17848750572248782/'},{'text':''},{'text':None},
            {'proof':'sent'},{'external_key':''}]
        for changed in invalid:
            with self.subTest(changed=changed):
                response=self.post({**self.payload,**changed});self.assertEqual(response.status_code,400,response.get_json());self.assertEqual(self.state(),before)

    def test_stopped_opted_out_or_closed_conversations_are_not_changed(self):
        for field,value in (('state','stopped'),('conversation_stage','Not interested'),('conversation_stage','Closed')):
            with self.subTest(field=field,value=value):
                with store.connect() as con:con.execute('UPDATE crm_ai_prospects SET '+field+'=? WHERE id=?',(value,self.pid))
                before=self.state();response=self.post();self.assertEqual(response.status_code,400,response.get_json());self.assertEqual(self.state(),before)
                with store.connect() as con:con.execute("UPDATE crm_ai_prospects SET state='sent',conversation_stage='Engaged' WHERE id=?",(self.pid,))
        self.add_inbound('Stop contacting us.','opt-out',self.now,classification='Not interested')
        before=self.state();response=self.post();self.assertEqual(response.status_code,400,response.get_json());self.assertEqual(self.state(),before)

    def test_newer_contact_metadata_is_not_backdated_and_uncertain_reply_blocks_new_record(self):
        with store.connect() as con:con.execute('UPDATE crm_leads SET last_contacted_at=?,contact_method=? WHERE id=?',(self.now.isoformat(),'Phone',self.n))
        response=self.post();self.assertEqual(response.status_code,200,response.get_json())
        lead=store.get_lead(self.n);self.assertEqual(lead['last_contacted_at'],self.now.isoformat());self.assertEqual(lead['contact_method'],'Phone')
        later=self.add_inbound('Do you have an example?','new-question',self.now-timedelta(seconds=20))
        with store.connect() as con:con.execute("INSERT INTO crm_ai_messages(id,prospect_id,external_key,direction,text,observed_at,source_url,classification,state) VALUES('uncertain',?,'uncertain','outbound','Unknown delivery',?,?,'Reply','unconfirmed')",(self.pid,self.now.isoformat(),self.source))
        before=self.state();response=self.post({**self.payload,'reply_to':later,'external_key':'new-key','sent_at':self.now.isoformat()})
        self.assertEqual(response.status_code,409,response.get_json());self.assertEqual(self.state(),before)

    def test_csrf_and_missing_lead_are_rejected_without_enabling_a_worker(self):
        before=self.state();self.assertEqual(self.post(headers={}).status_code,403);self.assertEqual(self.state(),before)
        response=self.post(lead_id=999999);self.assertEqual(response.status_code,404,response.get_json());self.assertEqual(self.state(),before)
        response=self.post(payload=[]);self.assertEqual(response.status_code,400,response.get_json());self.assertEqual(self.state(),before)


if __name__=='__main__':unittest.main()
