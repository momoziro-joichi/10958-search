import tempfile
import unittest
from unittest.mock import patch
from audit_subpartitions import audit
from pathlib import Path

from resume_subpartition import run
from structural_checkpoint import save
from structural_coverage import coverage
from structural_resume import identity


class CoverageTests(unittest.TestCase):
    def test_partial_and_overlapping_records(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'whole.json'
            ident = identity('123', 999)
            data = dict(schema=1, identity=ident, completed={'0': {'rejected': 1}})
            save(path, data, ident)
            directory = Path(root)/'subpartitions_mask3'
            directory.mkdir()
            run(['1','2','3'], 1, '+', 999, directory/'1_0.json')
            with patch('select_unfinished.audit', wraps=audit) as checked:
                result = coverage('123', 999, path, root)
            self.assertEqual(checked.call_count, 3)
            # One concatenation, two single cuts with five operators each,
            # two bracketings with 25 operator pairs each.
            self.assertEqual(result['total_trees'], 61)
            self.assertEqual(result['rejected_trees'], 6)
            self.assertEqual(result['remaining_trees'], 55)
            self.assertEqual(len(result['partial'][0]['missing']), 9)
            data['completed']['3'] = {'rejected': 50}
            save(path, data, ident)
            result = coverage('123', 999, path, root)
            self.assertEqual(result['rejected_trees'], 51)
            self.assertEqual(result['partial'], [])

    def test_complete_single_digit(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'whole.json'
            ident = identity('1', 999)
            save(path, dict(schema=1, identity=ident, completed={'0': {'rejected': 1}}), ident)
            result = coverage('1', 999, path, root)
            self.assertIsNone(result['next_mask'])
            self.assertEqual(result['remaining_trees'], 0)
