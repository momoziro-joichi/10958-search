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

    def test_huge_integer_exponent_of_one(self):
        for base, exponent in [('2','5000'), ('-2','5001')]:
            tree=('^','1',('^',base,exponent))
            self.assertEqual(tree_residue(tree,7),1)
            self.assertIsNone(reject(tree,1))
            self.assertIs(reject(tree,10958),False)

    def test_noninteger_or_undefined_exponent_of_one(self):
        for exponent in [('^','2','-5000'), ('/','1','0'),
                         ('^','0','0'), ('^','0','-1')]:
            tree=('^','1',exponent)
            self.assertIsNone(tree_residue(tree,7))
            self.assertIsNone(reject(tree,10958))

    def test_large_wrappers_against_independent_fraction(self):
        a=F(2)**5000
        b=F(3)**5001
        left=('+','1',('^','2','5000'))
        right=('^','3','5001')
        for op, value in [('+',1+a+b),('-',1+a-b),
                          ('*',(1+a)*b),('/',(1+a)/b)]:
            tree=(op,left,right)
            self.assertIsNone(reject(tree,value))
            for m in (5,7,11,13,17,19):
                self.assertEqual(tree_residue(tree,m),
                    value.numerator*pow(value.denominator,-1,m)%m)

    def test_nonunit_divisor_remains_unknown(self):
        tree=('/', '1', ('+', ('^','2','5000'), '4'))
        self.assertIsNone(tree_residue(tree,5))
