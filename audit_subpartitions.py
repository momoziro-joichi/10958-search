"""Read-only completion audit. Never launches workers or rewrites records."""
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from structural_subpartition import expected_subtree_count

def audit(tokens,target,directory):
    tokens=list(tokens)
    if len(tokens)<2 or any(type(t) is not str or not t or any(c not in '0123456789' for c in t) for t in tokens):
        raise ValueError('at least two ASCII digit tokens required')
    names=('resume_subpartition.py','run_subpartition.py','structural_subpartition.py',
           'strategy_probe.py','symbolic_residue.py','structural_lock.py')
    sources={n:sha256(Path(__file__).with_name(n).read_bytes()).hexdigest() for n in names}
    target=str(Fraction(target))
    missing=[]; rejected=0
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d: raise ValueError('duplicate key')
            d[k]=v
        return d
    for split in range(1,len(tokens)):
        for index,op in enumerate(('+','-','*','/','^')):
            path=Path(directory)/f'{split}_{index}.json'
            try: saved=json.loads(path.read_text(),object_pairs_hook=unique)
            except FileNotFoundError:
                missing.append([split,op]);continue
            count=expected_subtree_count(len(tokens),split)
            expected=dict(schema=1,identity=dict(tokens=tokens,split=split,op=op,target=target,sources=sources),rejected=count)
            if json.dumps(saved,sort_keys=True)!=json.dumps(expected,sort_keys=True):
                raise ValueError(f'checkpoint mismatch: {path}')
            rejected+=count
    return dict(status='incomplete' if missing else 'tokenization_rejected',
                rejected=rejected,missing=missing,tokens=tokens,target=target)
