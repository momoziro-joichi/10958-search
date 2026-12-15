import tempfile
import unittest
from unittest.mock import patch
from schedule_subpartitions import run

class SchedulerTests(unittest.TestCase):
    def test_real_complete_and_resume(self):
        with tempfile.TemporaryDirectory() as d:
            a=run(['2','3'],99,d,10)
            self.assertEqual(a['status'],'tokenization_rejected')
            self.assertEqual(len(a['results']),5)
            with patch('resume_subpartition.subprocess.run',side_effect=AssertionError):
                b=run(['2','3'],99,d,10)
            self.assertTrue(all(r['result']['status']=='skipped' for r in b['results']))
    def test_unresolved_not_complete(self):
        with tempfile.TemporaryDirectory() as d, patch('schedule_subpartitions.run_partition',return_value={'status':'unresolved'}):
            self.assertEqual(run(['2','3'],99,d,10)['status'],'incomplete')
    def test_candidate_stops(self):
        with tempfile.TemporaryDirectory() as d:
            r=run(['2','3'],5,d,10)
            self.assertEqual(r['status'],'candidate_unverified')
            self.assertEqual(len(r['results']),1)
    def test_expired_budget_no_launch(self):
        with tempfile.TemporaryDirectory() as d, patch('schedule_subpartitions.time.monotonic',side_effect=[0,2]), patch('schedule_subpartitions.run_partition',side_effect=AssertionError):
            self.assertEqual(run(['2','3'],99,d,1)['status'],'budget_exhausted')

    def test_invalid_input_has_no_filesystem_side_effect(self):
        from pathlib import Path
        for tokens,target in [(['2','x'],9),(['2','３'],9),(['2','3'],'bad')]:
            with self.subTest(tokens=tokens,target=target), tempfile.TemporaryDirectory() as d:
                p=Path(d)/'new'
                with self.assertRaises(ValueError):
                    run(tokens,target,p,5)
                self.assertFalse(p.exists())

    def test_complete_audit_avoids_partition_runner(self):
        with tempfile.TemporaryDirectory() as d:
            run(['2','3'],99,d,10)
            with patch('schedule_subpartitions.run_partition',side_effect=AssertionError):
                r=run(['2','3'],99,d,10)
            self.assertEqual(r['audit']['rejected'],5)
            self.assertEqual(r['results'],[])

    def test_short_budget_prioritizes_small_missing_partitions(self):
        from pathlib import Path
        import json
        from resume_subpartition import completion_record
        tokens = list('1234')
        with tempfile.TemporaryDirectory() as d:
            Path(d,'2_0.json').write_text(json.dumps(completion_record(tokens,2,'+',99)))
            with patch('schedule_subpartitions.run_partition',
                       return_value={'status':'candidate_unverified'}) as worker:
                run(tokens,99,d,10)
                self.assertEqual(worker.call_args.args[1:3], (2,'-'))

    def test_timeout_reports_actual_budget_and_wall_time(self):
        with tempfile.TemporaryDirectory() as d, patch(
            'schedule_subpartitions.time.monotonic', side_effect=[0, 4.1, 9.2, 9.3]
        ), patch('schedule_subpartitions.run_partition', return_value={'status':'timeout'}):
            result = run(['2','3'], 99, d, seconds=10, per_partition=10)
            self.assertEqual(result['status'], 'budget_exhausted')
            attempt, = result['results']
            self.assertEqual(attempt['budget_seconds'], 5)
            self.assertAlmostEqual(attempt['wall_seconds'], 5.1)
            self.assertEqual(attempt['result'], {'status':'timeout'})

    def test_defer_short_tail_and_resume(self):
        with tempfile.TemporaryDirectory() as d:
            with patch('schedule_subpartitions.time.monotonic', side_effect=[0, 7.9]), \
                    patch('schedule_subpartitions.run_partition', side_effect=AssertionError):
                result = run(['2','3'], 5, d, 10, 5, min_start=3)
            self.assertEqual(result, dict(status='budget_deferred', results=[],
                                         remaining_seconds=2, next_partition=[1,'+']))
            self.assertEqual(run(['2','3'], 5, d, 10, 5, 3)['status'], 'candidate_unverified')

    def test_minimum_start_boundary(self):
        with tempfile.TemporaryDirectory() as d:
            for minimum in (True, 0, 6, 2.5):
                with self.assertRaises(ValueError):
                    run(['2','3'], 5, d, 10, 5, minimum)
            with patch('schedule_subpartitions.time.monotonic', side_effect=[0,7,8]), \
                    patch('schedule_subpartitions.run_partition',
                          return_value={'status':'candidate_unverified'}):
                result = run(['2','3'], 5, d, 10, 5, 3)
            self.assertEqual(result['results'][0]['budget_seconds'], 3)
