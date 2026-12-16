"""Count expression trees covered by validated structural checkpoints."""
import json
from pathlib import Path

from audit_subpartitions import audit
from select_unfinished import select
from structural_checkpoint import expected_count


def coverage(digits, target, checkpoint, root):
    state = select(digits, target, checkpoint, root)
    total = sum(expected_count(m) for m in range(1 << (len(digits) - 1)))
    covered = sum(expected_count(m) for m in state['reused'])
    partial = []
    for item in state['pending']:
        mask, tokens = item['mask'], item['tokens']
        if len(tokens) == 1:
            continue
        record = audit(tokens, target, Path(root) / f'subpartitions_mask{mask}')
        if record['rejected']:
            covered += record['rejected']
            partial.append(dict(mask=mask, rejected=record['rejected'],
                                missing=record['missing']))
    return dict(digits=digits, target=str(target), total_trees=total,
                rejected_trees=covered, remaining_trees=total-covered,
                complete_masks=len(state['reused']), pending_masks=len(state['pending']),
                partial=partial, next_mask=next(iter(state['pending']), None))


if __name__ == '__main__':
    print(json.dumps(coverage('123456789', 10958, 'structural_checkpoint_residue.json', '.'),
                     indent=2))
