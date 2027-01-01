"""Tests for the authoring-time limits, not checks on the NES audio path."""

import re
from run import source, validate


def table(k, values):
    return re.sub(
        r"(rom " + k + r" = \{)[^}]*", lambda m: m[1] + ",".join(str(i) for i in values), source
    )


def guard(s):
    try:
        validate(s)
    except AssertionError:
        return
    raise AssertionError("invalid score accepted")


validate(source)
for s in [
    source.replace("events = 32", "events = 0"),
    source.replace("events = 32", "events = 256"),
    table("length", [1] * 31),
    table("length", [1] * 31 + [0]),
    table("length", [1] * 31 + [256]),
    table("pitch", [9] * 32),
    table("pitch", [-1] * 32),
    table("period_hi", [0] * 8),
    table("period_hi", [8] * 9),
    table("period_lo", [0] * 9).replace(
        "rom period_hi = {2, 1, 1, 1, 1, 1, 0, 0, 0};",
        "rom period_hi = {0, 0, 0, 0, 0, 0, 0, 0, 0};",
    ),
]:
    guard(s)
print("10 invalid score controls rejected")
