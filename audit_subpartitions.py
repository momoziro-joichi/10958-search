"""Read-only completion audit. Never launches workers or rewrites records."""
from fractions import Fraction
from resume_subpartition import compatible, completion_record
import json
from pathlib import Path
from structural_subpartition import expected_subtree_count

def audit(tokens,target,directory):
    tokens=list(tokens)
    if len(tokens)<2 or any(type(t) is not str or not t or any(c not in '0123456789' for c in t) for t in tokens):
        raise ValueError('at least two ASCII digit tokens required')
    target=str(Fraction(target))
    directory = Path(directory)
    # A missing directory cannot contain any completed partitions.
    # Propagate access errors so an unreadable checkpoint never looks empty.
    try:
        directory.stat()
    except FileNotFoundError:
        missing = [[split, op] for split in range(1, len(tokens)) for op in '+-*/^']
        return dict(status='incomplete', rejected=0, missing=missing,
                    tokens=tokens, target=target)
    missing=[]; rejected=0
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d: raise ValueError('duplicate key')
            d[k]=v
        return d
    for split in range(1,len(tokens)):
        template = None
        for index,op in enumerate(('+','-','*','/','^')):
            path=directory/f'{split}_{index}.json'
            try: saved=json.loads(path.read_text(),object_pairs_hook=unique)
            except FileNotFoundError:
                missing.append([split,op]);continue
            count=expected_subtree_count(len(tokens),split)
            # All operators at this split have identical counts and sources.
            # Keep the source snapshot local to this split and audit call.
            if template is None:
                template = completion_record(tokens, split, op, target)
            expected = dict(template, identity=dict(template['identity'], op=op))
            if not compatible(saved, expected):
                raise ValueError(f'checkpoint mismatch: {path}')
            rejected+=count
    return dict(status='incomplete' if missing else 'tokenization_rejected',
                rejected=rejected,missing=missing,tokens=tokens,target=target)
