import shutil,subprocess,unittest
from pathlib import Path
class ScriptTest(unittest.TestCase):
 @unittest.skipUnless(shutil.which('node'),'node is not installed')
 def test_call_script_builder(self):
  r=subprocess.run(['node',str(Path(__file__).parent/'call_script_check.js')],capture_output=True,text=True,timeout=60)
  self.assertEqual(r.returncode,0,r.stdout+r.stderr);self.assertIn('call script checks passed',r.stdout)
if __name__=='__main__':unittest.main()
