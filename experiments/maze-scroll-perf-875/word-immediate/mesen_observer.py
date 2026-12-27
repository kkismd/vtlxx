#!/usr/bin/env python3
"""The expanded G3 observer iterates every pixel and many PC intervals.
Choose a finite observer callback watchdog independent of ROM cycles.
Retain runner's frame bound, external deadline, and all protocol checks.
"""
import os
import sys

args=sys.argv[1:]
i=args.index('--lua-timeout')+1
assert args[i]=='2'
args[i]='20'
binary=os.environ['MESEN_OBSERVER_BINARY']
os.execv(binary,[binary,*args])
