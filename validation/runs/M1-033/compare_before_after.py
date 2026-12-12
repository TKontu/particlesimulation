#!/usr/bin/env python3
"""cases/tank_drain with the binary before and after the change: compare_before_after.py RAW_DIR -> before_after.json.
Every record value must be equal except revision, clock, speed, memory and paths; the frame files must be byte-identical."""
import hashlib, json, pathlib, sys

raw = pathlib.Path(sys.argv[1])
TOP = ("code_revision", "unix_time_s", "elapsed_wall_time_s", "device")
SUB = ("wall_time_s", "performance", "device_memory")


def strip(p):
    r = json.loads(p.read_text())
    for k in TOP:
        r.pop(k)
    for k in SUB:
        r["tank_drain"].pop(k)
    return r


out = {}
for c in ("q55", "flood"):
    a, b = (json.loads((raw / f"ba_{v}_{c}.json").read_text()) for v in ("base", "smoke"))
    sa, sb = strip(raw / f"ba_base_{c}.json"), strip(raw / f"ba_smoke_{c}.json")
    fa, fb = ({f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted((raw / f"ba_{v}_{c}").glob("*.csv"))} for v in ("base", "smoke"))
    out[f"tank_drain_{c}"] = dict(end_time_s=a["case"]["wcsph"]["end_time_s"], steps=[a["tank_drain"]["steps"], b["tank_drain"]["steps"]],
                                  drained=[r["tank_drain"]["ledger"]["state"]["drained"] for r in (a, b)], verdict=[r["tank_drain"]["verdict"] for r in (a, b)],
                                  revision=[a["code_revision"], b["code_revision"]], record_identical=sa == sb, frames=len(fa),
                                  frames_identical=len(fa) > 0 and fa == fb, excluded=list(TOP + SUB))
(pathlib.Path(__file__).parent / "before_after.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out, indent=1))
