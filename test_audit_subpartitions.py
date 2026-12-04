import json
from pathlib import Path
import tempfile
import unittest
from audit_subpartitions import audit
from schedule_subpartitions import run

class AuditTests(unittest.TestCase):
    def test_complete_missing_and_corruption(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(audit(['2','3'],99,d)['status'],'incomplete')
            run(['2','3'],99,d,10)
            self.assertEqual(audit(['2','3'],99,d)['rejected'],5)
            self.assertEqual(audit(['2','3'],99,d)['status'],'tokenization_rejected')
            p=Path(d)/'1_0.json'
            s=json.loads(p.read_text());s['identity']['split']=True
            p.write_text(json.dumps(s))
            with self.assertRaises(ValueError): audit(['2','3'],99,d)
    def test_wrong_target_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            run(['2','3'],99,d,10)
            with self.assertRaises(ValueError): audit(['2','3'],98,d)
