#!/usr/bin/env python3
"""Premise 2: does the changed runner, with no setting changed, repeat the stored run? check.py RAW_OF_M1_085/long RESUMED_RUN ... -> resume_check.json; exit 1 if anything differs. LLM-built."""
import json, pathlib, struct, sys

long = pathlib.Path(sys.argv[1])
a, out = json.loads((long / "record.json").read_text()), {}
for d in map(pathlib.Path, sys.argv[2:]):
    b = json.loads((d / "record.json").read_text())
    s, same = b["resumed_from"], {}
    t0, t1 = s["time_s"], b["end_time_s"]
    for k in ("case", "dt_s", "steps"):
        same[k] = a[k] == b[k]
    rows = {}
    for k in ("umax", "disk", "flow"):
        old = [r for r in a[k] if t0 - 1e-12 <= r[0] <= t1 + 1e-12]
        new = [r for r in b[k] if r[0] <= t1 + 1e-12]
        rows[k], same[k] = len(old), len(old) > 0 and old == new
    same["excluded"] = [r for r in a["excluded"] if s["step"] < r[0] <= b["steps_done"]] == [r for r in b["excluded"] if r[0] > s["step"]]
    time = lambda p: struct.unpack("<d", p.read_bytes()[8:16])[0]
    want = [p for p in sorted(long.glob("state_*.bin")) if t0 + 1e-12 < time(p) <= t1 + 1e-12]
    files = {p.name: (d / p.name).exists() and (d / p.name).read_bytes() == p.read_bytes() for p in want}
    same["no_other_states"] = sorted(p.name for p in d.glob("state_*.bin")) == [p.name for p in want]
    out[d.name] = dict(agrees=all(same.values()) and all(files.values()) and len(files) > 0 and s["setting"] == "none", setting=s["setting"], from_step=s["step"], to_step=b["steps_done"], from_s=t0, to_s=t1, rows_compared=rows, states=files, same=same, stopped=b["stopped"], device_s=b["elapsed_s"])
(pathlib.Path(__file__).resolve().parent / "resume_check.json").write_text(json.dumps(dict(note="LLM-built. The stored run of M1-085 done again for two short stretches with the runner of this item and no setting changed; compared bit for bit.", runs=out), indent=1) + "\n")
print(json.dumps(out, indent=1))
sys.exit(not all(r["agrees"] for r in out.values()))
