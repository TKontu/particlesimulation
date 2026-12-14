#!/usr/bin/env python3
"""Added after the run, no role in the verdict: extra.py M1_081_RUN LONG_RUN (other arguments as analyse.py) -> extra.json. LLM-built.
The fit of the rules from other start times, and the spread of the bath over time."""
import json, math, pathlib, sys, tempfile

here = pathlib.Path(__file__).resolve().parent
src = (here / "analyse.py").read_text()
G = {"__file__": str(here / "analyse.py"), "__name__": "x"}
exec(src.split("\n# ---- limits over the later part")[0], G)                           # definitions and the joined record
np, t, dt, end, n0, first, long, files, num, brentq = (G[k] for k in "np t dt end n0 first long files num brentq".split())
fit = src.split("# ---- the rate and its trend, from 0.30 s\n")[1].split("    r = N / span\n")[0]
fits = {}
for start in (0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5):
    exec(fit, v := dict(np=np, math=math, t=t, T0=start, end=end, num=num, brentq=brentq, Z=G["Z"], rate=None))
    fits[f"from_{start:.2f}_s"] = dict(excluded=v["N"], error_multiplied_by=num(v["wide"], 3), rate_at_the_end_over_that_at_the_start=[num(q, 3) for q in v["ratio"]], by_the_rule=v["word"])
G["centre"]("2mm")
with tempfile.TemporaryDirectory() as tmp:
    d = pathlib.Path(tmp) / "all_2mm"
    d.mkdir()
    for k, f in enumerate([*files(first.parent, first.name), *[q for q in files(long.parent, long.name) if q.stem != "state_060"]]):
        (d / f"state_{k:03d}.bin").symlink_to(f)
    b = G["A"]["bath"](d.parent, "all_2mm")
over = b[b[:, 3] > 0.02, 0]
out = dict(note="LLM-built. Added after the run, no role in the verdict.", trend_by_start_of_the_fit=fits,
           spread=dict(first_above_2_percent_s=num(over[0]) if len(over) else None, by_50_ms=[[num(q[0], 3), num(q[3], 3)] for q in b[::10]]))
(here / "extra.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out))
