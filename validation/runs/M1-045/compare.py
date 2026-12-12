#!/usr/bin/env python3
"""Binary before and after M1-045: compare.py RAW_DIR -> summary.json. RAW_DIR/{base,head} hold CASE.json, CASE.log and frames CASE/.
Cases without shifting in the box tank, and the slot tank, must be identical: every record value except revision, clock, speed,
memory, and byte-identical frames. Box-tank cases with shifting must close the ledger on every step and lose no particle."""
import csv, hashlib, json, pathlib, sys

raw = pathlib.Path(sys.argv[1])
TOP = ("code_revision", "unix_time_s", "elapsed_wall_time_s", "device")
SUB = ("wall_time_s", "performance", "device_memory")
V = ("base", "head")


def load(v, c):
    p = raw / v / f"{c}.json"
    return json.loads(p.read_text()) if p.exists() else None


def strip(r):
    return {k: ({a: b for a, b in w.items() if a not in SUB} if k == "tank_drain" else w) for k, w in r.items() if k not in TOP}


def frames(v, c):
    return {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted((raw / v / c).glob("*.csv"))}


def below(v, c, plane):
    """Active particles below the outlet plane in each frame."""
    out = {}
    for f in sorted((raw / v / c).glob("*.csv")):
        rows = csv.DictReader(l for l in f.read_text().splitlines() if not l.startswith("#"))
        out[f.stem] = sum(float(r["z"]) < plane for r in rows)
    return out


out = {"identical_cases": {}, "shifting_cases": {}}
for c in ("tank_drain_q55", "tank_drain_flood", "slot_n05"):
    r = [load(v, c) for v in V]
    f = [frames(v, c) for v in V]
    t = [x["tank_drain"] for x in r]
    out["identical_cases"][c] = dict(
        end_time_s=t[0]["params"]["end_time_s"], revision=[x["code_revision"] for x in r], steps=[x["steps"] for x in t],
        drained=[x["ledger"]["state"]["drained"] for x in t], verdict=[x["verdict"] for x in t],
        record_identical=strip(r[0]) == strip(r[1]), frames=len(f[0]), frames_identical=len(f[0]) > 0 and f[0] == f[1], excluded=list(TOP + SUB))
for c in ("shift_q70_f32", "opt_q70_f32", "opt_q85_fill80"):
    case = json.loads((pathlib.Path(__file__).parent / "cases" / f"{c}.json").read_text())["tank_drain"]
    d = out["shifting_cases"][c] = {}
    for v in V:
        r, e = load(v, c), [l for l in (raw / v / f"{c}.log").read_text().splitlines() if l.startswith("error")]
        x = d[v] = dict(below_outlet_plane_by_frame=below(v, c, case["outlets"][0]["centre_m"][2]), error=e[0] if e else None)
        if r:
            s = r["tank_drain"]["ledger"]["state"]
            x.update(revision=r["code_revision"], steps=r["tank_drain"]["steps"], ledger_closes_every_step=r["tank_drain"]["ledger"]["closes_every_step"],
                     **{k: s[k] for k in ("steps_checked", "steps_not_closing", "max_abs_residual", "emitted", "drained", "active", "max_escaped")},
                     integrity_pass=r["tank_drain"]["acceptance"]["pass"])
a = all(x["record_identical"] and x["frames_identical"] for x in out["identical_cases"].values())
b = all(x["head"].get("integrity_pass") and x["head"]["ledger_closes_every_step"] and x["head"]["max_escaped"] == 0
        and x["head"]["steps_checked"] == x["head"]["steps"] and not any(x["head"]["below_outlet_plane_by_frame"].values()) for x in out["shifting_cases"].values())
out["pass"] = dict(identical=a, shifting=bool(b))
(pathlib.Path(__file__).parent / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out, indent=1))
