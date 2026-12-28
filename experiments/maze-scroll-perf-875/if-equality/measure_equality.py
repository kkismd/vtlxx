"""Measure only the pure word equality paths on actual G3 products (#1232)."""
import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "word-immediate"))
import measure_immediate as previous
from measure_immediate import ab, ar, c, fire, g, log_rows, pc_map, stats
sys.path.insert(0, str(HERE.parent / "if-order"))
from measure_order import fire_checks

BASE_ROM = "9298e093d06e9da3bc8614a0109ff12cf04b743a4b262b143962938758658594"
TARGET = re.compile(r"%=([A-Z])(==|!=)([A-Z]|\d+)")
TICKS = {"journey": [193, 229, 360, 32, 195], "natural": [193], "peak": [2]}


def operands(token):
    m = TARGET.fullmatch(token)
    return m.groups() if m else None


def destinations(sites):
    # The false edge targets the first site after the complete true block.
    source, _ = c.marked(g.compose("play"))
    tokens = " ".join(line.partition(";")[0] for line in source.splitlines()).split()
    marks = [i for i, tok in enumerate(tokens) if tok == "XL=231"]
    assert len(marks) == len(sites)
    result = {}
    for n, (pc, _, _, token) in enumerate(sites):
        if not operands(token):
            continue
        i = marks[n] + 2
        assert tokens[i] == "["
        depth = 1
        while depth:
            i += 1
            depth += (tokens[i] == "[") - (tokens[i] == "]")
        result[pc] = next(site[0] for mark, site in zip(marks[n+1:], sites[n+1:]) if mark > i)
    return result


def expected(token, labs, dest, old):
    l, op, r = operands(token)
    cell = lambda x: labs["rt_regs"] + 2 * (ord(x) - ord("A"))
    jsr = lambda k: [0x20, *labs[k].to_bytes(2, "little")]
    immediate = r.isdecimal()
    low, high = int(r).to_bytes(2, "little") if immediate else (cell(r), cell(r)+1)
    l = cell(l)
    if old:
        return bytes([0xa5, l, 0xa6, l+1, *jsr("rt_push"),
                      0xa9 if immediate else 0xa5, low, 0xa2 if immediate else 0xa6, high,
                      *jsr("rt_push"), *jsr("rt_eq" if op == "==" else "rt_ne"),
                      *jsr("rt_pop_condition"), 0xd0, 3, 0x4c, *dest.to_bytes(2, "little")])
    cmp = 0xc9 if immediate else 0xc5
    eq = op == "=="
    return bytes([0xa5,l,cmp,low,0xd0,6 if eq else 9,0xa5,l+1,cmp,high,
                  0xf0 if eq else 0xd0,3,0x4c,*dest.to_bytes(2,"little")])


def measured(trace, rom, labs, targets, mapping, old):
    # Charge helper interiors to the currently executing generated instruction.
    # Subtract IRQ entry from the preceding interval, as in #1187.
    nmi = labs["nes_nmi_registered"]
    visits = {}
    active = None
    irq = False
    for i, (pc, cy) in enumerate(trace):
        if i+1 < len(trace) and trace[i+1][0] == nmi:
            cy -= 7
        if pc == nmi:
            irq = True
        if irq:
            if rom[pc-0x8000] == 0x40:
                irq = False
            continue
        if pc >= g.BASE:
            active = mapping[pc][0]
        if active not in targets:
            continue
        op, name = targets[active]
        row = visits.setdefault(name, Counter())
        row["calls"] += pc == active
        row["cycles"] += cy
        row["false_jmp"] += pc == active + (22 if old else 12)
        if not old and pc in (active+4, active+10):
            assert cy in (2,3,4)
            if pc == active+4:
                field = "low_different" if cy >= 3 else "low_equal"
            else:
                field = "high_equal" if (cy >= 3) == (op == "==") else "high_different"
            row[field] += 1
            row["low_page" if pc == active+4 else "high_page"] += cy==4
    assert not irq
    for name,row in visits.items():
        row["true"] = row["calls"]-row["false_jmp"]
        if old:
            continue
        low,high,same = (row[k] for k in ("low_different","high_different","high_equal"))
        assert row["low_equal"] == high+same and row["calls"] == low+high+same
        _,op,rhs = operands(name.split(":",2)[2])
        eq = op == "=="
        assert row["true"] == (same if eq else low+high)
        # Derived from instruction timings, not previous workload estimates.
        cell = int(not rhs.isdecimal())
        costs = (11,17,15) if eq else (8,15,17)
        assert row["cycles"] == (low*(costs[0]+cell) + high*(costs[1]+2*cell)
                                  + same*(costs[2]+2*cell) + row["low_page"] + row["high_page"]),name
    totals = {}
    for op in ("==", "!="):
        total = Counter()
        for name, row in visits.items():
            if operands(name.split(":", 2)[2])[1] == op:
                total.update(row)
        totals[op] = dict(calls=0,cycles=0) | dict(total)
    return dict(sites=visits, by_operator=totals)


