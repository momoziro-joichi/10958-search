import unittest
from search import integer_nth_root_exact as root


class ExactRoots(unittest.TestCase):
    def test_forward_reference(self):
        for exponent in range(1, 13):
            expected = {x ** exponent: x for x in range(513)}
            for n in range(513):
                self.assertEqual(root(n, exponent), expected.get(n), (n, exponent))

    def test_large_even_and_odd(self):
        for x in (1 << 600, 3 << 600, (1 << 600) + 1):
            for exponent in (2, 3, 7):
                n = x ** exponent
                self.assertEqual(root(n, exponent), x)
                for delta in (-1, 1):
                    self.assertIsNone(root(n + delta, exponent))
        self.assertIsNone(root(1 << 10000, 3))


class DigitLeaves(unittest.TestCase):
    def test_uncached_leaf_matches_fraction(self):
        from fractions import Fraction
        from search import make_solver
        digits = '0123456789'
        _, reverse = make_solver(digits, lookup_digits=0)
        for i, digit in enumerate(digits):
            for target in (i, Fraction(3*i, 3), Fraction(i*2+1, 2),
                           Fraction(-i), Fraction(1 << 10000, 3)):
                expected = digit if Fraction(i) == target else None
                self.assertEqual(reverse(i, i+1, target), expected)
        self.assertEqual(reverse.cache_info().currsize, 0)

    def test_zero_run_stops_before_nonzero_digit(self):
        from fractions import Fraction
        from search import make_solver
        for lookup in (0, 4):
            dp, reverse = make_solver('20003', lookup_digits=lookup,
                                      max_abs_exponent=2000)
            for target in (0, -1, 1, Fraction(1, 2), 2000):
                self.assertEqual(reverse(1, 4, target),
                                 '000' if target == 0 else None)
            self.assertEqual(reverse.cache_info().currsize, 0)
            self.assertEqual(dp.cache_info().currsize, 0)
            self.assertEqual(reverse(1, 5, 3), '0003')
            self.assertEqual(reverse(0, 4, 2000), '2000')
