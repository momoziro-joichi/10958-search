import json
import subprocess
import unittest

class WorkerTests(unittest.TestCase):
    def test_negative_and_candidate(self):
        for target,status in [('8','candidate_unverified'),('9','complete_rejected')]:
            p=subprocess.run(['python','run_subpartition.py','--tokens','2','3','--split','1','--op','^','--target',target],capture_output=True,text=True,timeout=10)
            self.assertEqual(p.returncode,0,p.stderr)
            r=json.loads(p.stdout);self.assertEqual(r['status'],status)
            self.assertEqual(r['expected'],1)
    def test_bad_tokens(self):
        p=subprocess.run(['python','run_subpartition.py','--tokens','2','-3','--split','1','--op','+'],capture_output=True,text=True,timeout=10)
        self.assertNotEqual(p.returncode,0)

    def test_exact_root_against_fraction(self):
        from fractions import Fraction
        import operator
        from run_subpartition import matches_root
        for i in range(-3, 4):
            for j in range(-3, 4):
                left = ('/', ('-', str(i+3), '3'), '2')
                right = ('/', ('-', str(j+3), '3'), '3')
                for op, fn in zip('+-*/', (operator.add, operator.sub,
                                           operator.mul, operator.truediv)):
                    tree = (op, left, right)
                    if op == '/' and not j:
                        self.assertFalse(matches_root(tree, Fraction(0)))
                        continue
                    value = fn(Fraction(i, 2), Fraction(j, 3))
                    self.assertTrue(matches_root(tree, value))
                    self.assertFalse(matches_root(tree, value + Fraction(1, 7)))

    def test_symbolic_and_invalid_fallback(self):
        import strategy_probe as probe
        from fractions import Fraction
        from run_subpartition import matches_root
        for child in [('^', '2', '5000'), ('/', '1', '0'), ('^', '0', '0')]:
            for op in '+-*/^':
                tree = (op, child, child)
                for target in map(Fraction, (0, 1, 10958)):
                    self.assertIs(matches_root(tree, target), probe.matches_target(tree, target))

    def test_positive_bound(self):
        import operator
        from run_subpartition import positive_bound, reject_unknown
        for a in (1, 2, 3, 65535, 65536, 65537):
            for b in (1, 2, 15, 16, 17):
                for op, fn in zip('+*^', (operator.add, operator.mul, operator.pow)):
                    tree = (op, str(a), str(b))
                    self.assertEqual(positive_bound(tree), min(fn(a, b), 65536))
        for tree in [('^', '0', '0'), ('-', '9', '8'), ('/', '1', '2'),
                     ('^', '2', ('-', '1', '3'))]:
            self.assertIsNone(positive_bound(tree))
        self.assertIsNone(reject_unknown(('^', '2', '17'), 131072))
        self.assertEqual(positive_bound(('^', '1', ('^', '9', '99999'))), 1)

    def test_six_nested_power_sums(self):
        from run_subpartition import reject_unknown
        for left in [('^', '9', ('^', '8', ('^', '7', '6'))),
                     ('^', ('^', '9', ('^', '8', '7')), '6')]:
            for exponent in [('^', '4', ('*', '3', '2')),
                             ('^', '4', ('^', '3', '2')),
                             ('^', ('^', '4', '3'), '2')]:
                tree = ('+', left, ('^', '5', exponent))
                self.assertIs(reject_unknown(tree, 10958), False)
