#!/usr/bin/env python3
"""M1-080 (LLM-built): do the kernels of two PTX files compile to the same code, apart from the running numbers in labels and local names? usage: same_kernels.py BEFORE.ptx AFTER.ptx"""
import re, sys


def entries(path):
    text = re.sub(r"//.*", "", open(path).read())
    parts = re.split(r"(?=\.visible \.entry )", text)[1:]
    return {re.match(r"\.visible \.entry (\w+)", p)[1]: re.sub(r"\$L__BB\d+_|__local_depot\d+", "L", p).strip() for p in parts}


a, b = map(entries, sys.argv[1:3])
print(f"{len(a)} kernels before, {len(b)} after; new: {sorted(set(b) - set(a))}; gone: {sorted(set(a) - set(b))}; changed: {[k for k in a if k in b and a[k] != b[k]]}")
