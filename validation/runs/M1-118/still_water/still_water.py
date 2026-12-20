#!/usr/bin/env python3
"""Which option of the locked scheme keeps the still water of tank_h40 in motion (M1-118, step 3). LLM-built (R26/A66), not expert-reviewed.

  still_water.py prepare TOOL OUT [--dry-run]   no card: check the tool, write the twelve case files to OUT and let the tool read each of them
  still_water.py runs OUT [--dry-run]           in a gq lease on GPU 2 or 4: the twelve runs, one after the other
  still_water.py judge OUT [--record FILE]      no card: the answer by RULES.md, and where the fast particles are; OUT/result.json and OUT/table.md
queue_still_water.sh calls the three in turn. TOOL: the program of the folder watch. FILE: the record of tank_h40 that the run locked must repeat.

No time is judged, so the runs may share their card. They pass or fail no case of the small set.

Exit: 0 an option is named, or it is more than one; 1 it cannot be told; 2 wrong call or OUT exists; 4 wrong tool or case; 7 no lease or wrong card."""
import argparse, copy, csv, json, math, os, pathlib, shutil, signal, statistics, subprocess, sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
SET = HERE.parents[2] / "metrics/small_set"
sys.path.insert(0, str(SET))
import judges, run
from run import need

CARDS = ("2", "4")
TIME_LIMIT_S = 900                                                                           # one in double precision takes about 5 min: 105 s for a third of the steps (M1-099)
RECORD = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118/file_cases_first_run/files/tank_h40/record.json")
AFTER_S, LIMIT_M_S, FACTOR, MOST_SPREAD = 1.0, 0.00990454, 4.0, 2.0                          # RULES.md

# What an option is called here, and its settings in the locked scheme and in still_both_neworder of M1-099. Settings that the program accepts only
# together are one option.
OPTIONS = {
    "corner push": ({"wall_map_corner_exact_normal": True}, {"wall_map_corner_exact_normal": False}),
    "shift at walls": ({"shift_wall_tangent_exact_normal": True, "shift_wall_tangent_symmetric": False}, {"shift_wall_tangent_exact_normal": False, "shift_wall_tangent_symmetric": True}),
    "density reset": ({"density_reset_interval_steps": 100, "density_reset_relaxation": 0.02, "density_reset_two_sided": True, "wall_map_ksum_lattice": True},
                      {"density_reset_interval_steps": 0, "density_reset_relaxation": 1.0, "density_reset_two_sided": False, "wall_map_ksum_lattice": False}),
    "density diffusion": ({"density_diffusion_delta": 0.1}, {"density_diffusion_delta": 0.0}),
    "inward damping": ({"wall_map_inward_damping": False}, {"wall_map_inward_damping": True}),
}
# Differences that get no run, with the reason (RULES.md).
NOT_RUN = {
    "single precision": ({"precision": "f32"}, {"precision": "f64"}),
    "guard": ({"wall_map_guard": True}, {"wall_map_guard": False}),
    "dissipation along the normal": ({"wall_dissipation_normal_only": True}, {"wall_dissipation_normal_only": False}),
    "tension floor": ({"tensile_pressure_floor_pa": -100000.0}, {"tensile_pressure_floor_pa": None}),
}
# Run: (set it starts from, option that is switched to the other set, order of the particles in memory).
RUNS = {
    "locked": ("locked", None, 0), "locked_order_1": ("locked", None, 1), "locked_order_2": ("locked", None, 2), "m1_099": ("m1_099", None, 0),
    "locked_without_corner_push": ("locked", "corner push", 0), "locked_with_m1_099_shift": ("locked", "shift at walls", 0), "locked_without_density_reset": ("locked", "density reset", 0),
    "locked_without_density_diffusion": ("locked", "density diffusion", 0), "locked_with_inward_damping": ("locked", "inward damping", 0),
    "m1_099_with_corner_push": ("m1_099", "corner push", 0), "m1_099_with_locked_shift": ("m1_099", "shift at walls", 0), "m1_099_with_density_reset": ("m1_099", "density reset", 0),
}
LOCKED, OLD = ("locked", "locked_order_1", "locked_order_2"), "m1_099"


