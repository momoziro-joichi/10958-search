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


def completion_record(tokens, split, op, target):
    names = ('resume_subpartition.py', 'run_subpartition.py', 'structural_subpartition.py',
             'strategy_probe.py', 'symbolic_residue.py', 'structural_lock.py', 'recursive_residue.py')
    sources = {n: sha256(Path(__file__).with_name(n).read_bytes()).hexdigest() for n in names}
    identity = dict(tokens=list(tokens), split=split, op=op, target=str(Fraction(target)),
                    sources=sources)
    return dict(schema=5, identity=identity, rejected=expected_subtree_count(len(tokens), split))


def compatible(saved, current):
    # The new bound only runs on unresolved trees. Prior complete
    # partitions had no unresolved trees. Require the reviewed worker pair.
    if isinstance(saved, dict) and saved.get('schema') in (1, 2, 3, 4):
        sources = current['identity']['sources'].copy()
        sources.update({
            'resume_subpartition.py': '26a0e158ef0733b2df36a7d435eec3aeb81c030fff0a1845ab9fa1e35528a238',
            'run_subpartition.py': '6653c76004b163619be2e92d62ea49ec4bcd313d20d96306a94e1494f36d1617',
        })
        current = dict(current, schema=4, identity=dict(current['identity'], sources=sources))
    # Older workers used Fraction arithmetic for the final comparison.
    if isinstance(saved, dict) and saved.get('schema') in (1, 2, 3):
        sources = current['identity']['sources'].copy()
        sources.update({
            'resume_subpartition.py': '02b86c1f9e42ac8de88f5482350dc47d6a10ffa9dbb105bf8aada0f00783291c',
            'run_subpartition.py': '17137dc80b40c09b0b337e77cc847c362e007b82b1be3c630d5c28f44d8008c0',
        })
        current = dict(current, schema=3, identity=dict(current['identity'], sources=sources))
    # c973e8b streamed the same ordered Cartesian product. Only accept
    # the exact historical source pair, checking every other hash below.
    if isinstance(saved, dict) and saved.get('schema') in (1, 2):
        sources = current['identity']['sources'].copy()
        sources.update({
            'resume_subpartition.py': 'b4afbda4eb3e743972c05a8327f66a72acfd28936b711823cbed847a8f1ff87b',
            'structural_subpartition.py': '2f664f8f6f96f1a514fedabf4a975e507555ea68287f5a65d8063d274070dd07',
        })
        current = dict(current, schema=2, identity=dict(current['identity'], sources=sources))
    # At 1666b582 the same enumerator and matcher had no fallback. A completed
    # record had zero unknowns, so the new fallback would never be called.
    if isinstance(saved, dict) and saved.get('schema') == 1:
        sources = current['identity']['sources'].copy()
        del sources['recursive_residue.py']
        sources.update({
            'resume_subpartition.py': '7a45db5b823069b884477f9bc4fd2c5207012a107c65638825b13228835b483d',
            'run_subpartition.py': '6ef773dab0dd9a8afa2ea2baa51e3d2a2eff68a6eae5599a5d39c8a489131c8b',
        })
        current = dict(current, schema=1, identity=dict(current['identity'], sources=sources))
    return json.dumps(saved, sort_keys=True) == json.dumps(current, sort_keys=True)


def run(tokens, split, op, target, path, seconds=5):
    tokens=list(tokens)
    if type(seconds) is not int or not 1 <= seconds <= 60: raise ValueError('invalid budget')
    if any(not isinstance(t,str) or not t or any(c not in '0123456789' for c in t) for t in tokens): raise ValueError('invalid tokens')
    count=expected_subtree_count(len(tokens),split)
    if op not in ('+','-','*','/','^'): raise ValueError('invalid operator')
    record = completion_record(tokens, split, op, target)
    identity = record['identity']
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
            if not compatible(saved, record):
                raise ValueError('checkpoint mismatch')
            return dict(status='skipped',rejected=count)
        try:
            p=subprocess.run([sys.executable,str(Path(__file__).with_name('run_subpartition.py')),
                '--tokens',*tokens,'--split',str(split),'--op',op,'--target',identity['target'],
                '--seconds',str(seconds)],capture_output=True,text=True,timeout=seconds)
        except subprocess.TimeoutExpired:
            return dict(status='timeout')
        if p.returncode: return dict(status='worker_error')
        def unique_result(pairs):
            result={}
            for key,value in pairs:
                if key in result: raise ValueError('duplicate worker key')
                result[key]=value
            return result
        try:
            r=json.loads(p.stdout,object_pairs_hook=unique_result)
        except (ValueError,TypeError):
            return dict(status='worker_error')
        required=dict(tokens=tokens,split=split,op=op,target=identity['target'],
                      expected=count,budget_seconds=seconds,memory_mib=768)
        if (type(r) is not dict
            or any(type(r.get(k)) is not type(v) or r[k]!=v for k,v in required.items())
            or any(type(r.get(k)) is not int or r[k]<0 for k in ('rejected','unresolved'))
            or r['rejected']+r['unresolved']>count
            or 'candidate' not in r
            or r.get('status') not in ('complete_rejected','unresolved',
                                      'candidate_unverified','TimeoutError','MemoryError')):
            return dict(status='worker_error')
        valid=(r['status']=='complete_rejected' and r['candidate'] is None
               and r['rejected']==count and r['unresolved']==0)
        if r['status']=='complete_rejected' and not valid:
            return dict(status='worker_error')
        if valid:
            fd,tmp=tempfile.mkstemp(dir=path.parent)
            try:
                with os.fdopen(fd,'w') as f:
                    json.dump(record,f,sort_keys=True);f.flush();os.fsync(f.fileno())
                os.replace(tmp,path)
            finally:
                if os.path.exists(tmp): os.unlink(tmp)
        return r
