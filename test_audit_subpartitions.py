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

    def test_mixed_records_and_stale_sources(self):
        from resume_subpartition import run as resume
        from unittest.mock import patch
        tokens = ['1','2','3','45','6','7','89']
        with tempfile.TemporaryDirectory() as d:
            record = Path(d)/'1_0.json'
            legacy = Path(__file__).parent/'subpartitions_mask119'/'1_0.json'
            record.write_bytes(legacy.read_bytes())
            with patch('resume_subpartition.subprocess.run',side_effect=AssertionError):
                self.assertEqual(resume(tokens,1,'+',10958,record)['status'],'skipped')
            data = json.loads(record.read_text())
            data['identity']['sources']['run_subpartition.py'] = 'unknown'
            record.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                audit(tokens,10958,d)
            with self.assertRaises(ValueError):
                resume(tokens,1,'+',10958,record)

    def test_recursive_source_required_for_new_records(self):
        with tempfile.TemporaryDirectory() as d:
            run(['2','3'],99,d,10)
            p=Path(d)/'1_0.json'
            data=json.loads(p.read_text())
            self.assertEqual(data['schema'],5)
            del data['identity']['sources']['recursive_residue.py']
            p.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                audit(['2','3'],99,d)

    def test_operator_and_source_checks_after_first_record(self):
        from resume_subpartition import completion_record
        from unittest.mock import patch
        tokens = ['2', '3', '4']
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            for split in (1, 2):
                for i, op in enumerate('+-*/^'):
                    record = completion_record(tokens, split, op, 99)
                    (path / f'{split}_{i}.json').write_text(json.dumps(record))
            with patch('audit_subpartitions.completion_record', wraps=completion_record) as build:
                self.assertEqual(audit(tokens, 99, path)['rejected'], 50)
                self.assertEqual(build.call_count, 2)
            last = path / '2_4.json'
            for field, value in [('op', '+'), ('sources', {})]:
                bad = dict(record, identity=dict(record['identity'], **{field: value}))
                last.write_text(json.dumps(bad))
                with self.assertRaises(ValueError):
                    audit(tokens, 99, path)

    def test_absent_directory_matches_empty_without_file_reads(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as root:
            tokens = list('123456789')
            expected = audit(tokens, 10958, root)
            absent = Path(root) / 'absent'
            with patch.object(Path, 'read_text', side_effect=AssertionError):
                self.assertEqual(audit(tokens, 10958, absent), expected)
            self.assertFalse(absent.exists())
            with patch.object(Path, 'stat', side_effect=PermissionError):
                with self.assertRaises(PermissionError):
                    audit(tokens, 10958, absent)

    def test_schema_two_requires_historical_source_pair(self):
        from resume_subpartition import compatible, completion_record
        path = Path(__file__).parent / 'subpartitions_mask207' / '1_0.json'
        saved = json.loads(path.read_text())
        identity = saved['identity']
        current = completion_record(identity['tokens'], 1, '+', 10958)
        self.assertTrue(compatible(saved, current))
        for name in ('resume_subpartition.py', 'structural_subpartition.py'):
            sources = identity['sources'].copy()
            sources[name] = current['identity']['sources'][name]
            mixed = dict(saved, identity=dict(identity, sources=sources))
            self.assertFalse(compatible(mixed, current))