def report(out, products, entries, sites, old, observe):
    ref = HERE.parent / "if-order/evidence"
    previous_rows = list(csv.DictReader((ref/"candidate-publications.csv").open())) if old else []
    rows_out = []
    result = dict(products={}, routes={}, templates={}, fire={})
    false = destinations(sites)
    for mode in ("peak", "journey", "natural"):
        prod = products["peak" if mode == "peak" else "play"]
        e = {k:v for k,v in entries.items() if mode == "peak" or k not in ("probe", "delay")}
        log = observe(out, prod, e, sites, mode)
        route = ab.ledger(prod, sites, mode, log, False)
        rom = prod["rom"].read_bytes()[16:32784]
        mp, spans = pc_map(rom, sites, {v:k for k,v in prod["labs"].items()})
        targets = {}
        for pc, (name, hexdata, _) in spans.items():
            token = mp[pc][3]
            if operands(token):
                assert bytes.fromhex(hexdata) == expected(token, prod["labs"], false[pc], old), (name, hexdata)
                targets[pc] = operands(token)[1], name
                result["templates"][name] = dict(pc=pc, code=hexdata, false_pc=false[pc])
        assert Counter(op for op, _ in targets.values()) == {"==":4}
        for tag, trace in log_rows(log)[0].items():
            z = route["selected"][tag]
            route["selected"][tag] = {k:z[k] for k in ("game","wall","nmi","wait","dma","residual")}
            route["selected"][tag].update(measured(trace,rom,prod["labs"],targets,mp,old))
        rows = [dict(zip(g.FIELDS, s[4:].split(","), strict=True)) for s in log.splitlines() if s.startswith("ROW ")]
        if old:
            saved = [r for r in previous_rows if r["mode"] == mode]
            assert all(all(x[k] == y[k] for k in g.FIELDS) for x,y in zip(rows,saved,strict=True))
        for r in rows:
            rows_out.append([mode, *[r[k] for k in g.FIELDS], int(r["wall"])-int(r["wait"])])
        timed = [r for r in rows if r["tag"].startswith("tick")]
        assert len(timed) == {"journey":539,"natural":233,"peak":1}[mode]
        route["stats"] = {key:stats([f(r) for r in timed]) for key,f in {
            "net":lambda r:int(r["wall"])-int(r["wait"]), "wall":lambda r:int(r["wall"]),
            "game":lambda r:sum(int(r[k]) for k in ("game","player","actors","sight","shots","contacts")),
            "draw":lambda r:sum(int(r[k]) for k in ("camera","prepare","oam","hud","dma","transfer","scroll","commit"))
        }.items()}
        if mode != "peak":
            route["updates_per_second_60"] = round(60*len(timed)/sum(k*v for k,v in route["frame_intervals"].items()),2)
        result["routes"][mode] = route
    for k,p in products.items():
        result["products"][k] = p["info"]
    with (out/"publications.csv").open("w") as f:
        w = csv.writer(f,lineterminator="\n")
        w.writerow(["mode", *g.FIELDS, "net"])
        w.writerows(rows_out)
    return result


def compare(old, new):
    ar.kind = operands
    diff = ar.compare(old,new)  # instruction bytes and absolute addresses that changed
    # Even unchanged branch bytes must land at the corresponding point, not
    # merely at the same numerical displacement into a reordered layout.
    a,sa = ar.artifacts(old)
    b,sb = ar.artifacts(new)
    reloc = {left[0]:right[0] for left,right in zip(sa,sb,strict=True)}
    reloc.update({i:i for i in range(sa[0][0])})
    for i,(p,_,_,token) in enumerate(sa[:-1]):
        if not operands(token):
            reloc.update({k:sb[i][0]+k-p for k in range(p,sa[i+1][0])})
    edges = Counter()
    for i,(p,_,_,token) in enumerate(sa[:-1]):
        if operands(token):
            continue
        while p < sa[i+1][0]:
            q = reloc[p]
            op = a[p]
            if op in (0x10,0x30,0x50,0x70,0x90,0xb0,0xd0,0xf0):
                src = p+2+int.from_bytes(a[p+1:p+2],"little",signed=True)
                dst = q+2+int.from_bytes(b[q+1:q+2],"little",signed=True)
                assert dst == reloc[src]
                edges["relative"] += 1
            elif op in (0x20,0x4c):
                src = int.from_bytes(a[p+1:p+3],"little")
                dst = int.from_bytes(b[q+1:q+3],"little")
                assert dst == (g.BASE+reloc[src-g.BASE] if src >= g.BASE else src)
                edges["absolute"] += 1
            p += c.width(op)
    diff["verified_non_target_edges"] = dict(edges)
    a,b = (json.loads((p/"summary.json").read_text()) for p in (old,new))
    assert a["fire"] == b["fire"]
    for name in previous.FIRE:
        assert (old/("fire-"+name)/"trace.txt").read_bytes() == (new/("fire-"+name)/"trace.txt").read_bytes()
    for mode in TICKS:
        x,y = [data["routes"][mode] for data in (a,b)]
        assert x["state"] == y["state"] and x["publications"] == y["publications"]
        for tag, z in x["selected"].items():
            t = y["selected"][tag]
            for metric in ("calls","true","false_jmp"):
                assert {k:v[metric] for k,v in z["sites"].items()} == {k:v[metric] for k,v in t["sites"].items()}
    return diff


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("cli", type=Path)
    gspec=p.add_mutually_exclusive_group(required=True)
    gspec.add_argument("--baseline",action="store_true")
    gspec.add_argument("--compare-with",type=Path)
    gspec.add_argument("--candidate",action="store_true",help="capture before a separate compare()")
    args=p.parse_args()
    out=args.out.resolve()
    assert not out.is_relative_to(c.ROOT)
    out.mkdir(parents=True)
    c.EXPECTED,c.TICKS = BASE_ROM,TICKS
    products,entries,sites = ab.build(out,args.cli.resolve(),args.baseline)
    result=report(out,products,entries,sites,args.baseline,ab.observe)
    result["fire"]=fire_checks(out,products,sites,fire.capture)
    c.write_json(out/"summary.json",result)
    if args.compare_with:
        c.write_json(out/"comparison.json",compare(args.compare_with.resolve(),out))


if __name__ == "__main__":
    main()
