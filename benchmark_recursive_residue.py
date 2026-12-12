"""Recheck extracted unresolved trees under a 30-second/768-MiB budget."""
import json
import resource
import signal
import time
from recursive_residue import reject


def main():
    resource.setrlimit(resource.RLIMIT_AS, (768*1024**2,)*2)
    signal.alarm(30)
    with open('unresolved_20261210.json') as stream:
        trees = json.load(stream)['trees']
    start = time.perf_counter()
    results = [reject(tree,10958) for tree in trees]
    print(json.dumps({'trees':len(trees), 'rejected':results.count(False),
        'unresolved':sum(x is None for x in results),
        'seconds':time.perf_counter()-start,
        'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'budget_seconds':30,'memory_mib':768,
        'status':'diagnostic_only_global_search_incomplete'},indent=2))

if __name__ == '__main__':
    main()
