"""Reduce the measured per-publication ledgers, without summing incompatible peaks."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path

def ledger(path):
    with path.open() as f:
        reader=csv.DictReader(f)
        return [{k: v if k=="tag" else int(v) for k,v in row.items()} for row in reader]

def report(root, measurements):
    checks=json.loads((root/"results.json").read_text())
    measured=json.loads((measurements/"results.json").read_text())
    result={"source_git_base":"3c56e82152c98b4fc3a7f6b422102d4f2703f42e", "build":{}, "runs":{}, "negative":{}}
    for mode in ("play","natural","fixture"):
        m=measured[mode]
        for k in ("rom_sha256","source_sha256","chr_sha256","arena_bytes","procedures"):
            assert checks[mode][k]==m[k], (mode,k)
        result["build"][mode]={k:m[k] for k in ("rom_sha256","source_sha256","chr_sha256","source_bytes","arena_bytes","integer_names","static_columns","procedures","compile_cycles")}
    for name,c in checks.items():
        if "rejected" in c:
            result["negative"][name]=c["rejected"]
            continue
        path=root/name/"publications.csv"
        if not path.is_file(): continue
        rows=ledger(path)
        assert len(rows)==c["publication_rows"]
        cols=("game","camera","prepare","oam","wait","nmi","dma","transfer","scroll","commit","delay","driver")
        for r in rows: assert sum(r[k] for k in cols)==r["wall"],r
        gaps=Counter(b["frame"]-a["frame"] for a,b in zip(rows,rows[1:]) if not b["tag"].startswith("init"))
        normal=[r for r in rows if not r["tag"].startswith("init")]
        groups={"init":[r for r in rows if r not in normal],
                "clean":[r for r in normal if r["dirty"]==-1],
                "dirty":[r for r in normal if r["dirty"]!=-1 and not r["delay"]],
                "forced_late":[r for r in normal if r["delay"]]}
        result["runs"][name]={"frame_gaps":dict(sorted(gaps.items())),
            "observations":c["observations"],
            "costs":{g:{"n":len(group),"range":{k:[min(r[k] for r in group),max(r[k] for r in group)] for k in (*cols,"wall","residual")},
                "least_vblank_margin":min(group,key=lambda r:r["residual"]),
                "peak_game":max(group,key=lambda r:r["game"])}
                for g,group in groups.items() if group}}
    return result

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("results",type=Path)
    ap.add_argument("--measured",type=Path,help="separate --measure --build-only run on byte-identical inputs")
    a=ap.parse_args()
    print(json.dumps(report(a.results,a.measured or a.results),indent=2))
