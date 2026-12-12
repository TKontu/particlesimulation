#!/usr/bin/env python3
"""Run the before/after set of one scheme setting: hydrostatic, Couette, tank and dam break. LLM-built (M1-037). See README.md.

Usage: run_set.py DIR --binary BIN [--set OPTION=VALUE ...] [--draws N] [--dam dp5_c80|dp5_c50] [--dam-end-time S] [--smoke] [--write-only]
       run_set.py --check      a stand-in solver with known outcomes; no device

Needs CUDA_VISIBLE_DEVICES from a gq lease. Runs go one after another. DIR (must be new) gets setting.json and, per run, NAME.case.json, NAME.json
(run record, or a stop record if the solver left none), NAME.log and, for the dam break, NAME.csv.
"""
import argparse, hashlib, json, math, os, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
# The scheme options of M1-032 with their "off" value. Every case states all of them, so a set does not depend on the solver's defaults.
OPTIONS = {"riemann_dissipation_limiter": False, "riemann_dissipation_factor": None, "density_diffusion_delta": 0.0, "particle_shifting": 0.0, "wall_pressure": "pair",
           "wall_acceleration_pressure": False, "wall_pressure_non_negative": False, "tensile_pressure_floor_pa": None,
           "wall_density_prescribed_velocity": False}
REGRESSIONS = {"hydrostatic": "cases/hydrostatic/tank_h40.json", "couette": "cases/couette/couette.json",
               "tank_q55": "cases/tank_drain/tank_drain_q55.json", "tank_flood": "cases/tank_drain/tank_drain_flood.json"}
DAM_CASES = ROOT / "validation/runs/M1-021/cases"
DRAWS = {"dp5_c80": ("nom", "p1e-6", "m1e-6", "p1e-5", "m1e-5", "p1.4e-5", "m1.4e-5"), "dp5_c50": ("nom", "p1e-6", "m1e-6", "p1e-5", "m1e-5", "p2e-5", "m2e-5")}


def inner(case):
    """(stage, case block) of a case file; the hydrostatic tank has no block name."""
    for k in ("couette", "tank_drain", "dam_break"):
        if k in case:
            return k, case[k]
    return "hydrostatic", case


def option(text):
    k, _, v = text.partition("=")
    try:
        v = json.loads(v)
    except ValueError:
        pass
    number = isinstance(v, (int, float)) and not isinstance(v, bool)
    good = {"wall_pressure": v in ("pair", "adami"), "tensile_pressure_floor_pa": v is None or number,
            "riemann_dissipation_factor": v is None or number and v > 0}.get(k, isinstance(v, bool) if isinstance(OPTIONS.get(k), bool) else number)
    if k not in OPTIONS or not good:
        raise SystemExit(f"not a scheme option or value: {text}; options: {OPTIONS}")
    return k, v


def dam_end_time(block, draw, target):
    """M1-021's rule: half a step before a whole number of steps, so a small change of the end time changes dt and not the step count."""
    w = block["wcsph"]
    dt = w["cfl"] * w["h_ratio"] * block["spacing_m"] / (1.1 * block["sound_speed_m_s"])
    eps = 0.0 if draw == "nom" else float(draw[1:]) * (1 if draw[0] == "p" else -1)
    return (math.ceil(target / dt + 0.5) - 0.5) * dt * (1.0 + eps)


def make_cases(options, dam, draws, end_time, smoke):
    """run name -> case"""
    out = {n: json.loads((ROOT / p).read_text()) for n, p in REGRESSIONS.items()}
    for d in DRAWS[dam][:1 if smoke else draws]:
        c = out[f"dam_break_{d}"] = json.loads((DAM_CASES / f"{dam}_{d}.json").read_text())
        if end_time:
            c["dam_break"]["wcsph"]["end_time_s"] = dam_end_time(c["dam_break"], d, end_time)
    for c in out.values():
        stage, b = inner(c)
        b["wcsph"].update(options)
        if smoke:
            b["wcsph"]["end_time_s"] = 0.02
            if stage == "couette":
                b.update(ramp_s=0.01, average_from_s=0.01)
            if stage == "tank_drain":
                b["steady"]["window_s"] = 0.01
    return out


