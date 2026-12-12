"""Experimental rejection-only filter; not yet wired into persisted search."""
from fractions import Fraction
from math import gcd
from strategy_probe import evaluate, LazyPower, INVALID, lazy_is_integer
from symbolic_residue import residue

def tree_residue(tree,modulus):
    value=evaluate(tree)
    if value is INVALID: return None
    if isinstance(value,Fraction):
        return residue(value,1,modulus)
    if isinstance(value,LazyPower):
        return residue(value.base,value.exponent,modulus)
    if isinstance(tree,str): return None
    op,left,right=tree
    if op == '^':
        # Simplify only after proving the exponent is a defined integer.
        # A modular residue alone cannot establish integrality.
        base = evaluate(left)
        exponent = evaluate(right)
        if base == Fraction(1) and isinstance(exponent, LazyPower):
            if lazy_is_integer(exponent):
                return 1 % modulus
        return None
    if op not in ('+','-','*','/'): return None
    a=tree_residue(left,modulus);b=tree_residue(right,modulus)
    if a is None or b is None: return None
    if op=='+': return (a+b)%modulus
    if op=='-': return (a-b)%modulus
    if op=='*': return a*b%modulus
    # A unit residue proves the actual rational divisor is nonzero.
    if gcd(b,modulus)!=1: return None
    return a*pow(b,-1,modulus)%modulus

def reject(tree,target):
    for m in (5,7,11,13,17,19):
        a=tree_residue(tree,m);b=residue(Fraction(target),1,m)
        if a is not None and b is not None and a!=b: return False
    return None
