import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest
from resume_subpartition import run

class PersistenceTests(unittest.TestCase):
    def test_real_save_skip_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'c.json'
            self.assertEqual(run(['2','3'],1,'^',9,p)['status'],'complete_rejected')
            self.assertTrue(p.exists())
            with patch('resume_subpartition.subprocess.run',side_effect=AssertionError):
                self.assertEqual(run(['2','3'],1,'^',9,p)['status'],'skipped')
            with self.assertRaises(ValueError): run(['2','3'],1,'^',8,p)
    def test_candidate_not_saved(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'c.json'
            self.assertEqual(run(['2','3'],1,'^',8,p)['status'],'candidate_unverified')
            self.assertFalse(p.exists())

    def test_malformed_completion_is_error_and_never_saved(self):
        import json
        from types import SimpleNamespace
        good=dict(status='complete_rejected', candidate=None, rejected=1,
                  unresolved=0, expected=1, tokens=['2','3'], split=1,
                  op='^', target='9', budget_seconds=5, memory_mib=768)
        cases=['{', 'null', '[]', '{"status":"x","status":"complete_rejected"}']
        for key,value in [('split',True),('rejected',True),('expected',2),
                          ('tokens',['3','2']),('unresolved',1),('candidate',['^',2,3]),
                          ('budget_seconds',6),('memory_mib',1024)]:
            cases.append(json.dumps(dict(good,**{key:value})))
        for key in good:
            bad=good.copy();del bad[key];cases.append(json.dumps(bad))
        for payload in cases:
            with self.subTest(payload=payload), tempfile.TemporaryDirectory() as d:
                path=Path(d)/'c.json'
                with patch('resume_subpartition.subprocess.run',
                           return_value=SimpleNamespace(returncode=0,stdout=payload)):
                    self.assertEqual(run(['2','3'],1,'^',9,path)['status'],'worker_error')
                self.assertFalse(path.exists())