def cases():
    """The case file of each run. Geometry, liquid and run controls are those of tank_h40 in all of them."""
    s = run.load_set()
    locked = json.loads((run.ROOT / "cases/hydrostatic/tank_h40.json").read_text())
    locked["wcsph"].update(run.scheme_of(s))
    old = copy.deepcopy(locked)
    for there, here in ({**OPTIONS, **NOT_RUN}).values():
        need(all(locked["wcsph"][k] == v for k, v in there.items()), 4, f"the locked scheme no longer has {there}")
        old["wcsph"].update(here)
    out = {}
    for name, (start, option, _) in RUNS.items():
        case = copy.deepcopy(locked if start == "locked" else old)
        if option:
            case["wcsph"].update(OPTIONS[option][start == "locked"])
        out[name] = case
    return out


def tool_command(tool, out, name):
    return [str(tool), str(out / f"cases/{name}.json"), str(out / name), str(RUNS[name][2])]


def prepare(tool, out, dry):
    if dry:
        print("cp", tool, out / "program")
        for name, case in cases().items():
            print(f"# {name}: {RUNS[name][0]}" + (f", only {RUNS[name][1]} from the other set: {json.dumps(OPTIONS[RUNS[name][1]][RUNS[name][0] == 'locked'])}" if RUNS[name][1] else f", order of the particles {RUNS[name][2]}"))
            print(out / "program", out / f"cases/{name}.json", "--check")
        return 0
    need(not os.path.lexists(out), 2, f"{out} exists; nothing is written over")
    need(run.ROOT not in out.resolve().parents, 2, f"{out} lies in the repository; raw output stays outside git")
    need(tool.is_file() and os.access(tool, os.X_OK), 4, f"{tool} is no program")
    made = cases()
    (out / "cases").mkdir(parents=True)
    shutil.copy(tool, out / "program")
    revisions, files = set(), {}
    for name, case in made.items():
        p = out / f"cases/{name}.json"
        p.write_text(json.dumps(case, indent=1) + "\n")
        r = subprocess.run([str(out / "program"), str(p), "--check"], env={**os.environ, "CUDA_VISIBLE_DEVICES": ""}, capture_output=True, text=True, timeout=300)
        need(r.returncode == 0, 4, f"the program refuses {name}: {r.stderr.strip()[-400:]}")
        q = json.loads(r.stdout)
        need((q["particles"], q["steps"]) == (16000, 24653), 4, f"{name} has {q['particles']} particles and {q['steps']} steps, not those of tank_h40")
        revisions.add(q["code_revision"])
        files[name] = run.sha256(p)
    (revision,) = revisions
    need(revision != "unknown" and not revision.endswith("-dirty"), 4, f"the program was built from {revision}: uncommitted changes or no revision")
    (out / "run.json").write_text(json.dumps({"mode": "still water", "revision": revision, "sha256": {"program": run.sha256(out / "program"), **files}}, indent=1) + "\n")
    print(f"{len(made)} cases accepted by the program of {revision}")
    return 0


