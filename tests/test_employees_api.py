import os
import tempfile
import unittest
from unittest.mock import patch

import crm_web


class EmployeesAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{'BMT_DATA_DIR':self.tmp.name})
        self.env.start()
        self.client=crm_web.app.test_client()
        with self.client.session_transaction() as session:
            session['csrf']='employee-test-csrf'
        self.headers={'X-CSRF-Token':'employee-test-csrf'}
        self.person={'name':'Recruiting fixture','role':'setter','stage':'Sourced','channel':'Instagram'}

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def create(self):
        response=self.client.post('/api/employees',json=self.person,headers=self.headers)
        self.assertEqual(response.status_code,201,response.json)
        return response.json['candidate']

    def test_employee_writes_require_existing_csrf_protection(self):
        for route,method,payload in [
            ('/api/employees','post',self.person),
            ('/api/employees/1','patch',{'revision':0,'stage':'Hired'}),
            ('/api/employees/1/activities','post',{'revision':0,'kind':'outreach','text':'Actual DM'}),
            ('/api/employees/templates/setter','post',{'text':'Changed template'}),
        ]:
            response=getattr(self.client,method)(route,json=payload)
            self.assertEqual(response.status_code,403,(route,response.json))
        self.assertEqual(self.client.get('/api/employees').json['candidates'],[])

    def test_routes_keep_candidate_activity_and_revisions_together(self):
        candidate=self.create();candidate_id=candidate['id']
        self.assertEqual(self.client.get(f'/api/employees/{candidate_id}').json['candidate']['name'],self.person['name'])
        invalid=self.client.post(f'/api/employees/{candidate_id}/activities',headers=self.headers,json={
            'revision':candidate['revision'],'kind':'note','text':'Impossible UTC time','occurred_at':'9999-12-31T23:59:59-23:59'})
        self.assertEqual(invalid.status_code,400,invalid.json)
        response=self.client.post(f'/api/employees/{candidate_id}/activities',headers=self.headers,json={
            'revision':candidate['revision'],'kind':'outreach','channel':'Instagram','text':'Hi, are you open to a setter role?',
            'idempotency_key':'actual-dm-1'})
        self.assertEqual(response.status_code,200,response.json)
        contacted=response.json['candidate'];self.assertEqual(contacted['stage'],'Contacted')
        response=self.client.patch(f'/api/employees/{candidate_id}',headers=self.headers,json={'revision':candidate['revision'],'stage':'Hired'})
        self.assertEqual(response.status_code,409,response.json)
        response=self.client.patch(f'/api/employees/{candidate_id}',headers=self.headers,json={'revision':contacted['revision'],'stage':'Interview booked','next_step':'Confirm the interview time'})
        self.assertEqual(response.status_code,200,response.json)
        snapshot=self.client.get('/api/employees').json
        self.assertEqual(len(snapshot['candidates']),1)
        self.assertEqual(snapshot['candidates'][0]['next_step'],'Confirm the interview time')
        self.assertEqual(self.client.get('/api/leads').json['leads'],[])

    def test_bad_input_missing_candidate_and_template_persistence(self):
        self.assertEqual(self.client.get('/api/employees/999').status_code,404)
        self.assertEqual(self.client.post('/api/employees',headers=self.headers,json=[]).status_code,400)
        self.assertEqual(self.client.post('/api/employees',headers=self.headers,json={**self.person,'role':'sales client'}).status_code,400)
        self.assertEqual(self.client.patch('/api/employees/999',headers=self.headers,json={'revision':0,'stage':'Hired'}).status_code,404)
        self.assertEqual(self.client.post('/api/employees/templates/unknown',headers=self.headers,json={'text':'Hello'}).status_code,400)
        response=self.client.post('/api/employees/templates/closer',headers=self.headers,json={'text':'Hey {name}, are you open to a closer role with Black Mountain Technologies?'})
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(self.client.get('/api/employees').json['templates']['closer'],response.json['templates']['closer'])


if __name__=='__main__':unittest.main()
