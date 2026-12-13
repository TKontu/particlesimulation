#!/usr/bin/env python3
"""Every case of M1-035: three spacings, the assumption tests at 3 or 2 mm, and the 4 mm rehearsal. LLM-built (R25/A43).

usage: python3 -I make_cases.py REPO_ROOT SCHEME.json OUT_DIR [--tests-at 3|2] [--level-drop MM]
SCHEME.json holds the solver settings (block wcsph) of every case. --level-drop is near_wall_drop_mm of the base run, from verdict.py; without
it the level test is not written."""
import argparse, copy, json, pathlib, subprocess, sys, tempfile

BEHIND = 0.344                                            # back face of the base tank


def build(root, scheme, tests_at=3, drop=None):
    if "end_time_s" in scheme:
        sys.exit("the rules fix the end time (3 s, once to 5 s): use --end-time for shorter legs")
    with tempfile.TemporaryDirectory() as t:
        subprocess.run([sys.executable, "-I", str(root / "validation/runs/M1-050/make_cases.py"), str(root / "cases/splash_collector/splash_collector.json"), t], check=True)
        base = {f"{dp:g}": json.loads((pathlib.Path(t) / f"m1035_{dp:g}mm.json").read_text()) for dp in (3, 2, 1.5)}
    base["4"] = json.loads((root / "cases/splash_collector/splash_collector.json").read_text())
    base["4"]["scene"]["wcsph"]["end_time_s"] = 3.0
    for c in base.values():
        c["scene"]["wcsph"].update(scheme)
    out = {("rehearsal_4mm" if k == "4" else f"base_{k}mm"): c for k, c in base.items()}

    def test(name, change):
        c = copy.deepcopy(base[f"{tests_at}"])
        s = c["scene"]
        change(s, s["bodies"][0]["shape"]["cylinder"], s["bodies"][1]["shape"]["box"], s["circulation"])
        out[f"{name}_{tests_at}mm"] = c

    def width(w):
        return lambda s, disk, tank, circ: tank["size_m"].__setitem__(2, w)

    def length(v):
        def f(s, disk, tank, circ):                       # the front face with the window stays
            tank["size_m"][0], tank["centre_m"][0] = v, round(0.264 + v / 2, 6)
            circ["gauges"][1]["min_m"][0] = max(BEHIND, round(0.264 + v, 6))     # the gauge behind the tank must not reach into it
        return f

    def housing(s, disk, tank, circ):
        s["housing"]["size_m"] = [0.4, 0.26, 0.093]
        tank["size_m"] = [0.08, 0.26, 0.06]
        tank["centre_m"][1] = 0.13
        for p in (disk["centre_m"], tank["centre_m"], circ["window"]["centre_m"], circ["return"]["centre_m"]):
            p[2] = 0.0465
        for g in circ["gauges"]:
            g["max_m"][2] = 0.093

    def level(s, disk, tank, circ):
        # The level must be whole layers, the axis need not: raise the bath by whole layers, move the axis (and window, return) by the rest.
        want, dp = min(max(drop, 2.0), 4.0), tests_at
        layers = round(want / dp)
        s["fill_height_m"] = round(0.078 + layers * dp / 1e3, 6)
        for p in (disk["centre_m"], circ["window"]["centre_m"], circ["return"]["centre_m"]):
            p[1] = round(p[1] + (layers * dp - want) / 1e3, 7)

    for w in (60, 84):
        test(f"width{w}", width(w / 1e3))
    for v in (60, 90):
        test(f"length{v}", length(v / 1e3))
    test("noreturn", lambda s, disk, tank, circ: circ.pop("return"))
    test("housing", housing)
    if drop is not None:
        test("level", level)
    return out


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    for n in ("root", "scheme", "out"):
        a.add_argument(n, type=pathlib.Path)
    a.add_argument("--tests-at", type=int, choices=(3, 2), default=3)
    a.add_argument("--level-drop", type=float)
    a = a.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    for name, case in build(a.root.resolve(), json.loads(a.scheme.read_text()), a.tests_at, a.level_drop).items():
        (a.out / f"{name}.json").write_text(json.dumps(case, indent=1) + "\n")
        print(name + (": the solver refuses this one, see NOTES.md, Open for the planner" if name == "housing_3mm" else ""))
