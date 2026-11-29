"""Persist one fully rejected subpartition; no whole-search completion claim."""
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from structural_lock import checkpoint_lock
from structural_subpartition import expected_subtree_count


def run(tokens, split, op, target, path, seconds=5):
    tokens=list(tokens)
    if type(seconds) is not int or not 1 <= seconds <= 60: raise ValueError('invalid budget')
    if any(not isinstance(t,str) or not t or any(c not in '0123456789' for c in t) for t in tokens): raise ValueError('invalid tokens')
    count=expected_subtree_count(len(tokens),split)
    if op not in ('+','-','*','/','^'): raise ValueError('invalid operator')
    names=('resume_subpartition.py','run_subpartition.py','structural_subpartition.py',
           'strategy_probe.py','symbolic_residue.py','structural_lock.py')
    identity=dict(tokens=tokens,split=split,op=op,target=str(Fraction(target)),
                  sources={n:sha256(Path(__file__).with_name(n).read_bytes()).hexdigest() for n in names})
    record=dict(schema=1,identity=identity,rejected=count)
    path=Path(path)
    with checkpoint_lock(path):
        if path.exists():
            def unique(pairs):
                d={}
                for k,v in pairs:
                    if k in d: raise ValueError('duplicate key')
                    d[k]=v
                return d
            saved=json.loads(path.read_text(),object_pairs_hook=unique)
            if saved!=record or type(saved.get('schema')) is not int or type(saved.get('rejected')) is not int:
                raise ValueError('checkpoint mismatch')
            return dict(status='skipped',rejected=count)
        try:
            p=subprocess.run([sys.executable,str(Path(__file__).with_name('run_subpartition.py')),
                '--tokens',*tokens,'--split',str(split),'--op',op,'--target',identity['target'],
                '--seconds',str(seconds)],capture_output=True,text=True,timeout=seconds)
        except subprocess.TimeoutExpired:
            return dict(status='timeout')
        if p.returncode: return dict(status='worker_error')
        r=json.loads(p.stdout)
        valid=(r.get('status')=='complete_rejected' and r.get('candidate') is None
               and type(r.get('rejected')) is int and r['rejected']==count
               and type(r.get('unresolved')) is int and r['unresolved']==0
               and all(r.get(k)==v for k,v in identity.items() if k!='sources'))
        if valid:
            fd,tmp=tempfile.mkstemp(dir=path.parent)
            try:
                with os.fdopen(fd,'w') as f:
                    json.dump(record,f,sort_keys=True);f.flush();os.fsync(f.fileno())
                os.replace(tmp,path)
            finally:
                if os.path.exists(tmp): os.unlink(tmp)
        return r
