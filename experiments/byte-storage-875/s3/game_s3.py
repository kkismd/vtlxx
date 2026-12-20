"""#978: source suppliers for this fixed workload, not a general optimizer."""
from pathlib import Path
import re
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import migrate as s2
from check_sources import nes_game

# Exact contiguous sequences introduced by #972. For a dynamic WL, keep its
# assignment verbatim. A computed WH (@L(WL) in fire) is never a literal.
READ = re.compile(r'(?<!\S)WL=(\d+) ([IJ]L)=@([LH])\(WL\)(?!\S)')
WRITE = re.compile(r'(?<!\S)WL=(\d+|[A-Z]L\+\d+) (?:WH=(\d+) )?@([LH])=WL,([A-Z][LH])(?!\S)')


def reduce_s2(src, label, rows=None):
    owner = label
    result = []
    for i, line in enumerate(src.splitlines(keepends=True), 1):
        code, sep, comment = line.partition(';')
        proc = re.search(r'&=(\w+)(?:,8)?\s+\[', code)
        if proc:
            owner = proc[1]
        def change(m, new, why):
            if rows is not None and new != m[0]:
                rows.append((label, owner, i, m[0], new, len(m[0].split()) - len(new.split()), why))
            return new
        def read(m):
            assert owner == 'actor' and m[1] == '1'
            return change(m, f'{m[2]}=@{m[3]}({m[1]})', 'constant index; retain I/J full clear')
        def write(m):
            index, value, plane, selected = m.groups()
            if index.isdecimal():
                assert 0 <= int(index) <= 255
                prefix, arg = '', index
            else:
                prefix, arg = 'WL=' + index + ' ', 'WL'
            if value is not None:
                assert selected == 'WH' and 0 <= int(value) <= 255
            return change(m, f'{prefix}@{plane}={arg},{value or selected}',
                          ('constant index' if not prefix else 'keep dynamic WL') +
                          ('; constant value' if value is not None else '; keep selected byte'))
        code = WRITE.sub(write, READ.sub(read, code))
        # Only the two procedure comments whose direct clobbers now shrink.
        comment = comment.replace('G=hit slot; WL/WH transfer scratch.', 'G=hit slot; WL transfer scratch.')
        comment = comment.replace('Direct X/Y/D/N/G + WL/WH,', 'Direct X/Y/D/N/G + WL,')
        result.append(code + sep + comment)
    return ''.join(result)


def game():
    _, saved = s2.body([])
    assert s2.digest(saved) == '4deb652f28a8af4aec9238c1f5be4d04301db47bbae6f7122068783b441704fd'
    assert saved == (s2.HERE/'evidence/S2.vtl').read_text()
    return reduce_s2(saved, 'body')


def setup(*initial):
    return reduce_s2(s2.migrate(s2.build_game.setup(*initial), 'setup'), 'setup')


def nes_source(key, physical=False, late=False):
    """C2/S3 actual NES input; preserve the #946 shell's caller and #959 fixed shell."""
    body = game()
    old = (s2.GAME/'nes.vtl').read_text()
    shell = (s2.U/'fixed/nes.vtl').read_text()
    with patch.object(nes_game, 'game', lambda: body), patch.object(nes_game, 'setup', setup):
        actual = nes_game.nes_source(key, physical, late)
    assert actual.startswith(body + old)
    return body + shell + actual[len(body + old):]
