"""Read-only selection using validated whole-mask and subpartition records."""
from pathlib import Path
from structural_resume import identity
from structural_checkpoint import load
from audit_subpartitions import audit

def select(digits,target,checkpoint,root):
    ident=identity(digits,target)
    completed=load(checkpoint,ident)['completed']
    pending=[]; reused=[]
    for mask in range(1 << (len(digits)-1)):
        if str(mask) in completed:
            reused.append(mask);continue
        tokens=[];start=0
        for k in range(1,len(digits)):
            if mask & (1 << (k-1)):
                tokens.append(digits[start:k]);start=k
        tokens.append(digits[start:])
        if len(tokens)>1:
            result=audit(tokens,target,Path(root)/f'subpartitions_mask{mask}')
            if result['status']=='tokenization_rejected':
                reused.append(mask);continue
        pending.append(dict(mask=mask,tokens=tokens))
    return dict(reused=reused,pending=pending)