def run_one(binary, d, name, case):
    """One solver run in directory d. The solver writes no record when it stops early (guard, overflow), so a stop record is left instead."""
    stage, block = inner(case)
    cmd = [str(binary), "run", f"{name}.case.json", "--out", f"{name}.json"] + (["--csv", f"{name}.csv"] if stage == "dam_break" else [])
    t = time.monotonic()
    with open(d / f"{name}.log", "w") as log:
        rc = subprocess.run(cmd, cwd=d, stdout=log, stderr=subprocess.STDOUT, env={**os.environ, "CUDA_DEVICE_ORDER": "PCI_BUS_ID"}).returncode
    rec = d / f"{name}.json"
    if rec.exists():
        return f"exit {rc}, record written"
    lines = (d / f"{name}.log").read_text(errors="replace").splitlines()
    why = next((x for x in reversed(lines) if x.startswith("error")), f"exit code {rc}, no error line")
    rec.write_text(json.dumps({"schema": "scheme_change.stop_record.v1", "stage": stage, "stopped": True, "exit_code": rc, "reason": why,
                               "elapsed_wall_time_s": round(time.monotonic() - t, 1), "case": block}, indent=1) + "\n")
    return f"STOPPED: {why}"


def run_set(a):
    d = Path(a.dir)
    device = os.environ.get("CUDA_VISIBLE_DEVICES", "")
    if not a.write_only and (not device.strip() or "," in device or device.strip() == "-1"):
        raise SystemExit("refused: CUDA_VISIBLE_DEVICES must name one leased device; start this with gq run")
    if (d / "setting.json").exists():
        raise SystemExit(f"refused: {d} already holds a set; old and new records must not mix")
    if not 1 <= a.draws <= len(DRAWS[a.dam]):
        raise SystemExit(f"--draws takes 1 to {len(DRAWS[a.dam])}")
    options = {**OPTIONS, **dict(option(x) for x in a.set)}
    if options["riemann_dissipation_factor"] is not None and not options["riemann_dissipation_limiter"]:
        raise SystemExit("refused: riemann_dissipation_factor has no effect without riemann_dissipation_limiter=true")
    binary = None if a.write_only else Path(a.binary).resolve()
    digest = binary and hashlib.sha256(binary.read_bytes()).hexdigest()
    cases = make_cases(options, a.dam, a.draws, a.dam_end_time, a.smoke)
    d.mkdir(parents=True, exist_ok=True)
    runs = []
    for n, c in cases.items():
        (d / f"{n}.case.json").write_text(json.dumps(c, indent=1) + "\n")
        runs.append({"run": n, "record": f"{n}.json", **({"history": f"{n}.csv"} if "dam_break" in c else {})})
    (d / "setting.json").write_text(json.dumps({"name": d.name, "options": options, "smoke": a.smoke, "binary_sha256": digest, "runs": runs}, indent=1) + "\n")
    for n, c in cases.items():
        print(n, "case written" if a.write_only else run_one(binary, d, n, c), flush=True)


FAKE = '''#!{python}
import json, sys, pathlib
a = sys.argv; name = a[2].removesuffix(".case.json"); out = pathlib.Path(a[a.index("--out") + 1])
lock = pathlib.Path("lock"); assert not lock.exists(), "two at a time"; lock.touch()
json.load(open(a[2]))
if "--csv" in a: pathlib.Path(a[a.index("--csv") + 1]).write_text("t_s,front_x_m\\n0,0.6\\n")
stop = name == "tank_q55"
print("error: max |u| exceeds 0.1 c0" if stop else "fine")
if not stop: out.write_text("{{}}")
lock.unlink(); sys.exit(name in ("tank_q55", "couette"))
'''


def refused(f):
    try:
        f()
    except SystemExit:
        return True
    return False


