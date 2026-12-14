#!/usr/bin/env python3
"""Does the resumed run repeat the first one? check.py M1_081_RUN RESUMED_RUN -> resume_check.json; exit 1 if anything differs. LLM-built.
Both runs end at 0.30 s; the resumed one starts from the full state at step 36670."""
import json, pathlib, struct, sys

first, again = (pathlib.Path(a) for a in sys.argv[1:3])
a, b = (json.loads((d / "record.json").read_text()) for d in (first, again))
start = b["resumed_from"]


def full(p):
    raw = p.read_bytes()
    n = struct.unpack("<Q", raw[12:20])[0]
    head = json.loads(raw[20:20 + n])
    head.pop("saved_by")                                                               # card and clock time
    return head, raw[20 + n:-8]


later = lambda r, k, t0: [q for q in r[k] if q[0] >= t0 - 1e-12]
t0 = start["step"] * a["dt_s"]
same = {k: a[k] == b[k] for k in ("case", "dt_s", "steps", "steps_done", "end_time_s", "stopped", "ledger", "excluded", "first_exceed_slot_and_step", "ledger_closes_every_step", "initial_particles")}
rows = {}
for k in ("umax", "disk", "flow"):
    old = later(a, k, t0)
    rows[k], same[k] = len(old), old == b[k] and len(old) > 0
states = [p.name for p in sorted(first.glob("state_*.bin")) if struct.unpack("<d", p.read_bytes()[8:16])[0] > t0 + 1e-12]
files = {n: (again / n).exists() and (first / n).read_bytes() == (again / n).read_bytes() for n in [*states, "frame_4.csv"]}
same["no_other_states"] = sorted(p.name for p in again.glob("state_*.bin")) == states
last = "full.state_0000043999.bin"
(h, x), (i, y) = full(first / last), full(again / last)
same["last_full_state_header"], same["last_full_state_arrays"] = h == i, x == y
ok = all(same.values()) and all(files.values()) and len(states) > 0
out = dict(note="LLM-built. The run of M1-081 from step 36670 to 0.30 s, done again from its full state; everything compared bit for bit.", agrees=ok, resumed_from=start, rows_compared=rows,
           states_and_frame_compared=len(files), states_and_frame_identical=sum(files.values()), differing=[k for k, v in (same | files).items() if not v], same=same, excluded=b["ledger"]["excluded"], excluded_after_the_resume=b["ledger"]["excluded"] - start["excluded"], ms_per_step=1e3 * b["elapsed_s"] / (b["steps_done"] - start["step"]))
(pathlib.Path(__file__).resolve().parent / "resume_check.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out, indent=1))
sys.exit(not ok)
