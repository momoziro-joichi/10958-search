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
