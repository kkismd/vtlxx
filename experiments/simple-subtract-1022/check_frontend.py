"""Run the unmodified upstream frontend suite on both experimental trees."""
from pathlib import Path
import re
import subprocess as sp
from run_subtract import VARIANTS, put


def stock_suite(out):
    results=[]
    for v in VARIANTS:
        result=sp.run(['cargo','test','--locked','--test','sim65_frontend','--','--ignored','--test-threads=1'],
                      cwd=out/v/'both/tree',capture_output=True,text=True)
        seen=dict(re.findall(r'^test ([a-z_0-9]+) \.\.\. (ok|FAILED)$',result.stdout,re.M))
        assert len(seen)==69 and result.returncode==int(any(s=='FAILED' for s in seen.values()))*101
        results.append(seen)
    a,b=results
    assert a==b, [(k,a.get(k),b.get(k)) for k in sorted(a.keys()|b.keys()) if a.get(k)!=b.get(k)]
    assert list(a.values()).count('ok')==53
    put(out/'evidence','frontend-stock.csv','test baseline candidate',
        [[k,a[k],b[k]] for k in sorted(a)])
