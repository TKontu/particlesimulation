#!/usr/bin/env python3
"""Is every kernel of the base revision compiled to the same instructions with the tension control in the source? LLM-built.
usage: python3 same_kernels.py BASE.ptx NEW.ptx   (wcsph.ptx of the two release builds) -> same_kernels.json beside this file"""
import json, pathlib, re, sys


def kernels(p):
    t = pathlib.Path(p).read_text()
    parts = re.split(r"(?=^\.visible \.entry |^\s*// \.globl)", t, flags=re.M)
    out = {}
    for s in parts:
        m = re.match(r"\.visible \.entry (\w+)\(", s)
        if m:
            out[m[1]] = re.sub(r"(\$L__BB|__local_depot)\d+", r"\1", s[:s.rindex("}") + 1])  # labels are numbered through the whole file
    return out


a, b = kernels(sys.argv[1]), kernels(sys.argv[2])
assert "ps_surface_flags" in b and "ps_surface_flags" not in a, "not a base and a new build"
r = {"basis": "text of each kernel in the PTX file, running numbers in the names of labels and stack blocks left out", "kernels_of_the_base": len(a), "same": sorted(k for k in a if a[k] == b.get(k)), "changed": sorted(k for k in a if a[k] != b.get(k)), "new": sorted(set(b) - set(a))}
(pathlib.Path(__file__).parent / "same_kernels.json").write_text(json.dumps(r, indent=1) + "\n")
print(json.dumps(r, indent=1))