def check_card():
    """A leased card that this work may use. Other processes on it are allowed."""
    need(os.environ.get("GQ_LEASE"), 7, "no gq lease: start this with queue_still_water.sh")
    card = os.environ.get("CUDA_VISIBLE_DEVICES", "")
    need(card in CARDS, 7, f"CUDA_VISIBLE_DEVICES is '{card}', only GPU {' or '.join(CARDS)}")
    want = run.load_set()["device"]
    r = subprocess.run(["nvidia-smi", "-i", card, "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True, timeout=60)
    need(r.returncode == 0 and r.stdout.strip() == want, 7, f"card {card} is '{r.stdout.strip()}', not an {want}")


def runs(out, dry):
    if dry:
        for name in RUNS:
            print(*tool_command(out / "program", out, name), ">", out / name / "run.log", "2>&1")
        return 0
    need((out / "run.json").is_file(), 2, f"{out} holds no case files: call prepare first")
    need(not any((out / name).exists() for name in RUNS), 2, f"{out} holds runs; nothing is written over")
    check_card()
    was = json.loads((out / "run.json").read_text())["sha256"]                                # the lease may come hours later
    need(was == {"program": run.sha256(out / "program"), **{n: run.sha256(out / f"cases/{n}.json") for n in RUNS}}, 4, "program or case changed since prepare")
    for name in RUNS:
        (out / name).mkdir()
        with open(out / name / "run.log", "w") as log:
            p = subprocess.Popen(tool_command(out / "program", out, name), stdout=log, stderr=subprocess.STDOUT, env={**os.environ, "CUDA_DEVICE_ORDER": "PCI_BUS_ID"})
            try:
                end = f"exit {p.wait(TIME_LIMIT_S)}"
            except subprocess.TimeoutExpired:
                end = f"over the time limit of {TIME_LIMIT_S} s"
            finally:
                if p.poll() is None:
                    p.terminate()
                    try:
                        p.wait(10)
                    except subprocess.TimeoutExpired:
                        p.kill()
                        p.wait()
        (out / name / "end.txt").write_text(end + "\n")
        print(f"{name}: {end}", flush=True)
    return 0


# ---- judging

ZONES = ("inside", "one wall", "edge", "corner")


def zone(x, case):
    """How many of the five walls lie within the reach of the sums, 3 spacings: none, one, two (an edge) or three (a corner)."""
    near = 3 * case["spacing_m"]
    d = np.column_stack([x[:, 0], case["tank_length_x_m"] - x[:, 0], x[:, 1], case["tank_width_y_m"] - x[:, 1], x[:, 2]])
    return (d < near).sum(1)


# The record names every option, except these at these values: the program leaves them out there (serde, skip_serializing_if, in wcsph.rs).
LEFT_OUT = {**dict.fromkeys(("shift_tangent_at_walls", "shift_wall_tangent_symmetric", "shift_wall_tangent_exact_normal", "density_reset_two_sided", "exact_wall_map", "wall_map_guard", "wall_map_inward_damping",
                             "wall_map_ksum_lattice", "wall_map_corner_exact_normal", "tension_control"), False), "density_reset_relaxation": 1.0, "density_follows_shift": "none", "scheme_profile": None}


def same_case(asked, recorded):
    """Whether a record is of the case that was asked for: every setting of the case file, around and inside the block wcsph."""
    missing, block = object(), recorded.get("wcsph", {})
    return all(recorded.get(k, missing) == v for k, v in asked.items() if k != "wcsph") and all(block.get(k, LEFT_OUT.get(k, missing)) == v for k, v in asked["wcsph"].items())


def read_run(out, name, revision, order=None):
    """Figures of one run; status done only for a whole run of this program. order: of the particles in memory, for a run that is not in RUNS."""
    d, bad = out / name, lambda status, why: {"run": name, "status": status, "why": why}
    if not (d / "end.txt").exists():
        return bad("missing", "not run")
    end = (d / "end.txt").read_text().strip()
    if not (d / "result.json").exists():
        log = (d / "run.log").read_text(errors="replace").strip()
        return bad("stopped", f"{end}: {log.splitlines()[-1][-300:] if log else 'no output'}")
    r = json.loads((d / "result.json").read_text())
    if r["stopped"] or r["steps_done"] != r["steps"] or end != "exit 0":
        return bad("stopped", f"{r['steps_done']} of {r['steps']} steps, {end}: {r['stopped']}")
    asked = json.loads((out / f"cases/{name}.json").read_text())
    same = same_case(asked, r["case"])
    if r["code_revision"] != revision or not same or r["order_seed"] != (RUNS[name][2] if order is None else order):
        return bad("refused", f"program {r['code_revision']}, order {r['order_seed']}{'' if same else ', another case'}: not the run that was asked for")
    with open(d / "history.csv") as f:
        h = [{k: float(v) for k, v in q.items()} for q in csv.DictReader(f)]
    late, errors = [q for q in h if q["t_s"] > AFTER_S], [q["relative_error"] for q in r["pressure_samples"]]
    speed = [q["fastest_m_s"] for q in late]
    if not speed or h[-1]["t_s"] < r["case"]["wcsph"]["end_time_s"] - 1e-9 or not all(map(math.isfinite, speed)) or len(errors) != 3 or None in errors:
        return bad("stopped", "no figures after 1.0 s")
    case = r["case"]
    where = zone(np.array([[q["x_m"], q["y_m"], q["z_m"]] for q in late]), case)
    zones = {z: {"particles": 0, "fastest_mm_s": 0.0, "squares": 0.0, "above_limit": 0} for z in ZONES}
    top = {"particles": 0, "fastest_mm_s": 0.0, "above_limit": 0}
    for p in sorted(d.glob("state_*.bin")):
        t, a = judges.m109().read_state(p)
        if t < AFTER_S:
            continue
        v, at = 1000 * np.linalg.norm(a[:, 3:6], axis=1), zone(a[:, :3], case)
        for k, z in enumerate(ZONES):
            s, q = v[at == k], zones[z]
            q["particles"], q["squares"], q["above_limit"], q["fastest_mm_s"] = q["particles"] + len(s), q["squares"] + float((s**2).sum()), q["above_limit"] + int((s > 1000 * LIMIT_M_S).sum()), max(q["fastest_mm_s"], float(s.max(initial=0)))
        s = v[a[:, 2] > case["fill_height_m"] - 3 * case["spacing_m"]]
        top = {"particles": top["particles"] + len(s), "fastest_mm_s": max(top["fastest_mm_s"], float(s.max(initial=0))), "above_limit": top["above_limit"] + int((s > 1000 * LIMIT_M_S).sum())}
    for q in zones.values():
        q["rms_mm_s"] = math.sqrt(q.pop("squares") / q["particles"]) if q["particles"] else 0.0
    return {"run": name, "status": "done", "why": "", "mean_mm_s": 1000 * statistics.fmean(speed), "largest_mm_s": 1000 * max(speed), "at_end_mm_s": 1000 * r["fastest_at_end_m_s"], "samples": len(speed),
            "largest_before_mm_s": 1000 * max(q["fastest_m_s"] for q in h if q["t_s"] <= AFTER_S), "worst_pressure_error_pct": 100 * max(map(abs, errors)), "inside_tank": r["inside_tank"], "guard_uses": (r["wall_map_guard"] or {}).get("uses"),
            "fastest_particle_is_in": {z: int((np.minimum(where, 3) == k).sum()) for k, z in enumerate(ZONES)}, "fastest_particle_height_mm": [1000 * min(q["z_m"] for q in late), 1000 * max(q["z_m"] for q in late)],
            "zones": zones, "top_three_layers": top, "device": r["device"]}


def answer(rows, recorded=None):
    """The rule of RULES.md. rows: {run: figures}; recorded: the mean of the program's own run of the locked case, if there is one. Returns the word, the option or options, the reasons, and what each option did."""
    done = {n: q["mean_mm_s"] for n, q in rows.items() if q["status"] == "done"}
    lost = [f"{n}: {q['status']}: {q['why']}" for n, q in rows.items() if q["status"] != "done"]
    effect = {}
    if any(n not in done for n in LOCKED):
        return {"word": "cannot be told", "options": [], "why": lost, "effect": effect}
    low, high, why = min(done[n] for n in LOCKED), max(done[n] for n in LOCKED), []
    if high > MOST_SPREAD * low:
        why.append(f"the order in memory alone moves the mean by a factor of {high / low:.2f}, more than {MOST_SPREAD:g}")
    if recorded and not low / MOST_SPREAD <= recorded <= MOST_SPREAD * high:
        why.append(f"the program itself read {recorded:.1f} mm/s, the same case here {low:.1f} to {high:.1f}")
    if OLD not in done:
        return {"word": "cannot be told", "options": [], "why": why + lost, "effect": effect}
    old = done[OLD]
    if not old < low / FACTOR:
        why.append(f"the options of M1-099 read {old:.1f} mm/s here, not below a quarter of {low:.1f}: the two sets are not far enough apart")
    for name, (start, option, _) in RUNS.items():
        if option:
            e = effect.setdefault(option, {"out_of_locked": None, "into_m1_099": None})
            if name in done:
                e["out_of_locked" if start == "locked" else "into_m1_099"] = done[name] < low / FACTOR if start == "locked" else done[name] > FACTOR * old
    acts = [o for o, e in effect.items() if True in e.values()]
    if why or lost:
        return {"word": "cannot be told", "options": acts, "why": why + lost, "effect": effect}
    if len(acts) == 1 and effect[acts[0]] == {"out_of_locked": True, "into_m1_099": True}:
        return {"word": "one option", "options": acts, "why": [], "effect": effect}
    if len(acts) > 1:
        return {"word": "more than one", "options": acts, "why": [], "effect": effect}
    if acts:
        o, e = acts[0], effect[acts[0]]
        way = "the other way round has no run" if None in e.values() else "switched " + ("into M1-099's set it changes too little" if e["out_of_locked"] else "out of the locked scheme it changes too little")
        return {"word": "cannot be told", "options": acts, "why": [f"{o} acts in one direction only: {way}"], "effect": effect}
    return {"word": "cannot be told", "options": [], "why": ["no option alone changes the mean by a factor of four: only a combination does, or one that has no run"], "effect": effect}


def same_as_record(out, path):
    """Whether the run locked has the speeds and pressures of the program's own record, digit for digit."""
    if not path.is_file() or not (out / "locked/result.json").is_file():
        return {"compared": False, "why": f"{path if not path.is_file() else 'the run locked'} is absent"}
    w, r = json.loads(path.read_text()), json.loads((out / "locked/result.json").read_text())
    with open(out / "locked/history.csv") as f:
        got = [[float(q["t_s"]), float(q["fastest_m_s"])] for q in csv.DictReader(f)]
    want = w["wcsph"]["max_speed_history_m_s"]
    apart = [abs(a[1] - b[1]) for a, b in zip(got, want)]
    return {"compared": True, "record": str(path), "recorded_mean_mm_s": 1000 * statistics.fmean(v for t, v in want if t > AFTER_S), "revision": w["code_revision"], "same": got == want and [q["measured_pa"] for q in r["pressure_samples"]] == [q["measured_pa"] for q in w["wcsph"]["pressure_samples"]],
            "samples": [len(got), len(want)], "largest_difference_m_s": max(apart, default=None), "first_difference_at_s": next((b[0] for a, b in zip(got, want) if a != b), None)}


def pictures(out, name):
    """The plane beside the wall y = 0 at the end, by scripts/render_2d_slices.py, which draws height upwards as y: so z stands there."""
    d, states = out / name / "watch", sorted((out / name).glob("state_*.bin"))
    case = json.loads((out / f"cases/{name}.json").read_text())
    if not d.exists():
        d.mkdir()
        size = [case["tank_length_x_m"], case["tank_height_m"], case["tank_width_y_m"]]
        (d / "record.json").write_text(json.dumps({"note": "made from the last state of the evidence tool, y and z exchanged", "case": {"housing": {"size_m": size}, "bodies": [], "spacing_m": case["spacing_m"]}}) + "\n")
        a = np.fromfile(states[-1], "<f4", offset=16).reshape(-1, 7)[:, [0, 2, 1, 3, 5, 4, 6]]
        (d / "state_000.bin").write_bytes(states[-1].read_bytes()[:16] + a.astype("<f4").tobytes())
    t, _ = judges.m109().read_state(states[-1])
    png, dp = out / name / "slices.png", 1000 * case["spacing_m"]
    r = subprocess.run([sys.executable, str(run.ROOT / "scripts/render_2d_slices.py"), "slice", "--run", str(d), "--times", f"{t:.6f}", "--slice-center", str(1.5 * dp), "--slice-half", str(1.5 * dp), "--vmin", "0", "--vmax", "0.05",
                        "--title", f"{name}: within 3 spacings of one side wall, y is height", "--out", str(png)], capture_output=True, text=True)
    return str(png.relative_to(out)) if r.returncode == 0 and png.exists() else f"failed: {r.stderr.strip()[-300:]}"


def judge(out, record):
    need((out / "run.json").is_file(), 2, f"{out} holds no run of this command")
    meta = json.loads((out / "run.json").read_text())
    rows = {n: read_run(out, n, meta["revision"]) for n in RUNS}
    same = same_as_record(out, record)
    a = answer(rows, same.get("recorded_mean_mm_s"))
    shown = [n for n in ("locked", OLD, *(n for n, (start, o, _) in RUNS.items() if start == "locked" and o in a["options"])) if rows[n]["status"] == "done"]
    slices = {n: pictures(out, n) for n in shown}
    result = {"note": run.NOTE, **meta, "rule": {"after_s": AFTER_S, "factor": FACTOR, "most_spread": MOST_SPREAD}, "answer": a, "same_as_the_program": same, "runs": rows, "slices": slices,
              "no_run_for": {k: {"locked": v[0], "m1_099": v[1]} for k, v in NOT_RUN.items()}}
    f = lambda v: f"{v:.1f}" if v < 1000 else f"{v:.0f}"
    text = [f"# Still water: which option keeps it in motion\n\n{run.NOTE}. Program `{meta['revision']}`, case `tank_h40` (16 000 particles, 1.5 s, damped to 1.0 s). Speeds in mm/s; the limit of the case is 9.9. No time is judged.\n",
            f"**Answer by RULES.md: {a['word']}**" + (f": {', '.join(a['options'])}" if a["options"] else "") + (". " + "; ".join(a["why"]) if a["why"] else "") + "\n",
            run.table(["run", "switched", "mean of the fastest after 1.0 s", "largest", "at 1.5 s", "worst pressure error [%]", "the fastest is in"],
                      [[f"`{n}`", RUNS[n][1] or "-", f(q["mean_mm_s"]), f(q["largest_mm_s"]), f(q["at_end_mm_s"]), f"{q['worst_pressure_error_pct']:.2f}", ", ".join(f"{z} {c}" for z, c in q["fastest_particle_is_in"].items() if c)]
                       if q["status"] == "done" else [f"`{n}`", RUNS[n][1] or "-", f"**{q['status']}**: {q['why']}", "-", "-", "-", "-"] for n, q in rows.items()]),
            "## What each option did alone\n\nOut: the mean falls below a quarter of the smallest locked one. Into: it rises above four times that of M1-099's options.\n",
            run.table(["option", "out of the locked scheme", "into M1-099's options"], [[o, *({True: "**yes**", False: "no", None: "no run"}[v] for v in e.values())] for o, e in a["effect"].items()]),
            "## Where it moves\n\nAll saved states from 1.0 s on. Edge and corner: two or three walls within 3 spacings.\n",
            run.table(["run", *(f"{z}: fastest, rms, share above the limit" for z in ZONES), "top three layers: fastest"],
                      [[f"`{n}`", *(f"{f(z['fastest_mm_s'])}, {z['rms_mm_s']:.2f}, {100 * z['above_limit'] / max(z['particles'], 1):.1f} %" for z in q["zones"].values()), f(q["top_three_layers"]["fastest_mm_s"])] for n, q in rows.items() if q["status"] == "done"])]
    text += ["**The run `locked` " + ("repeats the record of the program digit for digit" if same.get("same") else f"differs from the record of the program by up to {same['largest_difference_m_s']} m/s, first at {same['first_difference_at_s']} s" if same["compared"] else f"was not compared with the program: {same['why']}") + ".**\n"]
    (out / "result.json").write_text(json.dumps(result, indent=1) + "\n")
    (out / "table.md").write_text("\n".join(text))
    print("\n".join(text))
    return 1 if a["word"] == "cannot be told" else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    for m in ("prepare", "runs", "judge"):
        q = sub.add_parser(m)
        if m == "prepare":
            q.add_argument("tool", type=pathlib.Path)
        q.add_argument("out", type=pathlib.Path)
        if m == "judge":
            q.add_argument("--record", type=pathlib.Path, default=RECORD)
        else:
            q.add_argument("--dry-run", action="store_true")
    o = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))                                  # so that a run ends with this script
    out = o.out.absolute()
    try:
        return prepare(o.tool, out, o.dry_run) if o.mode == "prepare" else runs(out, o.dry_run) if o.mode == "runs" else judge(out, o.record)
    except run.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
