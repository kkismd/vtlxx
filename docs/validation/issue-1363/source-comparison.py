"""Count the production maze source and import closure. No executable files modified.

Use with the two clean, fixed checkouts:
python3 source-comparison.py PATH_TO_VTLXX_ARCHIVE_CHECKOUT PATH_TO_UGK_CANDIDATE_CHECKOUT
"""
from pathlib import Path
import hashlib, json, re, sys

old, new = map(Path, sys.argv[1:3])
base_old = old / 'crates/vtlxx/examples/nes/maze-scroll'
base_new = new / 'crates/ugk/examples/maze-scroll'
def strip_line(line, comment):
    quoted = False
    for idx, ch in enumerate(line):
        if ch == '"': quoted = not quoted
        if not quoted and ch == comment: return line[:idx].strip()
    return line.strip()
def remove_free_whitespace(line):
    quoted = False
    out = []
    for ch in line:
        if ch == '"': quoted = not quoted
        if quoted or not ch.isspace(): out.append(ch)
    return ''.join(out)
def counts(path, comment):
    raw = path.read_bytes(); text = raw.decode('utf-8')
    lines = text.splitlines()
    c = [y for x in lines if (y:=strip_line(x, comment))]
    vtl = comment == ';'
    p = r'^\s*&=' if vtl else r'^\s*(?:(?:nmi\s+)?proc|nmi\s+entry)\s+'
    ds = r'^\.\w+\s*:='
    return {'bytes':len(raw),'lines':len(lines),'nonempty_code_lines':len(c),
        'nonspace_code_chars':sum(len(remove_free_whitespace(x)) for x in c),
        'procedure_definitions':sum(bool(re.match(p,x)) for x in lines),
        'fixed_8bit_procedures':sum(bool(re.match(r'^\s*&=\w+,8\b',x)) for x in lines),
        'typed_globals':sum(bool(re.match(r'^(?:byte|word)\s',x)) for x in lines) if not vtl else 0,
        'typed_locals':sum(bool(re.match(r'^\s+(?:byte|word)\s',x)) for x in lines) if not vtl else 0,
        'constants':sum(bool(re.match(ds,x)) and not re.search(r':=\s*\[',x) for x in c) if vtl else sum(x.startswith('const ') for x in c),
        'rom_data':sum(bool(re.match(ds,x) and re.search(r':=\s*\[',x)) for x in c) if vtl else sum(x.startswith('rom ') for x in c),
        'mmio':sum(x.startswith('mmio ') for x in c) if not vtl else 0,
        'oam':sum(x.startswith('oam ') for x in c) if not vtl else 0,
        'directives':sum(bool(re.match(r'^\s*[#;]@',x)) for x in lines)}
def closure(entry):
    files=[]
    def visit(path):
        path=path.resolve()
        if path in files: return
        assert path.is_relative_to(base_new.resolve())
        files.append(path)
        for ln in path.read_text().splitlines():
            m=re.fullmatch(r'\s*#@import\s+"([^"]+)"\s*',ln)
            if m: visit(path.parent/m[1])
    visit(entry)
    return files
old_stats=counts(base_old/'maze-scroll.vtl',';')
parts={x.name:counts(x,'#') for x in closure(base_new/'maze.ugk')}
total={k:sum(x[k] for x in parts.values()) for k in next(iter(parts.values()))}
assert len(parts)==5
print(json.dumps({'vtlxx':old_stats,'ugk_total':total,'ugk_modules':parts},ensure_ascii=False,indent=2))