def check():
    old = os.environ.pop("CUDA_VISIBLE_DEVICES", None)
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        fake = t / "solver"
        fake.write_text(FAKE.format(python=sys.executable))
        fake.chmod(0o755)
        args = lambda name, *x: parser().parse_args([str(t / name), "--binary", str(fake), *x])
        for bad in (None, "", "0,1", "-1"):
            if bad is not None:
                os.environ["CUDA_VISIBLE_DEVICES"] = bad
            assert refused(lambda: run_set(args("none"))) and not (t / "none").exists(), bad
        os.environ["CUDA_VISIBLE_DEVICES"] = "0"
        for bad in ("particle_shifting=yes", "wall_pressure=mirror", "riemann_dissipation_limiter=1", "wall_density_prescribed_velocity=1", "riemann_dissipation_factor=0", "riemann_dissipation_factor=6", "h_ratio=1.3"):
            assert refused(lambda: run_set(args("none", "--set", bad))), bad
        run_set(args("a", "--set", "density_diffusion_delta=0.1", "--set", "wall_pressure=adami", "wall_density_prescribed_velocity=true",
                     "riemann_dissipation_limiter=true", "riemann_dissipation_factor=6", "--draws", "2"))  # repeated --set adds up
        m = json.loads((t / "a/setting.json").read_text())
        assert [r["run"] for r in m["runs"]] == [*REGRESSIONS, "dam_break_nom", "dam_break_p1e-6"] and not m["smoke"]
        assert m["options"] == {**OPTIONS, "density_diffusion_delta": 0.1, "wall_pressure": "adami", "wall_density_prescribed_velocity": True,
                                "riemann_dissipation_limiter": True, "riemann_dissipation_factor": 6}
        for r in m["runs"]:
            block = inner(json.loads((t / "a" / f"{r['run']}.case.json").read_text()))[1]
            assert {k: block["wcsph"][k] for k in OPTIONS} == m["options"]
            stopped = json.loads((t / "a" / r["record"]).read_text()).get("stopped", False)
            assert stopped == (r["run"] == "tank_q55"), r  # a failed acceptance (couette, exit 1 with a record) is not a stop
        assert "exceeds 0.1 c0" in json.loads((t / "a/tank_q55.json").read_text())["reason"]
        assert refused(lambda: run_set(args("a")))
        run_set(args("s", "--smoke"))
        m = json.loads((t / "s/setting.json").read_text())
        assert m["smoke"] and len(m["runs"]) == 5
        assert all(inner(json.loads((t / "s" / f"{r['run']}.case.json").read_text()))[1]["wcsph"]["end_time_s"] == 0.02 for r in m["runs"])
    os.environ.pop("CUDA_VISIBLE_DEVICES")
    if old is not None:
        os.environ["CUDA_VISIBLE_DEVICES"] = old
    for g, draws in DRAWS.items():  # the end-time rule gives M1-021's committed cases
        for x in draws:
            b = json.loads((DAM_CASES / f"{g}_{x}.json").read_text())["dam_break"]
            assert dam_end_time(b, x, 0.56) == b["wcsph"]["end_time_s"], (g, x)
    print("check passed")


def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("dir", nargs="?"); p.add_argument("--binary")
    p.add_argument("--set", nargs="*", action="extend", default=[], metavar="OPTION=VALUE", help=f"options left out are off: {OPTIONS}")
    p.add_argument("--draws", type=int, default=3, help="dam-break runs with slightly different dt (M1-021)")
    p.add_argument("--dam", choices=DRAWS, default="dp5_c80"); p.add_argument("--dam-end-time", type=float, help="seconds, default 0.56 as in M1-021")
    p.add_argument("--smoke", action="store_true", help="0.02 s per flow, one draw; never counted as a pass"); p.add_argument("--write-only", action="store_true", help="write the cases, run nothing")
    p.add_argument("--check", action="store_true")
    return p


if __name__ == "__main__":
    a = parser().parse_args()
    if a.check:
        check()
    elif a.dir and (a.binary or a.write_only):
        run_set(a)
    else:
        parser().error("give DIR and --binary (or --write-only), or --check")
