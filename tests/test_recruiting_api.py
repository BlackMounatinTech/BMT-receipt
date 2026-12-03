import hashlib
import os
import tempfile
import unittest
from unittest.mock import patch

import crm_employees as employees
import crm_setter_recruiting as recruiting
import crm_web


class RecruitingAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name});self.env.start()
        self.client=crm_web.app.test_client()
        with self.client.session_transaction() as session:session['csrf']='recruiting-api-test'
        self.headers={'X-CSRF-Token':'recruiting-api-test'}
        self.candidate=employees.create({'name':'Canada setter fixture','role':'setter','stage':'Sourced','channel':'Skool'})
        self.base=f"/api/employees/{self.candidate['id']}/recruiting"

    def tearDown(self):self.env.stop();self.tmp.cleanup()

    def test_configuration_and_worksheet_routes_preserve_the_confirmed_offer(self):
        with patch.object(recruiting,'connection_status',return_value={'zoom':False,'google':False,'email':False,'ready':False}):
            response=self.client.get('/api/employees/recruiting/settings')
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(response.json['settings']['currency'],'CAD');self.assertEqual(response.json['settings']['trialBudget'],540)
        self.assertEqual(response.json['settings']['eveningStart'],17);self.assertEqual(response.json['settings']['eveningEnd'],20)
        workflow=self.client.get(self.base).json['workflow']
        self.assertFalse(workflow['screening']['qualified'])
        payload={'revision':workflow['revision'],'answers':{'based_in_canada':True,'location':'Toronto, Ontario','setter_experience':'Phone cold calling','availability':'Three six-hour weekday shifts','trial_terms_accepted':True},'source_evidence':{'text':'Candidate confirmed the location and terms in the saved thread.','url':'https://www.skool.com/@fixture'}}
        self.assertEqual(self.client.post(self.base+'/screening',json=payload).status_code,403)
        response=self.client.post(self.base+'/screening',json=payload,headers=self.headers)
        self.assertEqual(response.status_code,200,response.json);self.assertTrue(response.json['workflow']['screening']['qualified'])
        self.assertEqual(self.client.post(self.base+'/screening',json=payload,headers=self.headers).status_code,409)

    def test_booking_rejects_unagreed_time_before_contacting_any_provider(self):
        workflow=self.client.get(self.base).json['workflow']
        with patch.object(recruiting,'RecruitingProviders') as providers:
            response=self.client.post(self.base+'/discovery-booking',headers=self.headers,json={'revision':workflow['revision'],'time_agreed':False})
        self.assertEqual(response.status_code,400,response.json);providers.assert_not_called()
        self.assertEqual(self.client.get('/api/employees/999999/recruiting').status_code,404)
        self.assertEqual(self.client.post(self.base+'/unknown',json={'revision':0},headers=self.headers).status_code,404)

    def test_public_status_cannot_enable_worker_and_owner_control_is_scoped(self):
        import crm_setter_automation as automation
        response=self.client.get('/api/employees/recruiting/automation')
        self.assertEqual(response.status_code,200,response.json)
        self.assertNotIn('messages',response.json)
        self.assertEqual(self.client.post('/api/employees/recruiting/automation',headers=self.headers,json={'op':'toggle','enabled':True}).status_code,403)
        key='owner-test-fixture'
        with patch.dict(crm_web.app.config,{'SETTER_OWNER_HASH':hashlib.sha256(key.encode()).hexdigest()}):
            response=self.client.post('/api/employees/recruiting/automation',headers={**self.headers,'X-BMT-Recruiting-Control':key},json={'op':'toggle','enabled':False})
        self.assertEqual(response.status_code,200,response.json)
        self.assertFalse(automation.snapshot()['enabled'])

    def test_worker_credentials_cannot_make_hiring_decisions_or_write_trial_hours(self):
        key='worker-test-fixture'
        headers={**self.headers,'X-BMT-Outreach-Key':key}
        with patch.dict(crm_web.app.config,{'OUTREACH_WORKER_HASH':hashlib.sha256(key.encode()).hexdigest()}):
            response=self.client.patch('/api/employees/'+str(self.candidate['id']),headers=headers,json={'revision':0,'stage':'Hired'})
            self.assertEqual(response.status_code,403,response.json)
            for action,payload in [('discovery',{'revision':0,'decision':'invite_trial'}),('trial',{'revision':0,'days':[]})]:
                response=self.client.post(self.base+'/'+action,headers=headers,json=payload)
                self.assertEqual(response.status_code,403,response.json)
            response=self.client.post('/api/employees',headers=headers,json={'name':'Wrong role','role':'closer','stage':'Sourced'})
            self.assertEqual(response.status_code,403,response.json)
        self.assertEqual(employees.get(self.candidate['id'])['stage'],'Sourced')


if __name__=='__main__':unittest.main()
