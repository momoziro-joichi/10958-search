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
