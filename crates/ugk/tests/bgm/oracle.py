"""Independent cumulative tick oracle; timers and durations, not driver indices."""

import bisect
from itertools import accumulate

demo = [
    (604, 18),
    (359, 6),
    (403, 12),
    (None, 6),
    (268, 18),
    (319, 12),
    (479, 6),
    (403, 24),
    (None, 6),
    (359, 12),
    (239, 18),
    (268, 6),
    (403, 12),
    (None, 12),
    (604, 18),
    (319, 6),
    (359, 12),
    (201, 18),
    (None, 6),
    (239, 12),
    (319, 6),
    (359, 18),
    (479, 18),
    (None, 6),
    (403, 12),
    (268, 6),
    (179, 18),
    (201, 12),
    (319, 6),
    (None, 6),
    (359, 18),
    (479, 24),
]
fixture = [(510, 1), (510, 255), (None, 30), (254, 60), (None, 20), (126, 90)]


def expected(score, n):
    ends = list(accumulate(d for t, d in score))
    tick = (n - 1) % ends[-1]
    i = bisect.bisect(ends, tick)
    if tick != (0 if i == 0 else ends[i - 1]):
        return "hold", ""
    timer = score[i][0]
    wrap = "-wrap" if i == len(score) - 1 else ""
    return (
        "rest" if timer is None else "note"
    ) + wrap, "4000:b0" if timer is None else "4000:b0,4002:%02x,4003:%02x,4000:b8" % (
        timer % 256,
        timer // 256,
    )
