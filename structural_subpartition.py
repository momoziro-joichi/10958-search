"""Disjoint root-split/operator subdivision of a fixed token list.

Enumeration only; persistence integration is intentionally separate.
"""
from strategy_probe import trees


def subtree_partition(tokens, split, op):
    if not 1 <= split < len(tokens) or op not in ('+', '-', '*', '/', '^'):
        raise ValueError('invalid root partition')
    # Reuse immutable right trees in their original order. Four tokens
    # have just 625 trees. Stream larger operands to bound memory.
    suffix = tokens[split:]
    cached = tuple(trees(suffix)) if split > 1 and len(suffix) <= 4 else None
    for left in trees(tokens[:split]):
        for right in cached if cached is not None else trees(suffix):
            yield op, left, right


def expected_subtree_count(token_count, split):
    """Count for ONE fixed root operator; all five operators have this size."""
    from math import comb
    if type(token_count) is not int or type(split) is not int or not 1 <= split < token_count:
        raise ValueError('invalid token count or split')
    def count(n):
        k = n-1
        return comb(2*k,k)//(k+1)*5**k
    return count(split)*count(token_count-split)
