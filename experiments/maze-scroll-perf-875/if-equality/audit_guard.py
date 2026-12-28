"""Audit raw links, distinguishing repeated calls from nested frames."""
from pathlib import Path
import argparse
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'if-order'))
from audit_guard import audit

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('old_checkout','new_checkout','old_resources','new_resources','directory'):
        parser.add_argument(key,type=Path)
    bo,bn,ro,rn,d=map(Path.resolve,vars(parser.parse_args()).values())
    d.mkdir()
    old,new=audit(bo,ro,d/'old'),audit(bn,rn,d/'new')
    assert new['signed_if']==old['signed_if']
    a,b=old['cc_signed_branch'],new['cc_signed_branch']
    assert set(a)==set(b)
    assert b-a=={'JSR cc_write_byte_raw':2,'JMP branch_false_patch':1} and not a-b,(a,b)
    for routine,edges in new.items():
        print(routine,sorted(edges.items()))
