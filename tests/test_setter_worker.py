import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch

from employee_recruiting_worker import runner
from employee_recruiting_worker import client


class SetterWorkerTests(unittest.TestCase):
    def test_disabled_heartbeat_never_claims_or_opens_the_browser(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(runner,'LOCAL',Path(tmp)/'worker'),patch.object(runner,'action',return_value={'enabled':False}) as action,patch.object(runner.subprocess,'Popen') as launch:
            runner.tick()
        launch.assert_not_called()
        action.assert_called_once_with({'op':'heartbeat','state':'Mac recruiting worker connected'})

    def test_long_run_renews_the_same_lease_without_restarting_or_replaying_prompt(self):
        process=Mock();process.args=['codex','exec']
        process.communicate.side_effect=[subprocess.TimeoutExpired(process.args,60),None]
        with patch.object(runner,'action') as action:runner.keep_alive(process,'Private recruiting prompt','lease-1',120)
        self.assertEqual(process.communicate.call_args_list[0].args,(b'Private recruiting prompt',))
        self.assertEqual(process.communicate.call_args_list[1].args,(None,))
        action.assert_called_once_with({'op':'heartbeat','run_id':'lease-1','state':'AI recruiting worker checking candidate conversations'})

    def test_deadline_expires_without_extending_or_starting_another_process(self):
        process=Mock();process.args=['codex','exec'];process.communicate.side_effect=subprocess.TimeoutExpired(process.args,60)
        with patch.object(runner.time,'monotonic',side_effect=[0,0,61]),patch.object(runner,'action') as action:
            with self.assertRaises(subprocess.TimeoutExpired):runner.keep_alive(process,'Prompt','lease-1',60)
        action.assert_not_called()

    def test_client_rejects_non_recruiting_routes_before_reading_any_credentials(self):
        with patch.object(Path,'read_text') as read:
            for route in ['/api/outreach-system','https://other.example/api/employees','/api/employees/1/../../leads']:
                with self.assertRaises(ValueError):client.request(route)
            read.assert_not_called()

    def test_operational_prompt_has_exact_offer_human_decision_and_delivery_guards(self):
        prompt=(runner.ROOT/'workflow.txt').read_text()
        for expected in ['$30 CAD','$540 CAD','250','750','17:00–20:00','final hiring decision','native cua_repl','uncertain','candidate-agreed','20 reserved/confirmed']:
            self.assertIn(expected,prompt)
        self.assertIn('Do not restart the separate contractor advertising campaign',prompt)
        self.assertIn('No public group job posts are authorized',prompt)


if __name__=='__main__':unittest.main()
