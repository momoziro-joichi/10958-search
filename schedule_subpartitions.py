"""Budgeted traversal of root partitions for one fixed tokenization."""
from pathlib import Path
from fractions import Fraction
from audit_subpartitions import audit
import time
from structural_subpartition import expected_subtree_count
from resume_subpartition import run as run_partition

def run(tokens, target, directory, seconds=60, per_partition=5, min_start=1):
    if type(seconds) is not int or not 1 <= seconds <= 600:
        raise ValueError('total budget must be 1..600 seconds')
    if type(per_partition) is not int or not 1 <= per_partition <= 60:
        raise ValueError('partition budget must be 1..60 seconds')
    if type(min_start) is not int or not 1 <= min_start <= per_partition or min_start >= seconds and min_start > 1:
        raise ValueError('minimum start budget must fit the partition and total budgets')
    tokens=list(tokens)
    if len(tokens)<2: raise ValueError('at least two tokens required')
    if any(type(t) is not str or not t or any(c not in '0123456789' for c in t) for t in tokens):
        raise ValueError('ASCII digit tokens required')
    target=str(Fraction(target))
    deadline=time.monotonic()+seconds
    directory=Path(directory)
    checked=audit(tokens,target,directory)
    if checked["status"]=="tokenization_rejected":
        return dict(status="tokenization_rejected",results=[],audit=checked)
    directory.mkdir(parents=True,exist_ok=True)
    results=[]
    # Finish small partitions before spending the budget on large edge splits.
    pending = sorted(checked['missing'],
                     key=lambda pair: expected_subtree_count(len(tokens), pair[0]))
    for split, op in pending:
        index = '+-*/^'.index(op)
        started = time.monotonic()
        remaining = int(deadline - started)
        if remaining < 1:
            return dict(status='budget_exhausted', results=results)
        if remaining < min_start:
            return dict(status='budget_deferred', results=results,
                        remaining_seconds=remaining, next_partition=[split, op])
        budget = min(per_partition, remaining)
        result = run_partition(tokens, split, op, target,
                               directory/f'{split}_{index}.json', budget)
        results.append(dict(split=split, op=op, result=result, budget_seconds=budget,
                            wall_seconds=time.monotonic() - started))
        if result['status'] == 'candidate_unverified':
            return dict(status='candidate_unverified', results=results)
    complete=all(r['result']['status'] in ('skipped','complete_rejected') for r in results)
    return dict(status='tokenization_rejected' if complete else 'incomplete',results=results)

if __name__ == '__main__':
    import argparse
    import json
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tokens',nargs='+',required=True)
    parser.add_argument('--target',default='10958')
    parser.add_argument('--directory',required=True)
    parser.add_argument('--seconds',type=int,default=60)
    parser.add_argument('--per-partition',type=int,default=5)
    parser.add_argument('--min-start', type=int, default=1,
                        help='Defer work if fewer whole seconds remain')
    args=parser.parse_args()
    print(json.dumps(run(args.tokens,args.target,args.directory,
                         args.seconds,args.per_partition,args.min_start),indent=2))
