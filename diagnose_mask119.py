"""Bounded diagnostic extraction; never changes completion checkpoints."""
import json
import resource
import signal
import time
from functools import lru_cache
from fractions import Fraction
import strategy_probe as probe
from structural_subpartition import subtree_partition

def main():
    resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,)*2)
    signal.alarm(55)
    probe.evaluate=lru_cache(maxsize=4096)(probe.evaluate)
    start=time.monotonic()
    trees=[]
    for op in '+-*/':
        for tree in subtree_partition(['1','2','3','45','6','7','89'],4,op):
            if probe.matches_target(tree,Fraction(10958)) is None:
                trees.append(tree)
    result=dict(trees=trees,seconds=time.monotonic()-start,
                peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    print(json.dumps(result,indent=2))
if __name__=='__main__': main()
