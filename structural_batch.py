"""Resume pending tokenizations in mask order under a shared deadline."""
import argparse
import json
from pathlib import Path
from time import monotonic

from schedule_subpartitions import run
from select_unfinished import select


def batch(seconds=120, limit=3, per_partition=15, root='.'):
    for value, maximum in ((seconds, 600), (limit, 256), (per_partition, 60)):
        if type(value) is not int or not 1 <= value <= maximum:
            raise ValueError('invalid batch limits')
    if seconds <= per_partition:
        raise ValueError('allow time for audit and one full worker budget')
    start = monotonic()
    root = Path(root)
    pending = select('123456789', 10958, root/'structural_checkpoint_residue.json', root)['pending']
    runs = []
    status = 'batch_complete' if pending else 'no_pending_masks'
    for item in pending[:limit]:
        remaining = int(seconds - (monotonic() - start))
        if remaining <= per_partition:
            status = 'budget_deferred'
            break
        mask = item['mask']
        if mask == 0:
            status = 'whole_mask_required'
            break
        result = run(item['tokens'], 10958, root/f'subpartitions_mask{mask}',
                     remaining, per_partition, per_partition)
        runs.append(dict(mask=mask, **result))
        if result['status'] != 'tokenization_rejected':
            status = result['status']
            break
    return dict(status=status, seconds=seconds, limit=limit, per_partition=per_partition,
                elapsed=monotonic()-start, runs=runs)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=int, default=120)
    parser.add_argument('--limit', type=int, default=3)
    parser.add_argument('--per-partition', type=int, default=15)
    print(json.dumps(batch(**vars(parser.parse_args())), indent=2))
