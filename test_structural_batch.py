import unittest
from unittest.mock import patch
from structural_batch import batch

pending = [dict(mask=i, tokens=['1','23']) for i in (1,2,3)]


@patch('structural_batch.select', return_value={'pending': pending})
@patch('structural_batch.run')
class BatchTests(unittest.TestCase):
    def test_shared_deadline(self, worker, selector):
        worker.return_value = dict(status='tokenization_rejected')
        with patch('structural_batch.monotonic', side_effect=[0,2,23,45,45]):
            result = batch(60)
        self.assertEqual([c.args[3] for c in worker.call_args_list], [58,37])
        self.assertEqual(result['status'], 'budget_deferred')

    def test_stop_before_next_mask(self, worker, selector):
        for status in ('candidate_unverified','incomplete','budget_exhausted'):
            worker.return_value = dict(status=status)
            self.assertEqual(batch()['status'], status)
        self.assertEqual(worker.call_count, 3)

    def test_limits(self, worker, selector):
        for args in [(601,), (15,), (60,True), (120,3,61)]:
            with self.assertRaises(ValueError):
                batch(*args)
        selector.assert_not_called()
        worker.return_value = dict(status='tokenization_rejected')
        self.assertEqual(len(batch(limit=1)['runs']), 1)
