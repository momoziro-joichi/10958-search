import unittest
from fractions import Fraction as F
from recursive_residue import reject,tree_residue

class ResidueTests(unittest.TestCase):
    def test_exact_rational_comparison(self):
        for a in range(-3,4):
            for b in range(-3,4):
                for op in '+-*/':
                    if op=='/' and b==0: continue
                    v={'+':lambda:F(a)+b,'-':lambda:F(a)-b,
                       '*':lambda:F(a)*b,'/':lambda:F(a)/b}[op]()
                    tree=(op,str(a),str(b))
                    self.assertIsNone(reject(tree,v))
                    for m in (5,7,11):
                        if v.denominator%m:
                            self.assertEqual(tree_residue(tree,m),v.numerator*pow(v.denominator,-1,m)%m)
    def test_undefined_stays_unknown(self):
        self.assertIsNone(reject(('/', '1','0'),10))
        self.assertIsNone(reject(('^','0','0'),10))
