#!/usr/bin/env python3
"""Tests of the small set without a card: MADE-UP records and saved states, and stand-ins for the program, nvidia-smi, gq and cargo.
LLM-built (R26/A57 to R26/A62). usage: python3 test_small_set.py

The tests named Recorded read raw files of M1-087, M1-092, M1-096, M1-108 and M1-109 in the data folder (the one of M1-096 takes 3 to 6 min and runs
only with SMALL_SET_SLOW=1), those named RecordedRaw the raw records of M1-021 and M1-033 in the
run folder; both are skipped, and say so, where the files are absent. Those named RecordedInGit read records of older runs in this repository. The
dam-break scores need curves that are not in git (M1-075, made by the steps in validation/runs/M1-027/NOTES.md): without them their tests are skipped."""
import contextlib, copy, datetime, gzip, io, itertools, json, math, os, pathlib, shutil, signal, struct, subprocess, sys, tempfile, time, types, unittest, unittest.mock

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import drift_draws, judges, run

DATA = pathlib.Path("/work/particlesimulation-data/validation/runs")
RAW = pathlib.Path("/work/particlesimulation/.agent-runs/R25")
CURVES = judges.ROOT / "validation/runs/M1-027/fig20_curves.csv"
needs_curves = unittest.skipUnless(CURVES.exists(), f"{CURVES} is absent: the dam-break scores cannot be loaded")
G, RHO, C0, LEVEL = 9.81, 885.0, 100.0, 0.080
REV = "a" * 40


# ---- a made-up program

def fnv(b):
    h = 0xCBF29CE484222325
    for x in b:
        h = (h ^ x) * 0x100000001B3 & 0xFFFFFFFFFFFFFFFF
    return h


def saved_state(case, step, t, pressure, elapsed=100.0):
    """A state of format 2 with 360 particles in the bath, complete enough for reorder_state.py. As in saved_state.rs, `visit`, the arrays of the particle
    pool (ids, counters, ledger, free stack, schedules, excluded oil) are there only in a scene with circulation."""
    at = [(x * 0.004 + 0.02, y * 0.004 + 0.012, z * 0.004 + 0.02) for x in range(12) for y in range(6) for z in range(5)]
    n = len(at)
    p = [pressure(k, at[k][1]) for k in range(n)]
    f8, u8, u4 = (lambda v: struct.pack(f"<IQ{len(v)}d", 8, len(v), *v)), (lambda v: struct.pack(f"<IQ{len(v)}Q", 8, len(v), *v)), (lambda v: struct.pack(f"<IQ{len(v)}I", 4, len(v), *v))
    no_end = copy.deepcopy(case)
    no_end["wcsph"].pop("end_time_s", None)
    for k, v in (("h_ratio", 1.5), ("wall_layers", 3)):
        no_end["wcsph"].setdefault(k, v)
    text = lambda v: json.dumps(v, sort_keys=True, separators=(",", ":"))                     # as the program writes it, with the hash of the case
    head = text({"case": no_end, "case_fnv1a64": f"{fnv(text(no_end).encode()):016x}", "step": step, "time_s": t, "host_arrays": 3}).encode()
    b = b"PSSTATE\0" + struct.pack("<IQ", 2, len(head)) + head
    b += f8([0.0] * 6 + [elapsed] + [0.0] * 4) + f8([0.0] * (9 * (len(case["bodies"]) + 1) + n)) + f8([0.0])
    b += b"".join(f8([q[i] for q in at]) for i in range(3)) + f8([0.0] * n) * 3 + f8([RHO + q / C0**2 for q in p])
    b += u4([0] * n) + f8([0.0]) + u4([0]) + u4([0xFFFFFFFF, 0]) + f8([0.0])
    if "circulation" in case:
        b += u8(range(n)) + u8([0] * 8) + u8([0] * 16) + u4([0] * n) + u8([0]) + f8([])
    return b + struct.pack("<Q", fnv(b))


GOOD = {"rest_4mm": {"scatter": 47.0, "psps": 4.0e6}, "ring_2mm": {"D": 0.91, "psps": 3.6e6}, "splash_4mm": {"scatter": 65.0, "torque": 0.145, "spread": 0.005, "put_back": 35, "psps": 3.6e6},
        "mixed_2mm": {"torque": 0.12, "runaways": 1, "psps": 1.2e6}, "fresh_2mm": {"torque": 0.1, "psps": 3.8e6},
        "tank_h40": {"psps": 2.2e6}, "rest_edges_4mm": {"scatter": 47.0, "psps": 4.0e6}, "couette_050": {"psps": 1.5e6}, "blob_flight": {"psps": 1.3e6}, "two_rollers": {"torque": 0.01, "psps": 3.6e6},
        "film_roll": {"psps": 3.6e6}, "film_thin": {"psps": 0.5e6}, "dam_5mm": {"psps": 2.0e6}, "drain_n10": {"cd": 0.719, "psps": 1.5e6}, "emitter_n10": {"psps": 0.8e6}, "jet_032": {"psps": 1.3e6}, "fall_4mm": {"psps": 1.6e6}}


def probe_history(q):
    """A probe history of the dam break, from release: a front of constant speed, and from the arrival on a short crest, then a constant pressure.
    46.0 mb is the mean of the measured median curve from 10 to 88 ms (dam_break/DEFINITIONS.md, score 4)."""
    t = np.linspace(0, 0.56, 14001)
    ms, start, scale = 1e3 * (t - q.get("arrival", 0.43)), math.sqrt(0.3 / G), math.sqrt(0.3 * G)
    x = np.where(t < start, 0.6, 0.6 + q.get("front", 1.6) * scale * (t - start))
    x = np.where(ms >= 0, np.maximum(x, 1.61), np.minimum(x, 1.59))
    level = 46.0 * q.get("later", 1.0)
    p = 100 * np.where(ms < 0, 0, np.interp(ms, [0, 3, 6], [5.1, q.get("peak", 91.0), level])) + 100 * q.get("bump", 0.0) * ((ms > 6.5) & (ms < 9.5))
    return np.stack([t, x, p, p], 1)[: -q["rows_gone"] if "rows_gone" in q else None]


def tank_samples(name, case, steps, q):
    """The samples of a tank run: a draining head with the discharge coefficient asked for, or a steady flow with a loss at each plane."""
    vp, every, end = case["spacing_m"]**3, case["ledger_interval_steps"], case["wcsph"]["end_time_s"]
    t = np.array([*range(0, steps, every), steps]) * end / steps
    if name == "drain_n10":
        h, rows, cd = 0.24, [], lambda h: q["cd"] + q.get("drift", 0.0) * (h - 0.16)
        for a, b in zip(t, [*t[1:], end]):
            rows.append([a, round(h / vp * 0.1 * 0.02), 0, 0, round(h / vp * 0.1 * 0.02)])
            for _ in range(20):                                                               # M1-033, analyse.py: cd_from_slope turned round
                k = cd(h) * 0.2 / math.sqrt(1 - 2 * (cd(h) * 0.2)**2)
                h = max(h - k * math.sqrt(2 * G * h) * (b - a) / 20, 1e-6)
        return rows
    flow = case["emitters"][0]["flow_m3_s"]
    gone = lambda late, loss: np.floor(np.maximum(0, flow * (t - late) / vp) * (1 - loss / 100))
    made = np.floor(flow * t / vp)
    return np.stack([t, made - gone(0.09, q.get("sink", 0)), made, gone(0.09, q.get("sink", 0)), made - gone(0.06, q.get("above", 0)), made - gone(0.07, q.get("floor", 0))], 1).tolist()


def tank_body(case, steps, samples, q):
    """The block tank_drain of a record, as far as the judges read it."""
    whole = not (q.get("lost") or q.get("open_ledger"))
    return {"steps": steps, "derived": {"steps": q.get("steps_wanted", steps)}, "initial_liquid_particles": int(samples[0][1]), "pool_capacity": case["pool_capacity"], "wall_particles": q.get("walls", 10260),
            "particle_volume_m3": case["spacing_m"]**3, "supply_m3_s": sum(e["flow_m3_s"] for e in case["emitters"]), "samples": samples, "flooding": {"flagged": q.get("flooded", False)},
            "ledger": {"closes_every_step": not q.get("open_ledger")}, "acceptance": {"ledger_closes_every_step": not q.get("open_ledger"), "no_escaped": not q.get("lost"), "pass": whole, "note": "x"}}


def jet_state(case, t, q):
    """A jet that stays a lattice: what has reached the plate stands beside the jet as two layers of its thickness along the plate. Nothing turns, nothing is pressed."""
    dp, plate, axis, v = case["spacing_m"], case["tank_size_m"][0], case["tank_size_m"][1] / 2, case["initial_velocity_m_s"][0]
    i, j, k = (w.ravel() for w in np.meshgrid(np.arange(240), np.arange(20), np.arange(10), indexing="ij"))
    a = np.zeros((len(i), 7))
    a[:, 0], a[:, 1], a[:, 2], a[:, 3] = case["column_origin_m"][0] + (i + 0.5) * dp + v * t, axis - 0.05 + (j + 0.5) * dp, (k + 0.5) * dp, v
    past = np.floor((a[:, 0] - plate) / dp).astype(int)
    side = past >= 0
    a[side, 1] = axis + np.where(past % 2, -1, 1)[side] * (0.05 + (past[side] // 2 + 0.5) * dp)
    a[side, 0], a[side, 3] = plate - (j[side] + 0.5) * dp, 0.0
    second = np.flatnonzero(side & (j == 1))
    near = int(((plate - a[:, 0]) < 2 * dp).sum())
    a[second[: round(q.get("clumps", 0.0) / 100 * near / 2)], 0] = plate - 0.9 * dp          # 0.4 spacings from the one at the plate: both count
    if abs(t - q.get("behind_at", 0.2)) < 1e-9:
        a[np.flatnonzero(j == 19)[: q.get("behind", 0)], 0] = plate + q.get("beyond", 0.01)
    a[:, 6] = q.get("feed", 0.0) * 0.5 * 997 * v * v
    return a


def jet_history(case, q):
    """Gauges along the plate that add up to the force asked for, in three blocks of 50 ms half_range apart."""
    t = np.linspace(0, 0.32, 4694)
    flux, gauges = 997 * 2.8**2 * 0.1, [p["name"].startswith("w") for p in case["probes"]]
    force = flux * (q.get("force", 1.0) + q.get("half_range", 0.0) * np.clip(np.floor((t - 0.15) / 0.05 + 1e-9) - 1, -1, 1))
    return np.column_stack([t, np.full(len(t), 1.6), *[force / (0.01 * sum(gauges)) if g else np.full(len(t), 0.5 * 997 * 2.8**2) for g in gauges]])


def fall_state(case, t, q):
    """A still bath of 20.55 layers on the lattice. At t = 0 some of the top layer had the places of layer 8: oil that was folded under since. It carries a density that is off."""
    dp = case["spacing_m"]
    at = np.arange(18496)
    j, i, k = at // 900, at % 900 // 12, at % 12
    folded = (j == 8) & (i >= 50) & (i < 50 + q.get("folded", 20))
    a = np.zeros((len(at), 7))
    a[:, 0], a[:, 1], a[:, 2] = (i + 0.5) * dp, (np.where(folded & (t == 0), 19, np.where((j == 19) & (i >= 50) & (i < 50 + q.get("folded", 20)) & (t == 0), 8, j)) + 0.5) * dp, (k + 0.5) * dp
    a[folded, 6] = 885 * 100.0**2 * math.expm1(q.get("excess", 0.0) / 100) if t > 0 else 0.0
    pairs = np.flatnonzero((j > 3) & (j < 12) & (j != 8) & (i > 5) & (i < 70) & (i % 2 == 0) & (k % 2 == 0))
    a[pairs[: q.get("pairs", 0)], 2] += 0.6 * dp
    if t == 0:
        a[0, 0] = -q.get("in_wall", -0.5) * dp
    return a


def write_states(name, out, case, n, q):
    """The folder record_states of the release program, at fewer times than the case asks for: the judges read the times in the record. Returns the case of that record."""
    times = [round(0.01 * k, 3) for k in range(33)] + [0.155] if name == "jet_032" else [0.0, 1.5, 1.75, 2.0] if name == "fall_4mm" else case["state_times_s"]
    case = {**case, "state_times_s": sorted(times), **q.get("other_case", {})}
    d = out.with_name("record_states")
    d.mkdir()
    for k, t in enumerate(case["state_times_s"]):
        a = {"jet_032": jet_state, "fall_4mm": fall_state, "blob_flight": thrown_block}[name](case, t, q)
        if k == q.get("escaped"):
            a[5, 1] = -0.1
        if k == q.get("not_finite"):
            a[7, 6] = math.nan
        if k != q.get("state_gone"):
            b = struct.pack("<dd", len(a), t + q.get("late_by", 0.0)) + a.astype("<f4").tobytes()
            (d / f"state_{k:04d}.bin").write_bytes(b[: -28] if k == q.get("state_cut") else b)
    return case


def thrown_block(case, t, q):
    """All particles of a block in flight, layer by layer as dam_break.rs fills them: exact, apart from what `q` asks for. Most of it happens at the last time."""
    (nx, ny), (ox, oy), (vx, vy), dp, nz = [round(v / case["spacing_m"]) for v in case["column_m"]], case["column_origin_m"], case["initial_velocity_m_s"], case["spacing_m"], case["slab_layers"]
    k, j, i = (w.ravel() for w in np.meshgrid(np.arange(nz), np.arange(ny), np.arange(nx), indexing="ij"))
    a = np.zeros((len(i), 7))
    a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4] = ox + (i + 0.5) * dp + vx * t, oy + (j + 0.5) * dp + vy * t - 0.5 * G * t * t, (k + 0.5) * dp, vx, vy - G * t
    a[-1, 2] += q.get("creep", 0.0) * dp * round(t / 0.015)                                   # a little further at every time
    if t >= case["wcsph"]["end_time_s"] - 1e-9:
        a[:, 1] += q.get("centre_off", 0.0) * dp
        a[0, 0] -= q.get("stray", 0.0) * dp
        a[-1, 2] += q.get("stray_along", 0.0) * dp
        a[: q.get("hop", 0), 2] -= 0.6 * dp                                                   # out of the first layer, through the end of the slab
        a[: q.get("pressed", 0), 6] = -500.0
    a[:, 2] %= nz * dp
    if t >= q.get("other_order_from", 1.0) - 1e-9:
        a = a[::-1]
    return a


def refusal(block, case, q):
    """What the program says about the speed options of M1-115 before it asks for a card (case.rs, wall_map.rs), or None. Only dam_break checks the solver's controls that early."""
    w = case["wcsph"]
    if q.get("older") and "wall_map_half" in w:
        return f"invalid {block} case: unknown field `wall_map_half`, expected one of ..."
    if w.get("reorder_every") and block != "tank_drain" and "circulation" not in case:
        return 'wcsph.reorder_every (--reorder-every) needs a case with a particle pool (a scene with "circulation", a tank_drain)'
    if block == "dam_break" and not w.get("gravity_m_s2", G) > 0:
        return "dam_break.wcsph.gravity_m_s2 must be finite and > 0 (got 0)"
    if block == "dam_break" and not w.get("exact_wall_map"):
        for k in ("listless_float4", "wall_map_fast_f32", "listless_slim_f32", "wall_map_half", "wall_map_reach_test", "wall_map_corner_convex_only"):
            if w.get(k):
                return f"wcsph.{k} needs exact_wall_map: made up"
    if block == "dam_break" and w.get("riemann_dissipation_min_beta", 0) > 0 and not w.get("riemann_dissipation_limiter"):
        return "wcsph.riemann_dissipation_min_beta > 0 needs riemann_dissipation_limiter (without it beta is already 1)"
    if block == "dam_break" and w.get("shift_single_precision") and not w.get("particle_shifting", 0):
        return "wcsph.shift_single_precision needs particle_shifting (there is no shift to calculate)"
    if block == "dam_break" and w.get("listless_float4"):
        for req in ("wall_map_reach_test", "shift_single_precision"):
            if not w.get(req):
                return f"wcsph.listless_float4 needs {req} = true"
    if block == "dam_break" and w.get("wall_map_fast_f32") and not w.get("listless_float4"):
        return "wcsph.wall_map_fast_f32 needs listless_float4 = true"
    if block == "dam_break" and w.get("listless_slim_f32") and not w.get("listless_float4"):
        return "wcsph.listless_slim_f32 needs listless_float4 = true"
    if block == "dam_break" and w.get("shift_interval_steps", 1) > 1 and not w.get("particle_shifting", 0):
        return "wcsph.shift_interval_steps > 1 needs particle_shifting > 0"
    return None


def mark_options(rec, block, case, q):
    """The traces that the options leave in a record: what run.py asked for must be seen to have run."""
    w, body = case["wcsph"], rec[block]
    for k, trace in (("wall_map_reach_test", {"reach_test": {"bytes": 9}}), ("wall_map_half", {"stored_as": "IEEE half floats"})):
        if w.get(k) and k not in q.get("silent", ()):
            body.setdefault("wall_map", {}).update(trace)
    if w.get("reorder_every") and "reorder_every" not in q.get("silent", ()):
        if block == "scene":
            body["cell_order"] = {"intervals": [{"from_step": 0, "every": w["reorder_every"]}], "reorders_since_start_or_resume": q.get("sorts", 1)}
        else:
            body["performance"].setdefault("stages", {})["cell_order"] = {"kind": "gpu (made up)", "total_s_estimate": 0.1, "runs": 3}
    return rec


def program(argv, cfg):
    """What the release program does with these cases, as far as run.py can see it."""
    case_path = pathlib.Path(argv[1])
    opt = {a: argv[k + 1] for k, a in enumerate(argv) if a.startswith("--") and a not in ("--init-only", "--allow-other-revision", "--allow-other-cfl") and k + 1 < len(argv)}
    name, raw = case_path.stem, json.loads(case_path.read_text())
    block, case = ("wcsph", raw) if "wcsph" in raw else next(iter(raw.items()))
    q = {**GOOD[name], **cfg.get(name, {})}
    c = run.load_set()["cases"][name]
    base_cfl = (c.get("own_options") or {}).get("cfl", 0.25)
    case_cfl = float(case["wcsph"].get("cfl", 0.25))
    default_steps = c["steps"] if abs(case_cfl - base_cfl) <= 1e-12 else max(1, round(c["steps"] * (base_cfl / case_cfl)))
    n, steps, revision = q.get("particles", c["particles"]), q.get("steps", default_steps), cfg.get("revision", REV)
    if refused := refusal(block, case, {**q, **cfg}):
        print(f"error: {case_path}: {refused}", file=sys.stderr)
        return 1
    if "--init-only" in argv:
        print(json.dumps({"code_revision": revision, "scene": {"fluid_particles": n}}))
        return 0
    if block != "scene" and os.environ.get("CUDA_VISIBLE_DEVICES") == "":
        print("error: " + q.get("without_card", 'DriverError(CUDA_ERROR_NO_DEVICE, "no CUDA-capable device is detected")'), file=sys.stderr)
        return 1
    if q.get("mode") == "refuse":
        print("error: scene: this option is refused")
        return 1
    print(f"{block}: {n} fluid + 0 wall particles, dt = 1e-5 s, {steps} steps to t = 1 s", flush=True)
    if q.get("mode") == "stop":
        print("error: a speed is not finite")
        return 1
    if q.get("mode") == "hang":
        time.sleep(60)
    out = pathlib.Path(opt["--out"])

    def until(ready):
        """A real run lasts 30 s or more and saves seconds apart; this one waits for the logs and the hard links instead, at most 20 s."""
        end = time.time() + 20
        while cfg.get("live") and not ready() and time.time() < end:
            time.sleep(0.01)

    until(lambda: all(p.exists() and p.stat().st_size for p in (out.with_name("smi.csv"), out.with_name("apps.csv"))))
    perf = {"neighbour_pool": {"max_demand_all_builds": 9, "longest_list": 5, "entries": 10}}
    device = {"name": q.get("device", "NVIDIA RTX A2000 12GB"), "pci_bus_id": "card 2", "ordinal": 0}
    rec = {"case_path": str(case_path), "case": case, "code_revision": revision, "unix_time_s": int(time.time()), "device": device}
    loop = n * steps / q["psps"]
    if block != "scene" and name != "ring_2mm":
        perf |= {"wall_time_s": loop, "particle_steps_per_second": q["psps"], "stages": {}}
        body = rec[block] = {"steps": steps, "fluid_particles": n, "wall_time_s": loop, "performance": perf, "device_memory": {"peak_used_bytes": 34 << 20}}
        if block == "tank_drain":
            samples = tank_samples(name, case, c["steps"], q)
            mean = float(np.trapezoid([r[1] for r in samples], [r[0] for r in samples]) / samples[-1][0])
            perf |= {"wall_time_s": mean * steps / q["psps"], "particle_steps_per_second": 9.9e9}      # the program counts the pool: not to be used
            del body["fluid_particles"]
            body |= tank_body(case, steps, samples, q)
            if "particles" in q:
                body["initial_liquid_particles"] = n
            rec["case"] = {**case, **q.get("other_case", {})}
            pathlib.Path(opt["--frames"]).mkdir()
            (pathlib.Path(opt["--frames"]) / "frame_4_end.csv").write_text("# t_s=0.6\nid,x,y,z,speed\n" + "".join(f"{k},{0.001 + 0.002 * (k % 50):.4f},{0.001 + 0.002 * (k // 50):.4f},0.011,0.5\n" for k in range(500)))
        elif name == "dam_5mm":
            h = probe_history(q)
            body |= {"derived": {"steps": steps}, "simulated_time_s": 0.56, "stability": {"max_speed_over_run_m_s": 5.0}, "wall_map_guard": {"uses": 3}}
            rec |= {"stage": "dam_break", "case": {**case, **q.get("other_case", {})}}
            np.savetxt(out.with_name("record_probes.csv"), h, fmt="%.7e", delimiter=",", header="t_s,front_x_m,p_s1_pa," + ("pa_s1_pa" if not q.get("no_area") else "pa_x_pa"), comments="")
            pathlib.Path(opt["--frames"]).mkdir()
            for t in case["frame_times_s"]:
                (pathlib.Path(opt["--frames"]) / f"frame_t{t:.3f}.csv").write_text(f"# t_s={t}; made up\nx,y,speed,p\n" + "".join(f"{0.0025 + 0.005 * k},0.0025,1.0,0.0\n" for k in range(100)))
        elif name in ("jet_032", "fall_4mm", "blob_flight"):
            end = case["wcsph"]["end_time_s"]
            rec["case"] = write_states(name, out, case, n, q)
            body |= {"derived": {"steps": q.get("steps_wanted", steps), "dt_s": end / c["steps"]}, "simulated_time_s": end, "wall_map_guard": {"uses": 3}, "saved_states": {"written": 10, "seconds_per_save_mean": 0.5}}
            perf["wall_time_s"] += 5.0                                                        # the time for the states, to be taken out again
            if name == "jet_032":
                np.savetxt(out.with_name("record_probes.csv"), jet_history(case, q), fmt="%.6g", delimiter=",", header="t_s,front_x_m," + ",".join(f"p_{p['name']}_pa" for p in case["probes"]), comments="")
        elif block == "wcsph":
            body |= {"derived": {"steps": q.get("steps_wanted", steps)},
                     "pressure_samples": [{"relative_error": e} for e in q.get("errors", [-0.012, 0.005, None if q.get("dry") else 0.003])],
                     "acceptance": {"residual_velocity_m_s": q.get("fastest", 0.0003), "mass_conserved": not q.get("lost")}}
        elif "film" in case:
            torque, up = q.get("torque", 0.01), q.get("ratio", 1.2333) * 2.2274e-3
            body |= {"derived": {"steps": q.get("steps_wanted", steps)},
                     "torque": {"relative_error": torque, "mean_per_length_n": 0.0438 * (1 + torque), "weight_moment_mean_per_length_n": 0.0438 * (1 + torque)}, "averaging_window_s": [1.0, 1.25], "wall_map_guard": {"uses": 3},
                     "film": {"stopped": q.get("film_stopped"), "thickness": {"rising_m": up, "top_m": 2.4081e-3, "falling_m": 2.2274e-3, "rising_over_falling": q.get("ratio", 1.2333)}, "analytic": {"rising_m": 2.7471e-3, "top_m": 2.4081e-3, "falling_m": 2.2274e-3},
                              "thrown_off": {"particles_ever": q.get("thrown_off", 0), "first_time_s": None}, "lost": {"particles_ever": q.get("lost", 0), "first_time_outside_the_domain_s": None},
                              "last_layer": [[0.081 * math.cos(k / 20), 0.081 * math.sin(k / 20), 0.1] for k in range(125)]}}
        elif block == "couette":
            body |= {"derived": {"steps": q.get("steps_wanted", steps)},
                     "acceptance": {"profile_max_abs_error_over_omega_r1": q.get("profile", 0.002), "torque_relative_error": q.get("torque", -0.01), "fluid_conserved_inside_gap": True}}
        for key in q.get("without", ()):
            del (body["acceptance"] if key in body.get("acceptance", {}) else body)[key]
        out.write_text(json.dumps(mark_options(rec, block, case, q)))
        return q.get("exit", 0)
    if block == "couette":
        exact = judges.m109().exact_ring_startup(case["r_inner_m"], case["r_outer_m"], 0.014)
        push = -q["D"] * exact / 0.014
        perf |= {"wall_time_s": loop, "particle_steps_per_second": q["psps"], "stages": {"rates": {"kind": "gpu (made up)", "total_s_estimate": 0.5 * loop}, "guard_readback": {"kind": "host", "total_s": loop},
                                                                                              "io": {"kind": "host", "total_s": 0.1 * loop}}}
        rec["couette"] = {"steps": steps, "derived": {"steps": q.get("steps_wanted", steps)}, "fluid_particles": n, "final_fluid_inside_gap": n - q.get("lost", 0), "history": [[k * 1e-3, 1.0, push, 0.0] for k in range(1, 29)], "wall_time_s": loop,
                          "wall_map": {"deepest_oil_in_a_wall_spacings": q.get("deepest", -0.3), "bytes": 5}, "wall_map_guard": {"uses": 0}, "performance": perf, "device_memory": {"peak_used_bytes": 34 << 20}}
        out.write_text(json.dumps(mark_options(rec, block, case, q)))
        print("error: Couette acceptance not met (record written)")
        return 1
    first, before, resumes = 0, 0.0, []
    if "--resume" in opt:
        head, _ = judges.read_saved(pathlib.Path(opt["--resume"]))
        for opt_k in run.STATE_OPTIONS:
            if opt_k in run.OPTION_EXPANSIONS:
                for ek in run.OPTION_EXPANSIONS[opt_k]:
                    if float(head["case"]["wcsph"].get(ek, 0.0)) != float(case["wcsph"].get(ek, 0.0)):
                        print(f"error: {opt['--resume']} belongs to another case; different: wcsph.{ek}", file=sys.stderr)
                        return 1
            elif opt_k == "shift_interval_steps":
                if int(head["case"]["wcsph"].get(opt_k, 1)) != int(case["wcsph"].get(opt_k, 1)):
                    print(f"error: {opt['--resume']} belongs to another case; different: wcsph.{opt_k}", file=sys.stderr)
                    return 1
            elif bool(head["case"]["wcsph"].get(opt_k)) != bool(case["wcsph"].get(opt_k)):
                print(f"error: {opt['--resume']} belongs to another case; different: wcsph.{opt_k}", file=sys.stderr)
                return 1
        if abs(float(head["case"]["wcsph"].get("cfl", 0.25)) - case_cfl) > 1e-12 and "--allow-other-cfl" not in argv:
            print(f"error: {opt['--resume']} belongs to another case; different: wcsph.cfl", file=sys.stderr)
            return 1
        if os.environ.get("CUDA_VISIBLE_DEVICES") == "":
            print('error: DriverError(CUDA_ERROR_NO_DEVICE, "no CUDA-capable device is detected")', file=sys.stderr)
            return 1
        _, before, _ = judges.order_test().state_head(pathlib.Path(opt["--resume"]))
        first = head["step"]
        resumes = [{"step": first, "time_s": head["time_s"], "stopped": {"unix_time_s": 1}}]
    if c.get("resume"):
        steps += first
    end = float(opt.get("--end-time", case["wcsph"]["end_time_s"]))
    dt = (end - resumes[-1]["time_s"]) / (steps - first) if resumes else end / steps
    every = max(math.ceil(float(opt["--save-every"]) / dt - 1e-6), 1) if "--save-every" in opt else None
    s, spread = q.get("scatter", 1.0), q.get("spread", 0.01)

    def pressure(t):
        if t < 0.06:
            return lambda k, y: RHO * G * max(0.0, LEVEL - y) + (s if k % 2 else -s)
        return lambda k, y: spread / 100 * RHO * C0**2 * (k % 2)

    written = [k for k in range(first + 1, steps) if every and (k + 1 == steps or k % every == 0)]
    for i, k in enumerate(written):
        path = out.with_name(f"record.state_{k:010d}.bin")
        path.with_suffix(".tmp").write_bytes(saved_state(case, k, k * dt, pressure(k * dt), elapsed=30.0))
        path.with_suffix(".tmp").rename(path)
        if cfg.get("live") and i >= 2:                                                       # as the real one: only the last two stay
            old = out.with_name(f"record.state_{written[i - 2]:010d}.bin")
            until(lambda: (out.parent / "states" / old.name).exists())
            old.unlink()
    if "--frames" in opt:
        pathlib.Path(opt["--frames"]).mkdir()
        (pathlib.Path(opt["--frames"]) / "frame_4.csv").write_text(q.get("frame", "# t_s=1\nid,x\n1,0.5\n"))
    saving = q.get("saving", 0.1)
    perf |= {"elapsed_s": before + loop + saving * len(written), "peak_device_memory_mib": q.get("memory", 194.0)}
    if "wall_time" in q:                                                                     # the newer field of assignment A55
        perf |= {"wall_time_s": q["wall_time"], "particle_steps_per_second": 1.0}
    ledger = {"excluded": q.get("runaways", 0), "steps_not_closing": 0}
    rec["scene"] = {"steps": steps, "dt_s": dt, "end_time_s": end, "initial_state": {"fluid_particles": n}, "performance": perf, "acceptance": {"pass": q.get("accept", True)}, "resumes": resumes,
                    "saved_states": {"written": len(written), "seconds_per_save_mean": saving, "kept": []}, "final_state_fnv1a64": q.get("hash", "same"), "wall_map": {"bytes": 956000000},
                    "wall_map_guard": {"uses": 7, "share_of_liquid_per_step": 1e-6, "liquid_particles_ever_put_back": q.get("put_back", 0), "totals": [{"uses": q.get("housing_uses", 0)}, {"uses": 7, "impulse_n_s": [0.0, q.get("guard_impulse", -0.25), 0.0]}]},
                    "body_loads": {"bodies": [{"label": b["label"], "series": [[k * dt, [0, 0, 0], v if k * dt >= q.get("from", 0.0) else 9.9, [0, 0, 0]] for k in range(first, steps, max((steps - first) // 60, 1))]}
                                              for b, v in zip(case["bodies"], (-q.get("torque", 0.0), q.get("torque", 0.0) * q.get("second", 1.0)))], "sum_check": {"within_tolerance": q.get("adds_up", True)}}}
    if name == "rest_edges_4mm":
        rec["scene"]["wall_map_guard"] |= {"wall_groups": ["housing", "dummy_high_disk", "edge_box"], "totals": [{"uses": q.get("housing_uses", 0)}, {"uses": 7}, {"uses": q.get("box_uses", 0)}]}
    if name in ("two_rollers", "rest_edges_4mm"):
        for key in q.get("without", ()):
            del rec["scene"][key]
    if "circulation" in case:
        rec["scene"] |= {"steps_done": steps, "circulation": {"stopped": q.get("stopped"), "ledger": ledger, "ledger_closes_every_step": q.get("ledger_ok", True), "excluded_oil": {"each": []}}}
    out.write_text(json.dumps(mark_options(rec, block, case, q)))
    return 0 if q.get("accept", True) and not q.get("stopped") else 1


def smi_lines(t0, t1, clock=1100, card=2):
    stamp = lambda t: datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y/%m/%d %H:%M:%S.500")
    return "".join(f"{stamp(t)}, {card}, {clock}, 5701, 60.0, 72, 100\n" for t in range(int(t0), int(t1)))


def before_the_first_runs(s):
    """The set without the misses entered after the first runs: made-up records are judged by the limits alone. The real list: test_group_and_limits."""
    return {**s, "known_failures": [k for k in s["known_failures"] if k["case"] in ("wall_read", "drain_n10")]}


class Folders(unittest.TestCase):
    """In-process: folders as run_leg leaves them, then the judges."""

    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.TemporaryDirectory()
        cls.tmp = pathlib.Path(cls.t.name)
        cls.s = before_the_first_runs(run.load_set())
        cls.paths = run.write_cases(cls.s, [n for n, c in cls.s["cases"].items() if "make" in c], cls.tmp / "cases")
        cls.state = cls.tmp / "state.bin"
        cls.state.write_bytes(saved_state(json.loads(cls.paths["mixed_2mm"].read_text())["scene"], 439999, 2.9999931818, lambda k, y: 0.0))
        cls.count = 0

    @classmethod
    def tearDownClass(cls):
        cls.t.cleanup()

    def leg(self, name, d=None, cfg=None, pids=("77",), clock=1100, log_share=1.0, save="set", **q):
        """One leg with the made-up program, as run_leg would leave it."""
        type(self).count += 1
        d = d or self.tmp / f"{name}_{self.count}"
        d.mkdir(parents=True)
        (d / "states").mkdir()
        c = self.s["cases"][name]
        cmd = run.command(self.s, name, "P", self.paths[name], d, self.state if c.get("resume") else None, c.get("save_every_s") if save == "set" else save)
        with contextlib.redirect_stdout(io.StringIO()) as text:
            code = program(cmd[1:], {**(cfg or {}), name: q})
        for p in d.glob("record.state_*.bin"):
            os.link(p, d / "states" / p.name)
        now, rec = time.time(), d / "record.json"
        (d / "run.log").write_text(text.getvalue())
        (d / "apps.csv").write_text("".join(f"2026/12/20 07:00:00.1, {p}\n" for p in pids))
        (d / "smi.csv").write_text(smi_lines(now - 400 * log_share, now + 5, clock))
        (d / "leg.json").write_text(json.dumps({"case": name, "exit": code, "timed_out": q.get("mode") == "late", "card": "2", "state": str(self.state) if c.get("resume") else None,
                                                "started": now - 400, "ended": now, "record_written": rec.stat().st_mtime if rec.exists() else None, "loggers_ran": True}))
        return d

    def case(self, name, accepted=None, **q):
        return run.judge_case(self.s, name, self.leg(name, **q), accepted)


class Set(Folders):
    def test_the_list_of_known_failures_is_that_of_the_recorded_runs(self):
        """No entry without a recorded miss, no miss without an entry, and a repeat of the recorded value is known and not worse."""
        s, seen = run.load_set(), {("wall_read", "S_error"): 0.02364, ("wall_read", "distance_error_spacings"): 0.2311}       # M1-115, f16_read_accuracy
        for group in ("file", "film", "jet_fall", "known"):
            cases = json.loads((judges.ROOT / f"validation/runs/M1-118/{group}_cases_first_run/summary.json").read_text())["cases"]
            seen.update({(n, c): v["value"] for n, case in cases.items() for c, v in case["checks"].items() if v["word"].startswith("fails")})
        blob = json.loads((judges.ROOT / "validation/runs/M1-118/blob_flight_cause/summary.json").read_text())
        seen[("blob_flight", "worst_place_off_spacings")] = blob["judge_reproduction"]["morris"]["judges_flight"]["worst_place_off_spacings"]
        self.assertEqual({(k["case"], k["check"]) for k in s["known_failures"]}, set(seen))
        self.assertEqual(len(s["known_failures"]), len(seen))
        for (n, c), value in seen.items():
            self.assertEqual(run.word(s["cases"][n]["checks"][c]["limit"], value, None, run.known_failure(s, n, c)), "fails, known", (n, c))

    def test_every_word(self):
        below, last = {"below": 1.0}, {"last": 1.2, "scatter": 0.1}
        for args, want in (((below, 0.9), "passes"), ((below, 1.0), "fails, new"), ((below, 1.1, 0.9), "fails, new"), ((below, 1.1, 1.2), "fails, new"),
                           ((below, 1.2, None, last), "fails, known"), ((below, 1.29, None, last), "fails, known"), ((below, 1.31, None, last), "fails, known and worse"),
                           ((below, 0.9, None, last), "passes, was failing"), ((below, 0.9, 1.1), "passes, was failing"), ((below, None), "cannot be told"), ((below, math.nan), "cannot be told"),
                           (({"range": [0.6, 0.63]}, 0.5, None, {"last": 0.72, "scatter": 0.0}), "fails, known and worse"), (({"range": [0.6, 0.63]}, 0.7, None, {"last": 0.72, "scatter": 0.0}), "fails, known"),
                           (({"of_accepted": 0.02}, 1.0), "cannot be told"), (({"of_accepted": 0.02}, 1.019, 1.0), "passes"), (({"of_accepted": 0.02}, 1.021, 1.0), "fails, new"),
                           (({"equals": True}, False), "fails, new"), (({"at_most": 0}, 0), "passes")):
            self.assertEqual(run.word(*args), want, args)
        self.assertEqual(run.worst(["passes", "fails, known", "cannot be told"]), "cannot be told")

    def test_each_figure_inside_and_outside_its_limit(self):
        for name, check, good, bad in (("rest_4mm", "sump_scatter_pa", {"scatter": 99.0}, {"scatter": 101.0}), ("rest_4mm", "housing_guard_uses", {}, {"housing_uses": 1}), ("rest_4mm", "program_checks", {}, {"accept": False}),
                                       ("ring_2mm", "drag_D_14ms", {"D": 0.76}, {"D": 0.74}), ("ring_2mm", "drag_D_14ms", {"D": 1.24}, {"D": 1.26}), ("ring_2mm", "deepest_oil_in_wall_spacings", {"deepest": 0.5}, {"deepest": 0.51}),
                                       ("ring_2mm", "oil_inside_gap", {}, {"lost": 1}), ("splash_4mm", "sump_scatter_pa", {"scatter": 123.0}, {"scatter": 125.0}), ("splash_4mm", "runaways", {}, {"runaways": 1}),
                                       ("splash_4mm", "torque_nm", {"torque": 0.101}, {"torque": 0.099}), ("splash_4mm", "torque_nm", {"torque": 0.199}, {"torque": 0.201}), ("splash_4mm", "late_bath_spread_pct", {"spread": 0.49}, {"spread": 0.51}),
                                       ("splash_4mm", "put_back_pct", {"put_back": 66}, {"put_back": 67}), ("splash_4mm", "ledger_closes", {}, {"ledger_ok": False}), ("splash_4mm", "program_checks", {}, {"accept": False}),
                                       ("mixed_2mm", "runaways", {"runaways": 1}, {"runaways": 2}), ("mixed_2mm", "ledger_closes", {}, {"ledger_ok": False}), ("mixed_2mm", "program_checks", {}, {"accept": False})):
            for q, want in ((good, "passes"), (bad, "fails, new")):
                r = self.case(name, **q)
                self.assertEqual({k: v["word"] for k, v in r["checks"].items() if k == check}, {check: want}, (name, q, r["why"]))
                others = {v["word"] for k, v in r["checks"].items() if k != check and not (name == "mixed_2mm" and k == "torque_nm")}
                self.assertLessEqual(others, {"passes"}, (name, check, q))

    def test_figures_are_the_ones_put_in(self):
        v = {k: q["value"] for k, q in self.case("splash_4mm")["checks"].items()}
        self.assertEqual((v["sump_scatter_pa"], v["torque_nm"], v["late_bath_spread_pct"], v["put_back_pct"], v["runaways"]), (65.0, 0.145, 0.005, round(3500 / 41510, 4), 0))
        self.assertAlmostEqual(self.case("ring_2mm")["checks"]["drag_D_14ms"]["value"], 0.91, 4)

    def test_mixed_torque_needs_the_accepted_record(self):
        q = self.case("mixed_2mm")["checks"]["torque_nm"]
        self.assertEqual((q["value"], q["word"], q["why"]), (0.12, "cannot be told", "no accepted record yet"))
        accepted = lambda v: {"cases": {"mixed_2mm": {"values": {"torque_nm": v}, "psps": 1.0e6}}}
        r = self.case("mixed_2mm", accepted(0.1185))
        self.assertEqual((r["checks"]["torque_nm"]["word"], r["word"], round(r["speed_against_accepted"], 6)), ("passes", "passes", 1.2))
        self.assertEqual(self.case("mixed_2mm", accepted(0.117))["checks"]["torque_nm"]["word"], "fails, new")

    def test_missing_stopped_refused(self):
        self.assertEqual(run.judge_case(self.s, "rest_4mm", self.tmp / "nothing", None)["word"], "missing")
        for q, want, why in (({"mode": "stop"}, "stopped", "not finite"), ({"mode": "late"}, "stopped", "time limit"), ({"stopped": "too much oil taken out"}, "stopped", "too much oil"), ({"steps": 10999}, "stopped", "10999 steps"),
                             ({"mode": "refuse"}, "refused", "option is refused"), ({"particles": 41511}, "refused", "41511 particles")):
            r = self.case("splash_4mm", **q)
            self.assertEqual(r["word"], want, q)
            self.assertIn(why, r["why"])
            self.assertEqual(r["checks"], {})

    def test_shared_card_never_passes(self):
        for q in ({"pids": ("77", "78")}, {"pids": ()}, {"device": "NVIDIA GeForce RTX 3090"}):
            r = self.case("ring_2mm", **q)
            self.assertEqual({v["word"] for v in r["checks"].values()}, {"cannot be told"}, q)
            self.assertIsNotNone(r["speed_unusable"])
        self.assertEqual(self.case("ring_2mm", pids=("77", "78"), D=0.5)["checks"]["drag_D_14ms"]["word"], "fails, new")

    def test_speed(self):
        v = run.read_leg(self.s, "splash_4mm", self.leg("splash_4mm", saving=2.0))["speed"]
        self.assertAlmostEqual(v["psps"] / 3.6e6, 1.0, 6)                                     # 30 saves of 2 s are not steps
        self.assertEqual((v["steps"], v["loop_basis"], v["stages"], v["not_covered_s"]), (11000, "elapsed_s", {}, None))
        v = run.read_leg(self.s, "mixed_2mm", self.leg("mixed_2mm"))["speed"]
        self.assertEqual(v["steps"], 400)                                                     # not the steps and the 100 s before the state
        self.assertAlmostEqual(v["psps"] / 1.2e6, 1.0, 6)
        v = run.read_leg(self.s, "splash_4mm", self.leg("splash_4mm", saving=0.0, wall_time=100.0))["speed"]
        self.assertEqual((v["loop_basis"], round(v["psps"])), ("wall_time_s", round(41510 * 11000 / 100)))
        v = run.read_leg(self.s, "ring_2mm", self.leg("ring_2mm"))["speed"]
        self.assertAlmostEqual(v["not_covered_s"], 0.4 * v["loop_s"], 6)                      # the wait for the card is not counted twice
        self.assertEqual(v["peak_memory_mib"], 34)

    def test_clock_log_missing(self):
        self.assertIn("clock log", run.speed_problem(self.s, run.read_leg(self.s, "ring_2mm", self.leg("ring_2mm", log_share=0.04))))
        self.assertIsNone(run.speed_problem(self.s, run.read_leg(self.s, "ring_2mm", self.leg("ring_2mm"))))

    def speed_case(self, name="ring_2mm", rates=(1.0, 1.0, 1.0, 1.0), clocks=(1100,) * 4, change=None):
        type(self).count += 1
        d = self.tmp / f"speed_{self.count}"
        for leg, r, c in zip(("A1", "B1", "A2", "B2"), rates, clocks):
            q = {"psps": GOOD[name]["psps"] * r, **((change or {}).get(leg[0], {}))}
            self.leg(name, d / leg, clock=c, save=1 if name != "ring_2mm" else None, **q)
        return run.judge_speed_case(self.s, name, d)

    def test_speed_ratio_and_noise(self):
        c = self.speed_case("splash_4mm", rates=(1.0, 1.2, 1.01, 1.212), clocks=(1000, 1050, 1000, 1050))
        self.assertEqual((c["word"], c["why"]), ("told", []))
        self.assertAlmostEqual(c["ratio"], 1.2, 6)
        self.assertAlmostEqual(c["pairs"][0]["ratio_over_clock"], 1.2 / 1.05, 6)
        c = self.speed_case("splash_4mm", rates=(1.0, 1.2, 1.03, 1.2))
        self.assertEqual(c["word"], "cannot be told")
        self.assertIn("two runs of A differ by 3.0 %", c["why"][0])
        self.assertEqual(self.speed_case("splash_4mm", change={"B": {"mode": "stop"}})["word"], "cannot be told")

    def speed_folder(self, ring=(1.0, 1.0, 1.0, 1.0), ring_leg=None, **rates):
        """A whole speed run: rates of A1, B1, A2, B2 per case, and what is wrong with run B1 of the ring."""
        type(self).count += 1
        out = self.tmp / f"speed_folder_{self.count}"
        for n in run.names(self.s, "speed"):
            for leg, r in zip(("A1", "B1", "A2", "B2"), ring if n == "ring_2mm" else rates.get(n, (1.0,) * 4)):
                self.leg(n, out / n / leg, save=10 if n != "ring_2mm" else None, psps=GOOD[n]["psps"] * r, **(ring_leg or {} if (n, leg) == ("ring_2mm", "B1") else {}))
        return out

    def test_ring_speed_is_reported_and_never_ruled(self):
        """Planner decision after the first run: the ring waits for the host on every step. Neither its noise nor its ratio decides; a bad run still does."""
        c = self.speed_case(rates=(1.0, 0.8, 1.05, 0.9))
        self.assertEqual((c["word"], len(c["why"]), round(c["ratio"], 3)), ("not judged", 2, round((0.8 + 0.9 / 1.05) / 2, 3)))
        self.assertAlmostEqual(c["pairs"][0]["gpu_stages_ratio"], 0.8, 6)                     # the made-up stages take a fixed share of the loop
        self.assertIsNone(self.speed_case("splash_4mm")["pairs"][0]["gpu_stages_ratio"])      # no stages in that record
        new = {"mode": "speed", "sha256": {"binary": "new", "against": "old"}, "revision": {"binary": "new", "against": "old"}}
        same = {**new, "sha256": dict.fromkeys(("binary", "against"), "x")}
        faster, loud = {"mixed_2mm": (1.0, 1.2, 1.0, 1.2)}, (1.0, 0.8, 1.05, 0.9)
        for q, meta, want in ((dict(ring=loud, **faster), new, "kept"), (dict(ring=(1.0, 1.2, 1.0, 1.2)), new, "not kept: no case gained"), (dict(ring=loud), same, "the measurement passes"),
                              (dict(splash_4mm=(1.0, 0.97, 1.0, 0.97), **faster), new, "not kept: a case lost"), (dict(fresh_2mm=(1.0, 0.97, 1.0, 0.97), **faster), new, "not kept: a case lost"),
                              (dict(mixed_2mm=(1.0, 1.2, 1.03, 1.2)), new, "cannot be told"), (dict(ring_leg={"mode": "stop"}, **faster), new, "cannot be told"),
                              (dict(ring_leg={"pids": ("77", "78")}, **faster), new, "cannot be told"), (dict(ring_leg={"log_share": 0.04}, **faster), new, "cannot be told")):
            r, text, good = run.judge_speed(self.s, self.speed_folder(**q), meta, None)
            self.assertTrue(r["speed"].startswith(want), (q, r["speed"], r["why"]))
            self.assertEqual((good, "**not judged**" in text), (want in ("kept", "the measurement passes"), "ring_leg" not in q), q)
        folder = self.speed_folder(**faster)
        shutil.rmtree(folder / "ring_2mm/A2")
        self.assertEqual(run.judge_speed(self.s, folder, new, None)[0]["speed"], "cannot be told")
        self.assertIn("it waits for the host on every step", text)

    def test_accepted_record_in_git(self):
        """What accepted.json holds fits the set of today: the same scheme, every judged figure, and no failure that is not entered as known."""
        a = run.accepted_record()
        self.assertEqual((a["scheme_sha256"], a["card"], a["set"]), (self.s["scheme"]["sha256"], self.s["device"], "quick"))
        self.assertEqual([*a["cases"]], run.names(self.s, "quick") + ["wall_read"])
        for n, c in a["cases"].items():
            self.assertEqual([*c["values"]], [*self.s["cases"][n]["checks"]], n)
            for k, v in c["values"].items():
                self.assertNotIn(run.word(self.s["cases"][n]["checks"][k]["limit"], v, v, run.known_failure(self.s, n, k)), run.BAD, (n, k))

    def test_tolerance_from_the_spread(self):
        """The rule the planner fixed before any draw: 3 sqrt(2) s, rounded up to 0.5 % or 0.05 points, never below 2 % and 0.1 points, no torque above 10 %."""
        torque, share = (lambda v, n=n: drift_draws.tolerance_of(drift_draws.RULE[n], v) for n in ("torque_nm", "put_back_pct"))
        pair = lambda mean, s, n=10: [mean - s * math.sqrt((n - 1) / n), mean + s * math.sqrt((n - 1) / n)] * (n // 2)   # ten values with exactly this s
        wide = 3 * math.sqrt(2)
        for want, v in ((0.02, pair(0.14, 0.0)), (0.02, pair(0.14, 0.14 * 0.0199 / wide)), (0.025, pair(0.14, 0.14 * 0.0201 / wide)), (0.085, pair(0.14, 0.14 * 0.0801 / wide)), (0.1, pair(0.14, 0.14 * 0.0999 / wide)), (None, pair(0.14, 0.14 * 0.1001 / wide))):
            self.assertEqual(torque(v)["tolerance"], want, v)
        for want, v in ((0.1, pair(0.08, 0.0)), (0.1, pair(0.08, 0.0999 / wide)), (0.15, pair(0.08, 0.1001 / wide)), (0.6, pair(0.08, 0.5999 / wide))):
            self.assertEqual(share(v)["tolerance"], want, v)
        q = torque([0.1447, 0.1413])
        self.assertAlmostEqual(q["s"], 0.0034 / math.sqrt(2) / 0.143, 12)                     # by hand: two values, sample standard deviation over their mean
        self.assertEqual(q["tolerance"], 0.075)                                               # 3 * 0.0034 / 0.143 = 7.13 %

    def test_speed_mode_saves_only_before_the_last_step(self):
        """The rule of saved_state.rs: step k is saved if it is the last but one, or a multiple of the interval counted from t = 0."""
        for n, d, _, start, save in run.plan(self.s, "speed", {"binary": "B", "against": "A"}, pathlib.Path("out"), self.state):
            if save is None:
                continue
            c = self.s["cases"][n]
            first = judges.read_saved(self.state)[0]["step"] if start else 0
            steps, end = first + c["steps"], c.get("end_time_s") or json.loads(self.paths[n].read_text())["scene"]["wcsph"]["end_time_s"]
            every = math.ceil(save / (end / steps) - 1e-6)
            self.assertEqual([k for k in range(first + 1, steps) if k + 1 == steps or k % every == 0], [steps - 1], d)

    def test_speed_rule(self):
        case = lambda r, word="told", n="x": {"case": n, "word": word, "why": ["noise"], "ratio": r, "pairs": [{"ratio": r}, {"ratio": r}]}
        for rates, same, want in (((1.05, 0.98), False, "kept"), ((1.049, 1.0), False, "not kept: no case"), ((1.5, 0.97), False, "not kept: a case lost"), ((1.01, 0.99), True, "the measurement passes"), ((1.03, 1.0), True, "the measurement fails")):
            self.assertTrue(run.speed_verdict(self.s, [case(r) for r in rates], same)[0].startswith(want), rates)
        self.assertEqual(run.speed_verdict(self.s, [case(1.5), case(1.0, "cannot be told")], False)[0], "cannot be told")

    def test_the_table_names_the_option_of_the_new_program(self):
        out = self.tmp / "with_option"
        for n in run.names(self.s, "speed"):
            for leg in ("A1", "B1", "A2", "B2"):
                self.leg(n, out / n / leg, save=10 if n != "ring_2mm" else None, psps=GOOD[n]["psps"] * (1.2 if leg[0] == "B" and n == "mixed_2mm" else 1.0))
        meta = {"mode": "speed", "sha256": dict.fromkeys(("binary", "against"), "x"), "revision": {"binary": "new", "against": "old"}}
        plain, text, _ = run.judge_speed(self.s, out, meta, None)
        self.assertEqual((plain["same_program"], "reorder" in text), (True, False))
        r, text, good = run.judge_speed(self.s, out, {**meta, "new_options": ["--reorder-every", "1000"]}, None)
        self.assertEqual((r["same_program"], r["speed"].split(":")[0], good), (False, "kept", True), r["why"])   # one program, but not one way to run it
        for named in ("Not byte for byte", "wall_map_guard.totals[]: impulse_n_s, moment_origin_nm_s, energy_j, moved_m", "torque_about_axis_nm", "scene.history[]", "1e-12", "in no fixed order"):
            self.assertIn(named, text)
        self.assertIn("new (B) `new` **with `--reorder-every 1000` in the scenes**", text)

    def test_exact_parity(self):
        alike = {"B": {"memory": 99.0, "saving": 0.2}}
        c = self.speed_case("splash_4mm", rates=(1.0, 1.1, 1.0, 1.1), change=alike)
        self.assertEqual(c["same"], {"A1-A2": [], "B1-B2": [], "A1-B1": []})                  # time, memory, path: not a difference
        for change, want in (({"frame": "# t_s=1\nid,x\n1,0.6\n"}, "frames/frame_4.csv"), ({"hash": "other"}, "/scene/final_state_fnv1a64"), ({"torque": math.nextafter(0.145, 1)}, "/scene/body_loads/bodies/0/series/0/2")):
            self.assertIn(want, self.speed_case("splash_4mm", change={"B": change})["same"]["A1-B1"])
        a = {"code_revision": "x", "scene": {"v": [1.0, 2], "performance": {"elapsed_s": 1}}}
        c = self.speed_case("splash_4mm", change={"B": {"guard_impulse": -0.25 * (1 + 9e-13)}})
        self.assertEqual(c["same"], {"A1-A2": [], "B1-B2": [], "A1-B1": []})                  # the rule of the next test is in force here
        self.assertEqual(run.differences(run.comparable(a), run.comparable({"code_revision": "y", "scene": {"v": [1.0, 2], "performance": {"elapsed_s": 2}}})), [])
        self.assertEqual(run.differences(run.comparable(a), run.comparable({"scene": {"v": [1.0, 3], "performance": {}, "new": 1}})), ["/scene/new", "/scene/v/1"])

    def test_sums_in_any_order(self):
        """What the card adds in any order: equal within 1e-12 of the largest component of the vector, in that sample, over both runs. All else is exact."""
        tiny = 1.2345e-8                                                                      # a component that nearly cancels beside 0.2
        scene = {"history": [[0.5, 0.25, [-0.2, 0.1, tiny], [0.01, -21.0, tiny]]], "steps": 7, "final_state_fnv1a64": "x",
                 "wall_map_guard": {"uses": 3, "totals": [{"uses": 3, "impulse_n_s": [0.2, tiny, 0.0], "moment_origin_nm_s": [tiny, 0.0, 0.2], "energy_j": -3e-6, "moved_m": 0.6}]},
                 "body_loads": {"bodies": [{"series": [[0.5, [0.2, tiny, 0.0], tiny, [0.0, tiny, -0.2]]]}], "moving_bodies_moment_about_global_origin_nm": [[0.2, 0.0, tiny]],
                                "sum_check": {"force_max_abs_n": 5e-14}}}
        row = "body_loads/bodies/0/series/0"
        near, far = 1.9e-13, 2.1e-13                                                         # 1e-12 times 0.2 lies between
        vector = [("wall_map_guard/totals/0/impulse_n_s/1", near, far), ("wall_map_guard/totals/0/impulse_n_s/2", near, far), ("wall_map_guard/totals/0/moment_origin_nm_s/0", near, far),
                  (f"{row}/1/1", near, far), (f"{row}/2", near, far), (f"{row}/3/1", near, far), ("body_loads/moving_bodies_moment_about_global_origin_nm/0/2", near, far),
                  ("history/0/2/2", near, far), ("history/0/3/2", 2.09e-11, 2.11e-11)]
        itself = [("wall_map_guard/totals/0/energy_j", 2.9e-18, 3.1e-18), ("wall_map_guard/totals/0/moved_m", 5.9e-13, 6.1e-13)]
        last_digit = [f"{row}/0", "history/0/0", "history/0/1", "body_loads/sum_check/force_max_abs_n"]

        def same(block, at, new):
            """Where a record with another value at one place differs, whichever of the two runs has it."""
            other, *keys = copy.deepcopy(scene), *(int(k) if k.isdigit() else k for k in at.split("/"))
            o = other
            for k in keys[:-1]:
                o = o[k]
            o[keys[-1]] = new(o[keys[-1]])
            folders = [self.tmp / f"any_order_{q}" for q in "ab"]
            for d, r in zip(folders, (scene, other)):
                d.mkdir(exist_ok=True)
                (d / "record.json").write_text(json.dumps({block: r}))
            there, back = run.same_run(self.s, *folders), run.same_run(self.s, *folders[::-1])
            self.assertEqual(there, back)
            return there

        for at, inside, outside in vector + itself:
            self.assertEqual(same("scene", at, lambda v: v + inside), [], at)
            self.assertEqual(same("scene", at, lambda v: v + outside), [f"/scene/{at}"], at)
            self.assertEqual(same("scene", at, lambda v: None), [f"/scene/{at}"], at)
            self.assertEqual(same("scene", at, lambda v: math.nan), [f"/scene/{at}"], at)
        for at in last_digit:
            self.assertEqual(same("scene", at, lambda v: math.nextafter(v, 1)), [f"/scene/{at}"], at)
        for at in ("steps", "wall_map_guard/uses", "wall_map_guard/totals/0/uses"):
            self.assertEqual(same("scene", at, lambda v: v + 1), [f"/scene/{at}"], at)
        self.assertEqual(same("couette", "wall_map_guard/totals/0/impulse_n_s/1", lambda v: v + near), [])   # the ring has the guard too
        self.assertEqual(same("couette", "history/0/2/2", lambda v: v + near), ["/couette/history/0/2/2"])   # but other columns in its history

    def test_order_test_repeats_are_identical(self):
        """One program, one start state, twice each from two orders in memory, on the card: the same run under the rule."""
        d = pathlib.Path("/work/particlesimulation/.agent-runs/R26/M1-115-order-test/run")
        legs = [d / n / "record.json" for n in ("A1", "A2", "B1", "B2")]
        if not all(p.is_file() for p in legs):
            self.skipTest(f"the records of the order test are absent: {d}")
        raw = [run.comparable(json.loads(p.read_text())) for p in legs]
        for k in (0, 2):
            self.assertNotEqual(run.differences(*raw[k:k + 2]), [])                          # byte for byte they are not
            self.assertEqual(run.same_run(self.s, legs[k].parent, legs[k + 1].parent), [])

    def test_parity_within_tolerance(self):
        for q, name, figure, want in (({"torque": 0.1522}, "splash_4mm", "torque_nm", True), ({"torque": 0.1523}, "splash_4mm", "torque_nm", False), ({"put_back": 76}, "splash_4mm", "put_back_pct", True),
                                      ({"put_back": 77}, "splash_4mm", "put_back_pct", False), ({"torque": 0.1223}, "mixed_2mm", "torque_nm", True), ({"torque": 0.1225}, "mixed_2mm", "torque_nm", False)):
            self.assertIs(self.speed_case(name, change={"B": q})["tolerance"][figure]["inside"], want, q)
        self.assertIsNone(run.tolerance({"relative": 0.02}, None, 1.0)["inside"])
        c = self.speed_case("splash_4mm")["checks"]["sump_scatter_pa"]
        self.assertEqual((c["new"], c["word"]), (None, "cannot be told"))                     # no saved states in speed mode

    def test_known_failures_are_checked(self):
        for change, why in ((lambda k: k.update(limit={"below": 0.03}), "is not the limit"), (lambda k: k.update(last=0.01), "does not fail"), (lambda k: k.update(check="x"), "no such check")):
            s = json.loads(run.SET_FILE.read_text())
            change(s["known_failures"][0])
            keep, run.SET_FILE = run.SET_FILE, self.tmp / "other.json"
            run.SET_FILE.write_text(json.dumps(s))
            try:
                with self.assertRaisesRegex(run.Refused, why):
                    run.load_set()
            finally:
                run.SET_FILE = keep

    def test_wall_read(self):
        log = self.tmp / "wall.log"
        rows = lambda s, d, rev=REV, end="# exit 0": f"# revision {rev}\nrunning\n" + "".join(json.dumps({"worst_f32": v}) + "\n" for v in ([0.01, 0.02, 0, 0, 0.1, 0], [s, 0.04, 0, 0, d, 0])) + end + "\n"
        for text, want in ((rows(0.02364, 0.2311), "fails, known"), (rows(0.0237, 0.2311), "fails, known and worse"), (rows(0.019, 0.19), "passes, was failing"), (rows(0.02, 0.2, "b" * 40), "refused"),
                           (rows(0.02, 0.2, REV + "-dirty"), "refused"), (rows(0.02, 0.2, end="# exit 101"), "stopped")):
            log.write_text(text)
            self.assertEqual(run.judge_wall_read(self.s, log, REV, None)["word"], want, text[-40:])
        self.assertEqual(run.judge_wall_read(self.s, None, REV, None)["word"], "missing")

    def test_cases_carry_the_locked_scheme(self):
        scheme, not_tested = run.scheme_of(self.s), [n for n, c in self.s["cases"].items() if "scheme_not_tested" in c]
        self.assertEqual(not_tested, ["drain_n10", "emitter_n10"])                             # no other case may leave the locked scheme out
        for n in not_tested:
            self.assertEqual(json.loads(self.paths[n].read_text()), json.loads((judges.ROOT / f"validation/runs/M1-033/cases/{n}.json").read_text()))
        for n, p in self.paths.items():
            c = self.s["cases"][n]
            if n in not_tested:
                continue
            w = run.solver_options(json.loads(p.read_text()), c["block"])
            self.assertEqual({k: w[k] for k in scheme if w[k] != scheme[k]}, {k: v for k, v in c.get("own_options", {}).items() if k in scheme}, n)
            for k, v in c.get("own_options", {}).items():
                self.assertEqual(w[k], v)
        self.assertEqual([n for n, c in self.s["cases"].items() if c.get("own_options")], ["ring_2mm", "couette_050", "film_roll", "film_thin", "jet_032", "fall_4mm"])
        self.assertEqual(self.s["cases"]["fall_4mm"]["own_options"], {"wall_velocity": "mirror"})
        self.assertEqual(self.s["cases"]["jet_032"]["own_options"], {k: json.loads((judges.ROOT / "validation/runs/M1-047/jet/cases/base.json").read_text())["dam_break"]["wcsph"][k] for k in ("cfl", "speed_guard_fraction")})
        self.assertEqual(len(self.s["cases"]["ring_2mm"]["own_options"]), 3)
        self.assertEqual(self.s["cases"]["couette_050"]["own_options"], {"wall_velocity": "mirror", "viscosity_form": "morris"})


def liquid_of(scene):
    """The particles the program starts a scene with: the rule of case.rs, lattice_state, for a box with cylinders and boxes in it."""
    dp, size, gap = scene["spacing_m"], scene["housing"]["size_m"], scene["clearance_spacings"] * scene["spacing_m"]
    n = [int(v / dp * (1 + 1e-9)) for v in (size[0], scene["fill_height_m"], size[2])]
    x = np.stack(np.meshgrid(*[(np.arange(k) + 0.5) * dp for k in n], indexing="ij"), -1).reshape(-1, 3)
    for b in scene["bodies"]:
        (kind, q), = b["shape"].items()
        d = x - q["centre_m"]
        if kind == "cylinder":
            d = np.stack([np.hypot(d[:, 0], d[:, 1]) - q["radius_m"], abs(d[:, 2]) - q["length_m"] / 2], 1)
        else:
            d = abs(d) - np.array(q["size_m"]) / 2
        x = x[(d > 0).any(1) & (np.linalg.norm(np.maximum(d, 0), axis=1) >= gap)]
    return x


class FileCases(Folders):
    """The cases of group `files`: their case files, and each judge on made-up runs."""

    def scene(self, name):
        return json.loads(self.paths[name].read_text())["scene"]

    def test_liquid_at_the_start(self):
        for name in ("rest_4mm", "rest_edges_4mm", "two_rollers"):
            self.assertEqual(len(liquid_of(self.scene(name))), self.s["cases"][name]["particles"], name)
        t = json.loads(self.paths["tank_h40"].read_text())
        self.assertEqual(math.prod(round(t[k] / t["spacing_m"]) for k in ("tank_length_x_m", "tank_width_y_m", "fill_height_m")), self.s["cases"]["tank_h40"]["particles"])
        c = json.loads(self.paths["couette_050"].read_text())["couette"]                      # couette.rs, ring_points
        rings = [c["r_inner_m"] + (k + 0.5) * c["spacing_m"] for k in range(round((c["r_outer_m"] - c["r_inner_m"]) / c["spacing_m"]))]
        self.assertEqual(round(c["length_z_m"] / c["spacing_m"]) * sum(round(2 * math.pi * r / c["spacing_m"]) for r in rings), self.s["cases"]["couette_050"]["particles"])
        b = json.loads(self.paths["blob_flight"].read_text())["dam_break"]
        self.assertEqual(b["slab_layers"] * math.prod(round(v / b["spacing_m"]) for v in b["column_m"]), self.s["cases"]["blob_flight"]["particles"])

    def test_box_under_the_oil(self):
        c = self.scene("rest_edges_4mm")
        box = c["bodies"][1]["shape"]["box"]
        lo, hi = ([m + s * v / 2 for m, v in zip(box["centre_m"], box["size_m"])] for s in (-1, 1))
        x, reach = liquid_of(c), 3 * c["spacing_m"]
        self.assertFalse(((x > lo) & (x < hi)).all(1).any())
        for k, top in enumerate((c["housing"]["size_m"][0], c["fill_height_m"], c["housing"]["size_m"][2])):
            self.assertGreaterEqual(min(lo[k], top - hi[k]), reach - 1e-12)                   # oil on every side, deeper than the sums reach
            for face in (lo[k], hi[k]):
                self.assertAlmostEqual(face / c["spacing_m"], round(face / c["spacing_m"]), 9)
        self.assertGreater(lo[0] - reach, 0.012)                                              # inside the region of the scatter (M1-108)
        self.assertLess(hi[0] + reach, 0.250)
        near = (x[:, 1] > 0.008) & (x[:, 1] < 0.052) & (np.maximum(np.maximum(lo - x, x - hi), 0).max(1) < c["spacing_m"])
        self.assertGreater(near.sum(), 1000)                                                  # so the layer at the box counts in the scatter
        still = self.scene("rest_4mm")
        self.assertEqual({**c, "bodies": c["bodies"][:1]}, still)                             # nothing else differs from case 1

    def test_block_touches_no_wall(self):
        c = json.loads(self.paths["blob_flight"].read_text())["dam_break"]
        t, reach = np.linspace(0, c["wcsph"]["end_time_s"], 301), 3 * c["spacing_m"]
        x = c["column_origin_m"][0] + c["initial_velocity_m_s"][0] * t
        y = c["column_origin_m"][1] + c["initial_velocity_m_s"][1] * t - c["wcsph"]["gravity_m_s2"] * t**2 / 2
        gaps = [x.min(), (c["tank_size_m"][0] - x - c["column_m"][0]).min(), y.min(), (c["tank_size_m"][1] - y - c["column_m"][1]).min()]
        for got, want in zip(gaps, (0.1, 0.1, 0.6 - 0.44145, 0.1)):
            self.assertAlmostEqual(got, want, 9)
        self.assertGreater(min(gaps), 6 * reach)
        self.assertEqual((c["wcsph"]["hydrostatic_init"], c["wcsph"]["damping_time_s"]), (False, 0.0))     # nothing else acts on the block

    def test_rollers_are_their_own_mirror_image(self):
        c = self.scene("two_rollers")
        middle, x = c["housing"]["size_m"][0], liquid_of(c)
        order = lambda a: a[np.lexsort(np.round(a / c["spacing_m"], 3).T)]
        self.assertLess(abs(order(x) - order(np.stack([middle - x[:, 0], x[:, 1], x[:, 2]], 1))).max(), 1e-15 * 1e3)
        a, b = c["bodies"]
        (sa,), (sb,) = a["shape"].values(), b["shape"].values()
        self.assertAlmostEqual(sa["centre_m"][0] + sb["centre_m"][0], middle, 12)
        self.assertEqual((sa["centre_m"][1:], sa["radius_m"], sa["length_m"], a["ramp_s"], a["omega_rad_s"]), (sb["centre_m"][1:], sb["radius_m"], sb["length_m"], b["ramp_s"], -b["omega_rad_s"]))
        self.assertLessEqual(a["ramp_s"], self.s["cases"]["two_rollers"]["window_s"][0])

    def test_each_figure_inside_and_outside_its_limit(self):
        for name, check, good, bad in (
                ("tank_h40", "worst_pressure_error_pct", {"errors": [0.0199, 0.01, 0.0]}, {"errors": [0.0, 0.01, 0.0201], "exit": 1}), ("tank_h40", "worst_pressure_error_pct", {"errors": [-0.0199, 0.01, 0.0]}, {"errors": [0.0, -0.0201, 0.01]}),
                ("tank_h40", "fastest_mm_s", {"fastest": 0.00989}, {"fastest": 0.00991}), ("tank_h40", "none_lost", {}, {"lost": 1}),
                ("rest_edges_4mm", "sump_scatter_pa", {"scatter": 99.0}, {"scatter": 101.0}), ("rest_edges_4mm", "housing_guard_uses", {}, {"housing_uses": 1}), ("rest_edges_4mm", "box_guard_uses", {}, {"box_uses": 1}),
                ("rest_edges_4mm", "program_checks", {}, {"accept": False}),
                ("couette_050", "profile_error_pct", {"profile": 0.0299}, {"profile": 0.0301}), ("couette_050", "torque_error_pct", {"torque": -0.0299}, {"torque": -0.0301, "exit": 1}), ("couette_050", "torque_error_pct", {"torque": 0.0299}, {"torque": 0.0301}),
                ("blob_flight", "centre_off_parabola_spacings", {"centre_off": 0.09}, {"centre_off": -0.11}), ("blob_flight", "worst_place_off_spacings", {"stray": 0.99}, {"stray": 1.01}),
                ("blob_flight", "worst_place_off_spacings", {"stray_along": -0.99}, {"stray_along": 1.01}), ("blob_flight", "worst_place_off_spacings", {"creep": 0.04}, {"creep": 0.3}),     # along the slab, across its end, and slowly
                ("two_rollers", "torque_difference_pct", {"second": 1.019}, {"second": 1.021}), ("two_rollers", "torque_difference_pct", {"second": 0.981}, {"second": -1.0}), ("two_rollers", "bodies_add_up", {}, {"adds_up": False}),
                ("two_rollers", "program_checks", {}, {"accept": False})):
            for q, want in ((good, "passes"), (bad, "fails, new")):
                r = self.case(name, **q)
                self.assertEqual({k: v["word"] for k, v in r["checks"].items()}, {k: want if k == check else "passes" for k in r["checks"]}, (name, q, r["why"]))

    def test_figures_are_the_ones_put_in(self):
        v = lambda name, **q: {k: round(c["value"], 4) for k, c in self.case(name, **q)["checks"].items()}
        self.assertEqual(v("tank_h40"), {"worst_pressure_error_pct": 1.2, "fastest_mm_s": 0.3, "none_lost": True})
        self.assertEqual(v("couette_050", torque=-0.355), {"profile_error_pct": 0.2, "torque_error_pct": 35.5})
        self.assertEqual(v("two_rollers", second=1.1, **{"from": 0.1})["torque_difference_pct"], round(100 * 0.1 / 1.05, 4))        # the start-up before 0.1 s does not count
        b = v("blob_flight", centre_off=0.05, stray=0.5)
        self.assertEqual((round(b["centre_off_parabola_spacings"], 2), round(b["worst_place_off_spacings"], 2)), (0.05, 0.5))

    def test_block_is_judged_on_all_ten_layers(self):
        """The first run (2026-12-20): particles that change the layer are still the same particles, so nothing is lost and their way along the slab counts."""
        r = self.case("blob_flight", hop=3, pressed=4)
        self.assertEqual({k: v["word"] for k, v in r["checks"].items()}, {"centre_off_parabola_spacings": "passes", "worst_place_off_spacings": "passes"}, r["why"])
        m = r["more"]
        self.assertAlmostEqual(r["checks"]["worst_place_off_spacings"]["value"], 0.6, 2)
        self.assertEqual((m["particles_judged"], m["times"], m["worst_place_off_at_s"], m["particles_beyond_one_spacing_at_the_end"]), (8000, 21, 0.3, 0))
        self.assertEqual([round(v, 3) for v in m["block_spacings"]["start"]], [39, 19])
        self.assertEqual((m["pressure_pa"]["lowest"], m["pressure_pa"]["highest"], len(m["pressure_pa"]["over_time"]), len(m["block_spacings"]["over_time"])), (-500, 0, 21, 21))
        self.assertEqual(self.case("blob_flight", stray=1.5)["more"]["particles_beyond_one_spacing_at_the_end"], 1)

    def test_a_missing_field_never_passes(self):
        for name, q, why in (("tank_h40", {"dry": True}, "three depths"), ("tank_h40", {"errors": [0.0, 0.0]}, "three depths"), ("tank_h40", {"without": ["mass_conserved"]}, "mass_conserved"), ("couette_050", {"without": ["torque_relative_error"]}, "torque_relative_error"),
                             ("couette_050", {"torque": math.nan}, ""), ("blob_flight", {"state_gone": 20}, "1 of 21 states are missing"), ("blob_flight", {"state_cut": 7}, "a particle is lost"), ("blob_flight", {"not_finite": 3}, "without a place"),
                             ("blob_flight", {"other_order_from": 0.3}, "another order"), ("blob_flight", {"other_order_from": 0.0}, "not the block"), ("blob_flight", {"other_case": {"state_times_s": [0.015, 0.3]}}, "not the block"),
                             ("two_rollers", {"torque": 0.0}, "under load"), ("two_rollers", {"without": ["body_loads"]}, "body_loads"), ("rest_edges_4mm", {"without": ["wall_map_guard"]}, "wall_map_guard")):
            r = self.case(name, **q)
            self.assertEqual(r["word"], "cannot be told", (name, q, r))
            self.assertIn(why, r["why"])

    def test_stopped_early(self):
        for name in run.names(self.s, "files"):
            for q, word in (({"mode": "stop"}, "stopped"), ({"mode": "late"}, "stopped"), ({"steps": self.s["cases"][name]["steps"] - 1}, "stopped"), ({"particles": 5}, "refused")):
                r = self.case(name, **q)
                self.assertEqual((r["word"], r["checks"]), (word, {}), (name, q))
            self.assertEqual(run.judge_case(self.s, name, self.tmp / "nothing", None)["word"], "missing")
            r = self.case(name, pids=("77", "78"))
            self.assertEqual({v["word"] for v in r["checks"].values()}, {"cannot be told"}, name)

    def test_speed_of_every_kind_of_record(self):
        for name in run.names(self.s, "files"):
            v = run.read_leg(self.s, name, self.leg(name))["speed"]
            self.assertAlmostEqual(v["psps"] / GOOD[name]["psps"], 1.0, 6, name)

    def test_pictures(self):
        d = self.leg("blob_flight")
        run.judge_case(self.s, "blob_flight", d, None)
        self.assertEqual(run.slices(d), str(d / "slices.png"))

    def test_group_and_limits(self):
        files = run.names(self.s, "files")
        self.assertEqual(files, ["tank_h40", "rest_edges_4mm", "couette_050", "blob_flight", "two_rollers"])
        self.assertEqual([(k["case"], k["check"]) for k in run.load_set()["known_failures"] if k["case"] in files],     # the misses of the first run
                         [("tank_h40", "fastest_mm_s"), ("rest_edges_4mm", "sump_scatter_pa"), ("couette_050", "torque_error_pct"), ("blob_flight", "worst_place_off_spacings")])
        self.assertFalse({*files} & {*self.s["later"]})
        self.assertLess(sum(self.s["cases"][n]["time_limit_s"] + 10 for n in files), 45 * 60)  # they end a hanging run before the launcher does
        self.assertEqual(run.names(self.s, "quick"), ["rest_4mm", "ring_2mm", "splash_4mm", "mixed_2mm"])
        self.assertEqual(run.names(self.s, "speed"), ["ring_2mm", "splash_4mm", "mixed_2mm", "fresh_2mm"])


def film_start(c):
    """The places a film case starts with: the rule of film.rs (start), written a second time."""
    R, dp, U, nu, g = c["r_inner_m"], c["spacing_m"], c["omega_rad_s"] * c["r_inner_m"], c["wcsph"]["viscosity_pa_s"] / c["density_kg_m3"], c["wcsph"]["gravity_m_s2"]
    q, nz = c["film"]["flow_over_largest"] * 2 / 3 * U * math.sqrt(U * nu / g), round(c["length_z_m"] / dp)

    def surface(a):
        h = np.full(a.shape, q / U)
        for _ in range(200):
            h = (q + g * h**3 * np.cos(a) / (3 * nu)) / U
        return np.sqrt(R * R + 2 * R * h) - R

    m = next(k for k in range(round(0.3 * nz), 99) if math.gcd(k, nz) == 1)
    out = []
    for kz in range(nz):
        for k in range(math.ceil(surface(np.zeros(1))[0] / dp)):
            r = R + (k + 0.5) * dp
            n = round(2 * math.pi * r / dp)
            a = 2 * math.pi * (np.arange(n) + 0.5 * ((k + kz) % 2)) / n
            s = surface(a)
            full = s >= (k + 1) * dp
            share = np.where(full, 0, ((R + np.maximum(s, k * dp))**2 - (R + k * dp)**2) * math.pi / n / dp**2)
            total = np.cumsum(share) + ((m * kz) % nz + 0.5) / nz
            put = full | (np.floor(total) > np.floor(total - share))
            out.append(np.stack([r * np.cos(a[put]), r * np.sin(a[put]), np.full(put.sum(), (kz + 0.5) * dp)], 1))
    return np.concatenate(out)


class FilmCases(Folders):
    """The cases of group `film`: their case files, the start state, and the judge on made-up runs."""

    def film(self, name):
        return json.loads(self.paths[name].read_text())["couette"]

    def test_case_files(self):
        roll, thin = self.film("film_roll"), self.film("film_thin")
        for name in ("film_roll", "film_thin"):                                               # the Rust tests read the committed files, the card gets these
            self.assertEqual(json.loads((judges.ROOT / f"cases/couette/{name}.json").read_text())["couette"], self.film(name))
        different = {"spacing_m", "length_z_m", "sample_every_steps"}
        self.assertEqual({k for k in roll if roll[k] != thin[k]}, different | {"film"})
        self.assertEqual({k for k in roll["film"] if roll["film"][k] != thin["film"][k]}, {"sectors"})
        self.assertEqual((roll["average_from_s"], roll["wcsph"]["end_time_s"], roll["film"]["off_film_spacings"]), (1.0, 1.25, 3.0))     # fixed in CASES.md before any run

    def test_start_state_and_steps(self):
        for name, arm in (("film_roll", 1.0304), ("film_thin", 1.0304)):
            c, want = self.film(name), self.s["cases"][name]
            x, dp, h, w = film_start(c), c["spacing_m"], 1.5 * c["spacing_m"], c["wcsph"]
            self.assertEqual(len(x), want["particles"], name)
            dt = min(0.25 * h / (c["sound_speed_m_s"] + 0.1), 0.125 * h * h * c["density_kg_m3"] / w["viscosity_pa_s"], 0.25 * math.sqrt(h / w["gravity_m_s2"]))
            self.assertEqual(math.ceil(w["end_time_s"] / dt), want["steps"], name)
            self.assertLess(abs(len(x) * dp**3 / c["length_z_m"] / 1.229318e-3 - 1), 0.01)    # volume and torque of CASES.md section 9
            self.assertLess(abs(c["density_kg_m3"] * w["gravity_m_s2"] * dp**3 * x[:, 0].sum() / c["length_z_m"] / 0.043798 / arm - 1), 0.02)

    def test_each_figure_inside_and_outside_its_limit(self):
        for name, check, good, bad in (
                ("film_roll", "torque_error_pct", {"torque": 0.0999}, {"torque": 0.1001, "exit": 1}), ("film_roll", "torque_error_pct", {"torque": -0.0999}, {"torque": -0.1001, "exit": 1}),
                ("film_roll", "rising_over_falling", {"ratio": 1.108}, {"ratio": 1.106}), ("film_roll", "rising_over_falling", {"ratio": 1.352}, {"ratio": 1.354}),
                ("film_roll", "thrown_off", {}, {"thrown_off": 1}), ("film_roll", "lost", {}, {"lost": 1, "exit": 1}),
                ("film_thin", "torque_error_pct", {"torque": 0.0999}, {"torque": 0.1001, "exit": 1}), ("film_thin", "torque_error_pct", {"torque": -0.0999}, {"torque": -0.1001, "exit": 1}), ("film_thin", "lost", {}, {"lost": 1, "exit": 1})):
            for q, want in ((good, "passes"), (bad, "fails, new")):
                r = self.case(name, **q)
                self.assertEqual({k: v["word"] for k, v in r["checks"].items()}, {k: want if k == check else "passes" for k in r["checks"]}, (name, q, r["why"]))

    def test_thickness_of_the_thin_film_is_reported_without_a_limit(self):
        r = self.case("film_thin", ratio=2.0, thrown_off=3)
        self.assertEqual((r["word"], set(r["checks"])), ("passes", {"torque_error_pct", "lost"}))
        self.assertEqual((r["more"]["rising_over_falling"], r["more"]["thrown_off"], r["more"]["guard_uses"]), (2.0, 3, 3))
        self.assertAlmostEqual(r["more"]["thickness_mm"]["rising"], 2 * 2.2274, 6)

    def test_a_missing_field_never_passes(self):
        for name in ("film_roll", "film_thin"):
            for q in ({"without": ["torque"]}, {"without": ["film"]}, {"without": ["wall_map_guard"]}, {"torque": math.nan}):
                r = self.case(name, **q)
                self.assertEqual(r["word"], "cannot be told", (name, q, r))
        self.assertEqual(self.case("film_roll", ratio=math.nan)["checks"]["rising_over_falling"]["word"], "cannot be told")

    def test_stopped_early(self):
        for name in ("film_roll", "film_thin"):
            for q, word, why in (({"mode": "stop"}, "stopped", "not finite"), ({"mode": "late"}, "stopped", "time limit"), ({"steps": 400}, "stopped", "400 steps"), ({"particles": 5}, "refused", "5 particles"),
                                 ({"film_stopped": "step 400, t = 0.1 s: max speed", "steps": 400, "exit": 1}, "stopped", "step 400, t = 0.1 s")):
                r = self.case(name, **q)
                self.assertEqual((r["word"], r["checks"]), (word, {}), (name, q))
                self.assertIn(why, r["why"])
            self.assertEqual(run.judge_case(self.s, name, self.tmp / "nothing", None)["word"], "missing")
            self.assertEqual({v["word"] for v in self.case(name, pids=("77", "78"))["checks"].values()}, {"cannot be told"}, name)

    def test_speed_and_pictures(self):
        for name in ("film_roll", "film_thin"):
            d = self.leg(name)
            self.assertAlmostEqual(run.read_leg(self.s, name, d)["speed"]["psps"] / GOOD[name]["psps"], 1.0, 6)
            run.judge_case(self.s, name, d, None)
            self.assertEqual(run.slices(d), str(d / "slices.png"))

    def test_group_and_limits(self):
        film = run.names(self.s, "film")
        self.assertEqual(film, ["film_roll", "film_thin"])
        self.assertFalse({k["case"] for k in run.load_set()["known_failures"]} & {*film})              # both runs stopped, so no figure has a value
        self.assertFalse({*film} & {*self.s["later"]})
        self.assertLess(sum(self.s["cases"][n]["time_limit_s"] + 10 for n in film), 45 * 60)   # they end a hanging run before the launcher does
        self.assertEqual(run.with_revision_case(self.s, film), [*film, "rest_4mm"])            # only a scene tells the revision without a card
        files = run.names(self.s, "files")
        self.assertEqual(run.with_revision_case(self.s, files), files)


class KnownCases(Folders):
    """The cases of group `known`: their case files, the exception from the locked scheme, and each judge on made-up runs."""

    def words(self, name, **q):
        r = self.case(name, **q)
        return {k: v["word"] for k, v in r["checks"].items()}, r

    def test_dam_case_is_the_draw_of_m1_021_with_the_locked_scheme(self):
        new, old = (json.loads(p.read_text())["dam_break"] for p in (self.paths["dam_5mm"], judges.ROOT / "validation/runs/M1-021/cases/dp5_c80_nom.json"))
        self.assertEqual({k for k in new if new[k] != old[k]}, {"frame_times_s", "wcsph"})
        scheme = run.scheme_of(self.s)
        self.assertEqual({k: v for k, v in old["wcsph"].items() if new["wcsph"].get(k) != v and k not in scheme}, {"wall_pressure_non_negative": True})
        blob = json.loads(self.paths["blob_flight"].read_text())["dam_break"]["wcsph"]        # every other difference to a case of the locked scheme is liquid, run control or a default
        defaults = {"h_ratio": 1.5, "wall_layers": 3, "cfl": 0.25, "damping_end_s": 0.0}
        self.assertEqual({k for k in {*blob, *new["wcsph"]} if blob.get(k, defaults.get(k)) != new["wcsph"].get(k)}, {"viscosity_pa_s", "end_time_s", "max_neighbours", "guard_interval_steps", "hydrostatic_init"})

    def test_start_and_steps(self):
        """The rules of derive in dam_break.rs and tank_drain.rs, written a second time."""
        for name in ("dam_5mm", "drain_n10", "emitter_n10"):
            (_, c), = json.loads(self.paths[name].read_text()).items()
            w, want, dp, h = c["wcsph"], self.s["cases"][name], c["spacing_m"], 1.5 * c["spacing_m"]
            dt = min(0.25 * h / (c["sound_speed_m_s"] + 0.1 * c["sound_speed_m_s"]), 0.125 * h * h * c["density_kg_m3"] / w["viscosity_pa_s"], 0.25 * math.sqrt(h / w["gravity_m_s2"]))
            self.assertEqual(math.ceil(w["end_time_s"] / dt), want["steps"], name)
            n = c["slab_layers"] * round(c["column_m"][0] / dp) * round(c["column_m"][1] / dp) if name == "dam_5mm" else round(c["tank_size_m"][0] / dp) * round(c["initial_fill_m"] / dp) * round(c["tank_size_m"][2] / dp)
            self.assertEqual(n, want["particles"], name)
        self.assertEqual((c["pool_capacity"], json.loads(self.paths["drain_n10"].read_text())["tank_drain"]["pool_capacity"]), (10000, 60000))

    def test_the_exception_must_be_declared(self):
        s = json.loads(run.SET_FILE.read_text())
        why = {"case_file": "x", "why": "y"}
        for change, text in ((lambda c: c["drain_n10"].pop("scheme_not_tested"), "each of them needs it"), (lambda c: c["dam_5mm"].update(scheme_not_tested=why), "is for tank_drain cases"), (lambda c: c["rest_4mm"].update(scheme_not_tested=why), "is for tank_drain cases"),
                             (lambda c: c["drain_n10"]["scheme_not_tested"].update(why=""), "needs why"), (lambda c: c["drain_n10"].update(own_options={"cfl": 0.2}), "no own_options")):
            t = copy.deepcopy(s)
            change(t["cases"])
            keep, run.SET_FILE = run.SET_FILE, self.tmp / "other.json"
            run.SET_FILE.write_text(json.dumps(t))
            try:
                with self.assertRaisesRegex(run.Refused, text):
                    run.load_set()
            finally:
                run.SET_FILE = keep
        t = copy.deepcopy(s)                                                                  # and the file written must be the committed one
        t["cases"]["drain_n10"]["scheme_not_tested"]["case_file"] = "validation/runs/M1-033/cases/drain_n05.json"
        with self.assertRaisesRegex(run.Refused, "is not validation/runs/M1-033/cases/drain_n05.json"):
            run.write_cases(t, ["drain_n10"], self.tmp / "wrong_file")

    def test_drain(self):
        """The word for each side of both limits. The value of M1-033 is known, with the scatter between single and double precision."""
        for cd, want in ((0.599, "fails, new"), (0.601, "passes"), (0.629, "passes"), (0.631, "fails, new")):
            v = judges.drain(self.leg("drain_n10", cd=cd) / "record.json", self.s["cases"]["drain_n10"])
            self.assertAlmostEqual(v["cd"], cd, 3)
            self.assertEqual(run.word({"range": [0.6, 0.63]}, v["cd"]), want, cd)
        for cd, want in ((0.719, "fails, known"), (0.7208, "fails, known"), (0.7222, "fails, known and worse"), (0.61, "passes, was failing"), (0.58, "fails, known")):
            self.assertEqual(self.words("drain_n10", cd=cd)[0], {"cd": want, "cd_spread_pct": "passes"}, cd)
        for drift, want in ((0.48, "passes"), (-0.48, "passes"), (0.55, "fails, new"), (-0.55, "fails, new")):
            self.assertEqual(self.words("drain_n10", cd=0.615, drift=drift)[0], {"cd": "passes, was failing", "cd_spread_pct": want}, drift)

    def test_emitter(self):
        for flow, check in (("above", "plane_20mm_error_pct"), ("floor", "plane_floor_error_pct"), ("sink", "sink_error_pct")):
            for loss, want in ((0.98, "passes"), (-0.98, "passes"), (1.02, "fails, new"), (-1.02, "fails, new")):
                got, r = self.words("emitter_n10", **{flow: loss})
                self.assertEqual(got, {k: want if k == check else "passes" for k in got}, (flow, loss))
                self.assertAlmostEqual(r["checks"][check]["value"], abs(loss), 2)
                self.assertAlmostEqual(r["more"]["errors_with_sign_pct"][check.removesuffix("_error_pct")], -loss, 2)

    @needs_curves
    def test_dam_each_limit_and_one_draw(self):
        self.assertEqual([q.get("draws_to_pass") for q in self.s["cases"]["dam_5mm"]["checks"].values()], [None, 3, 3, 3])
        one, new = "cannot be told", "fails, new"
        for check, q, want in (("front_speed", {"front": 1.41}, "passes"), ("front_speed", {"front": 1.39}, new), ("front_speed", {"front": 1.71}, "passes"), ("front_speed", {"front": 1.73}, new),
                               ("area_peak_mb", {"peak": 76.0}, one), ("area_peak_mb", {"peak": 74.0}, new), ("area_peak_mb", {"peak": 130.0}, one), ("area_peak_mb", {"peak": 132.0}, new),
                               ("later_over_measured", {"later": 0.93}, one), ("later_over_measured", {"later": 0.90}, new), ("later_over_measured", {"later": 1.12}, one), ("later_over_measured", {"later": 1.15}, new),
                               ("impulse_88ms_mb_s", {"bump": -600.0}, one), ("impulse_88ms_mb_s", {"bump": -800.0}, new), ("impulse_88ms_mb_s", {"bump": 1000.0}, one), ("impulse_88ms_mb_s", {"bump": 1500.0}, new)):
            got, r = self.words("dam_5mm", **q)
            self.assertEqual(got[check], want, (check, q, r))
            if want == one:
                self.assertIn("one draw never passes it: run 2 more", r["checks"][check]["why"])
            if q.get("bump", 0.0) <= 0:                                                       # a bump upwards also is the peak
                self.assertEqual({k: v for k, v in got.items() if k != check}, {k: "passes" if k == "front_speed" else one for k in got if k != check}, (check, q))
        r = self.case("dam_5mm")
        self.assertEqual(r["word"], one)                                                      # everything inside, and still no pass
        self.assertAlmostEqual(r["checks"]["front_speed"]["value"], 1.6, 3)
        self.assertAlmostEqual(r["checks"]["area_peak_mb"]["value"], 91.0, 0)
        self.assertAlmostEqual(r["checks"]["later_over_measured"]["value"], 1.0, 2)
        self.assertEqual((r["more"]["guard_uses"], r["more"]["max_speed_m_s"]), (3, 5.0))

    @needs_curves
    def test_dam_without_88_ms_or_impact(self):
        for q in ({"arrival": 0.48}, {"arrival": 0.48, "peak": 2000.0}, {"arrival": 0.60}):
            r = self.case("dam_5mm", **q)
            self.assertEqual({k: (v["value"] is None, v["word"]) for k, v in r["checks"].items() if k != "front_speed"}, dict.fromkeys(("area_peak_mb", "later_over_measured", "impulse_88ms_mb_s"), (True, "cannot be told")), q)
            self.assertEqual(r["word"], "cannot be told")

    @needs_curves
    def test_dam_refuses_another_case_or_a_cut_history(self):
        for q, why in (({"other_case": {"column_m": [0.6, 0.6]}}, "not the Lobovsky"), ({"other_case": {"density_kg_m3": 885.0}}, "not the Lobovsky"), ({"other_case": {"spacing_m": 0.0025}}, "differ from the run set"),
                       ({"rows_gone": 200}, "the probe history ends at"), ({"no_area": True}, "no column"), ({"without": ["simulated_time_s"]}, "simulated_time_s"), ({"without": ["derived"]}, "no step counts")):
            got, r = self.words("dam_5mm", **q)
            self.assertEqual({*got.values()}, {"cannot be told"}, (q, r))
            self.assertIn(why, r["why"])

    @needs_curves
    def test_limits_are_the_bands_of_the_scripts(self):
        c = copy.deepcopy(self.s["cases"]["dam_5mm"])
        m = judges.dam_rules(c)
        self.assertEqual(m.SPAN, 88.0)
        c["checks"]["later_over_measured"]["limit"]["range"][0] = 0.917                        # the rounded figure of CASES.md is not the band
        with self.assertRaisesRegex(ValueError, "the scores script has"):
            judges.dam_rules(c)

    def test_limits_are_those_of_m1_033(self):
        a, limit = judges.tool("validation/runs/M1-033/analyse.py"), lambda n, k: self.s["cases"][n]["checks"][k]["limit"]
        self.assertEqual((limit("drain_n10", "cd"), limit("drain_n10", "cd_spread_pct")), ({"range": [*a.PASS]}, {"at_most": 100 * a.CONST_TOL}))
        self.assertEqual({str(q["limit"]) for q in self.s["cases"]["emitter_n10"]["checks"].values()}, {str({"at_most": 1})})
        self.assertEqual(100 * a.EMIT_TOL, 1)

    def test_without_the_curves_the_dam_break_is_not_judged(self):
        path, root = "validation/metrics/dam_break/dam_break_scores.py", self.tmp / "no_curves"
        for p in (path, "validation/runs/M1-012/compare.py", "validation/runs/M1-026/score.py", "validation/runs/M1-026/reference.json", "validation/runs/M1-027/compare.py", "validation/runs/M1-027/reference.json"):
            (root / p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(judges.ROOT / p, root / p)
        d, keep, loaded = self.leg("dam_5mm"), judges.ROOT, judges._loaded.pop(path, None)
        judges.ROOT = root
        try:
            r = run.judge_case(self.s, "dam_5mm", d, None)
            with self.assertRaisesRegex(run.Refused, "dam_5mm cannot be judged here: .*fig20_curves.csv is not tracked"):
                run.check(types.SimpleNamespace(group="known", binary=None))                   # before the lease
        finally:
            judges.ROOT = keep
            judges._loaded.pop(path, None)
            if loaded:
                judges._loaded[path] = loaded
        self.assertEqual({v["word"] for v in r["checks"].values()}, {"cannot be told"})
        self.assertIn("fig20_curves.csv", r["why"])

    def test_tank_runs_that_are_not_whole(self):
        for name in ("drain_n10", "emitter_n10"):
            for q, why in (({"open_ledger": True}, "ledger_closes_every_step"), ({"lost": True}, "no_escaped"), ({"steps_wanted": 99999}, "of 99999 steps"), ({"flooded": True}, "not a whole run"), ({"walls": 0}, "no wall particles"),
                           ({"other_case": {"spacing_m": 0.001}}, "not the case"), ({"other_case": {"wcsph": {**json.loads(self.paths[name].read_text())["tank_drain"]["wcsph"], "particle_shifting": 0.0}}}, "particle_shifting"),
                           ({"without": ["supply_m3_s", "particle_volume_m3"]}, "particle_volume_m3"), ({"without": ["ledger"]}, "ledger"), ({"without": ["acceptance"]}, "acceptance")):
                r = self.case(name, **q)
                self.assertEqual({v["word"] for v in r["checks"].values()}, {"cannot be told"}, (name, q, r))
                self.assertIn(why, r["why"])
            self.assertEqual(self.case(name, lost=True, exit=1)["word"], "stopped")           # the program itself ends with 1 then
            self.assertEqual(self.case(name, without=["samples"])["word"], "stopped")
        for q, why in (({"cd": 0.42}, "the band ends at 6"), ({"cd": 0.1}, "the band ends at 6")):
            r = self.case("drain_n10", **q)
            self.assertEqual((r["word"], {v["word"] for v in r["checks"].values()}), ("cannot be told", {"cannot be told"}), q)
            self.assertIn(why, r["why"])

    def test_stopped_early(self):
        for name in run.names(self.s, "known"):
            for q, word in (({"mode": "stop"}, "stopped"), ({"mode": "late"}, "stopped"), ({"steps": 400}, "stopped"), ({"particles": 5}, "refused")):
                r = self.case(name, **q)
                self.assertEqual((r["word"], r["checks"]), (word, {}), (name, q))
            self.assertEqual(run.judge_case(self.s, name, self.tmp / "nothing", None)["word"], "missing")
            self.assertFalse({w for w in self.words(name, pids=("77", "78"))[0].values() if w.startswith("passes")}, name)

    def test_speed_counts_the_liquid_that_was_there(self):
        for name, low, high in (("drain_n10", 30000, 50000), ("emitter_n10", 1500, 2500)):
            v = run.read_leg(self.s, name, self.leg(name))["speed"]
            self.assertAlmostEqual(v["psps"] / GOOD[name]["psps"], 1.0, 6)
            self.assertTrue(low < v["mean_particles"] < high, v)
        v = run.read_leg(self.s, "dam_5mm", self.leg("dam_5mm"))["speed"]
        self.assertAlmostEqual(v["psps"] / GOOD["dam_5mm"]["psps"], 1.0, 6)
        self.assertNotIn("mean_particles", v)

    def test_pictures(self):
        for name in ("drain_n10", "emitter_n10", "dam_5mm"):
            d = self.leg(name)
            run.judge_case(self.s, name, d, None)
            self.assertEqual(run.slices(d), str(d / "slices.png"))
        floor = json.loads((self.tmp / d.parent / d.name / "watch/record.json").read_text())["case"]["bodies"]
        self.assertEqual(floor, [])

    def test_floor_in_the_picture(self):
        """The edge layer of the floor leaves the slot of 20 mm open, the lowest layer 10 mm more on each side."""
        d = self.leg("drain_n10")
        judges.tank_pictures(d / "record.json", self.tmp / "floor")
        c = json.loads((self.tmp / "floor/record.json").read_text())["case"]
        side = lambda b: [b["shape"]["box"]["centre_m"][0] + s * b["shape"]["box"]["size_m"][0] / 2 for s in (-1, 1)]
        np.testing.assert_allclose([side(b) for b in (*c["bodies"][:2], *c["bodies"][-2:])], [[0, 0.04], [0.06, 0.1], [0, 0.03], [0.07, 0.1]], atol=1e-12)
        np.testing.assert_allclose(c["housing"]["size_m"], [0.1, 0.3, 0.02])

    def test_group_and_limits(self):
        known = run.names(self.s, "known")
        self.assertEqual(known, ["dam_5mm", "drain_n10", "emitter_n10"])
        self.assertEqual([(k["case"], k["check"]) for k in run.load_set()["known_failures"] if k["case"] in known],
                         [("drain_n10", "cd"), *(("dam_5mm", c) for c in ("front_speed", "area_peak_mb", "later_over_measured", "impulse_88ms_mb_s"))])
        self.assertLess(sum(self.s["cases"][n]["time_limit_s"] + 10 for n in known), 80 * 60)  # they end a hanging run before the launcher does
        self.assertEqual(run.with_revision_case(self.s, known), [*known, "rest_4mm"])

    def test_scripts_are_left_alone(self):
        """Loading the scripts of other items writes nothing beside them."""
        folders = [judges.ROOT / f"validation/{p}" for p in ("metrics/dam_break", "runs/M1-012", "runs/M1-026", "runs/M1-027", "runs/M1-033")]
        seen = lambda: {str(p): p.stat().st_mtime_ns for d in folders for p in d.rglob("*")}
        before = seen()
        code = f"import sys; sys.path.insert(0, {str(HERE)!r}); import judges; judges.tool('validation/runs/M1-033/analyse.py')\ntry: judges.tool('validation/metrics/dam_break/dam_break_scores.py')\nexcept ValueError: pass"
        subprocess.run([sys.executable, "-c", code], check=True, env={k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"})
        self.assertEqual(seen(), before)


def history_record(folder, name, samples):
    """A record with the samples of a committed history of M1-033 and the committed case."""
    case = json.loads((judges.ROOT / f"validation/runs/M1-033/cases/{name}.json").read_text())["tank_drain"]
    p = folder / f"{name}.json"
    p.write_text(json.dumps({"case": case, "tank_drain": tank_body(case, 1, samples, {})}))
    return p


class JetFallCases(Folders):
    """The cases of group `jet_fall`: their case files, and each judge on made-up runs with few states. The wall gap that the script of M1-055 also
    reads takes most of its time and is not judged, so a stand-in gives it here; the launcher, the full set and the recorded jets use the real one."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        reading = judges.tool("validation/runs/M1-055/reading.py")
        stand_in = types.SimpleNamespace(measure=lambda: ({n: {"density": 1.0} for n in reading.BINS}, {"wall_push": 0.0, "wall_dissipation": 0.0}))
        patch = unittest.mock.patch.object(reading.S, "State", lambda *a: stand_in)
        patch.start()
        cls.addClassCleanup(patch.stop)

    def test_jet_case_is_that_of_m1_047_with_the_locked_scheme(self):
        new, old = (json.loads(p.read_text())["dam_break"] for p in (self.paths["jet_032"], judges.ROOT / "validation/runs/M1-047/jet/cases/base.json"))
        self.assertEqual({k for k in {*new, *old} if new.get(k) != old.get(k)}, {"frame_times_s", "state_times_s", "wcsph"})
        scheme = run.scheme_of(self.s)
        self.assertEqual({k: v for k, v in old["wcsph"].items() if new["wcsph"].get(k) != v and k not in scheme}, {"wall_pressure_non_negative": True})
        self.assertEqual({k: new["wcsph"][k] for k in scheme}, scheme)
        self.assertEqual(new["state_times_s"], [k / 1000 for k in range(321)])

    def test_fall_case_is_that_of_m1_096_with_the_locked_scheme(self):
        new, old = json.loads(self.paths["fall_4mm"].read_text())["dam_break"], json.loads((judges.ROOT / "validation/runs/M1-096/cases/fall_shift_first_term_two_sided.json").read_text())
        for k in ("tank_size_m", "spacing_m", "slab_layers", "density_kg_m3", "sound_speed_m_s"):
            self.assertEqual(new[k], old[k], k)
        self.assertEqual((new["falling_cubes"], new["column_m"]), ({**old["cubes"], "start_jitter_spacings": old["start_jitter_spacings"]}, [old["tank_size_m"][0], old["bath_depth_m"]]))
        scheme = run.scheme_of(self.s)
        self.assertEqual({k: (v, new["wcsph"].get(k)) for k, v in old["wcsph"].items() if k not in scheme and new["wcsph"].get(k) != v}, {"wall_velocity": ("extrapolated", "mirror"), "density_follows_shift": ("first_term", None)})
        self.assertEqual({k: new["wcsph"][k] for k in scheme}, scheme)
        self.assertEqual((len(new["state_times_s"]), new["state_times_s"][0], new["state_times_s"][-1], sum(1.5 <= t <= 2 for t in new["state_times_s"])), (401, 0.0, 2.0, 101))

    def test_start_and_steps(self):
        """The rules of derive and initial_state in dam_break.rs, written a second time."""
        for name in ("jet_032", "fall_4mm"):
            c, want = json.loads(self.paths[name].read_text())["dam_break"], self.s["cases"][name]
            w, dp, h, c0 = c["wcsph"], c["spacing_m"], 1.5 * c["spacing_m"], c["sound_speed_m_s"]
            dt = min(w.get("cfl", 0.25) * h / (c0 + w.get("speed_guard_fraction", 0.1) * c0), 0.125 * h * h * c["density_kg_m3"] / w["viscosity_pa_s"], 0.25 * math.sqrt(h / w.get("gravity_m_s2", G)))
            self.assertEqual(math.ceil(w["end_time_s"] / dt), want["steps"], name)
            f = c.get("falling_cubes", {"count": [0], "edge_spacings": 0})
            self.assertEqual(c["slab_layers"] * round(c["column_m"][0] / dp) * round(c["column_m"][1] / dp) + math.prod(f["count"]) * f["edge_spacings"]**3, want["particles"], name)
            self.assertLess(len(c["state_times_s"]) * (16 + 28 * want["particles"]), 1e9)       # states of one run

    def test_each_figure_inside_and_outside_its_limit(self):
        for name, check, good, bad in (
                ("jet_032", "force_over_momentum_flux", {"force": 1.048}, {"force": 1.052}), ("jet_032", "force_over_momentum_flux", {"force": 0.96, "half_range": 0.009}, {"force": 0.93, "half_range": 0.015}),
                ("jet_032", "clumps_pct", {"clumps": 4.8}, {"clumps": 5.2}), ("jet_032", "most_behind_plate_at_a_saved_time", {"behind": 4}, {"behind": 5}), ("jet_032", "most_behind_plate_at_a_saved_time", {"behind": 9, "beyond": 2e-7}, {"behind": 5, "behind_at": 0.155}),
                ("fall_4mm", "folded_excess_points", {"excess": 2.95}, {"excess": 3.05}), ("fall_4mm", "folded_excess_points", {"excess": -4.0}, {"excess": 9.0}),
                ("fall_4mm", "clumps_pct", {"pairs": 200}, {"pairs": 300}), ("fall_4mm", "deepest_oil_in_wall_spacings", {"in_wall": 0.49}, {"in_wall": 0.51})):
            for q, want in ((good, "passes"), (bad, "fails, new")):
                r = self.case(name, **q)
                self.assertEqual({k: v["word"] for k, v in r["checks"].items()}, {k: want if k == check else "passes" for k in r["checks"]}, (name, q, r["why"], r.get("more")))

    def test_figures_are_the_ones_put_in(self):
        r = self.case("jet_032", force=1.02, half_range=0.01, behind=3)
        self.assertAlmostEqual(r["checks"]["force_over_momentum_flux"]["value"], 1.02, 3)
        self.assertAlmostEqual(r["more"]["force_half_range"], 0.01, 3)
        self.assertEqual((r["checks"]["most_behind_plate_at_a_saved_time"]["value"], r["more"]["first_behind_plate_s"], round(r["more"]["farthest_beyond_plate_spacings"], 3), r["more"]["saved_times"], r["more"]["guard_uses"]), (3, 0.2, 2.0, 34, 3))
        self.assertEqual(r["more"]["clumps_states"], 23)                                      # every 10 ms from 0.10 to 0.32 s; the state at 0.155 s counts only for the plate
        self.assertAlmostEqual(r["speed"]["psps"] / GOOD["jet_032"]["psps"], 1.0, 6)          # the time for the states is taken out
        r = self.case("fall_4mm", excess=2.0)
        self.assertAlmostEqual(r["checks"]["folded_excess_points"]["value"], 2.0, 2)
        self.assertEqual((r["more"]["states_in_window"], r["more"]["fewest_folded"]), (3, 240))

    def test_a_force_that_straddles_its_limit_cannot_be_told(self):
        """The rule of M1-047: mean and half range on one side of the limit, or no answer. The mean alone would pass 1.045 and fail 1.055."""
        for force in (1.045, 1.055, 0.955):
            r = self.case("jet_032", force=force, half_range=0.01)
            self.assertEqual({k: v["word"] for k, v in r["checks"].items()}, {"force_over_momentum_flux": "cannot be told", "clumps_pct": "passes", "most_behind_plate_at_a_saved_time": "passes"}, r["why"])
            self.assertAlmostEqual(r["more"]["force_mean"], force, 3)

    def test_runs_that_are_not_whole_never_pass(self):
        for name, q, why in (("jet_032", {"state_gone": 20}, "1 of 34 states are missing"), ("jet_032", {"state_cut": 5}, "cut off, or a particle is lost"), ("jet_032", {"not_finite": 33}, "without a place"), ("jet_032", {"escaped": 3}, "left the tank"),
                             ("jet_032", {"late_by": 0.001}, "the case asks for"), ("jet_032", {"steps_wanted": 9999}, "stopped after 9387 of 9999"), ("jet_032", {"half_range": 0.08}, "not level (['clamped force not steady"), ("jet_032", {"feed": 0.2}, "incoming pressure not near zero"),
                             ("jet_032", {"other_case": {"density_kg_m3": 885.0}}, "not the plate"), ("jet_032", {"without": ["fluid_particles"]}, "fluid_particles"),
                             ("fall_4mm", {"state_gone": 2}, "1 of 4 states are missing, the first at 1.75 s"), ("fall_4mm", {"state_gone": 3}, "missing"), ("fall_4mm", {"state_cut": 1}, "cut off"), ("fall_4mm", {"not_finite": 2}, "without a place"),
                             ("fall_4mm", {"steps_wanted": 200000}, "stopped after"), ("fall_4mm", {"without": ["derived"]}, "derived")):
            r = self.case(name, **q)
            self.assertEqual(({v["word"] for v in r["checks"].values()} or {r["word"]}) - {"stopped"}, set() if r["word"] == "stopped" else {"cannot be told"}, (name, q, r))
            self.assertIn(why, r["why"])
        for n, want in ((4, "cannot be told"), (5, "passes")):                                # 48 and 60 folded particles: a group needs 50
            r = self.case("fall_4mm", folded=n)
            self.assertEqual((r["checks"]["folded_excess_points"]["word"], r["more"]["fewest_folded"]), (want, 12 * n))
        self.assertEqual(self.case("fall_4mm", folded=0)["checks"]["folded_excess_points"]["word"], "cannot be told")

    def test_stopped_early(self):
        for name in run.names(self.s, "jet_fall"):
            for q, word in (({"mode": "stop"}, "stopped"), ({"mode": "late"}, "stopped"), ({"steps": 400}, "stopped"), ({"particles": 5}, "refused")):
                r = self.case(name, **q)
                self.assertEqual((r["word"], r["checks"]), (word, {}), (name, q))
            self.assertEqual(run.judge_case(self.s, name, self.tmp / "nothing", None)["word"], "missing")
            self.assertEqual({v["word"] for v in self.case(name, pids=("77", "78"))["checks"].values()}, {"cannot be told"}, name)

    def test_pictures_and_nothing_left_over(self):
        for name, size in (("jet_032", [1.61, 1.6, 0.05]), ("fall_4mm", [0.3, 0.3, 0.048])):
            d = self.leg(name)
            before = {p.name for p in d.iterdir()}
            run.judge_case(self.s, name, d, None)
            self.assertEqual({p.name for p in d.iterdir()} - before, {"watch"})               # the folder the scripts read from is gone
            np.testing.assert_allclose(json.loads((d / "watch/record.json").read_text())["case"]["housing"]["size_m"], size, atol=1e-12)
            self.assertEqual(run.slices(d), str(d / "slices.png"))

    def test_group_and_limits(self):
        group = run.names(self.s, "jet_fall")
        self.assertEqual((group, self.s["later"], self.s["waits_for"]), (["jet_032", "fall_4mm"], [], {}))
        self.assertEqual([(k["case"], k["check"]) for k in run.load_set()["known_failures"] if k["case"] in group], [("jet_032", "force_over_momentum_flux")])
        self.assertLess(sum(self.s["cases"][n]["time_limit_s"] + 10 for n in group), 70 * 60)  # they end a hanging run before the launcher does
        a = judges.tool("validation/runs/M1-092/analyse.py", (".", ".", "."), "STORED = {")
        limit = lambda n, k: self.s["cases"][n]["checks"][k]["limit"]
        self.assertEqual((limit("jet_032", "force_over_momentum_flux"), limit("jet_032", "clumps_pct")), ({"range": [1 - a.FORCE, 1 + a.FORCE]}, {"below": 100 * a.CLUMPS}))
        self.assertEqual([limit("fall_4mm", k) for k in ("folded_excess_points", "clumps_pct", "deepest_oil_in_wall_spacings")], [{"below": 3}, {"below": 5}, {"at_most": 0.5}])

    def test_full_set(self):
        """Every case that uses the card for accuracy, once, in less than two hours by the estimates."""
        full = run.names(self.s, "full")
        self.assertEqual(full, [n for n, c in self.s["cases"].items() if n not in ("fresh_2mm", "wall_read")])
        self.assertEqual(len(full), 16)
        self.assertLess(sum(self.s["cases"][n]["estimate_s"] for n in full), 110 * 60)
        self.assertEqual([n for n in full if "scheme_not_tested" in self.s["cases"][n]], ["drain_n10", "emitter_n10"])
        t = copy.deepcopy(self.s)                                                             # a case that is named but not built stops it again
        t["later"], t["waits_for"] = ["next_case"], {"next_case": "no program writes it"}
        keep, run.SET_FILE = run.SET_FILE, self.tmp / "later.json"
        run.SET_FILE.write_text(json.dumps(t))
        try:
            with contextlib.redirect_stderr(io.StringIO()) as text:
                self.assertEqual(run.main(["full", "--binary", "B", "--out", str(self.tmp / "no"), "--dry-run"]), 2)
        finally:
            run.SET_FILE = keep
        self.assertIn("missing cases: next_case (PROPOSAL.md, build plan). next_case: no program writes it", text.getvalue())

    def test_scripts_are_left_alone(self):
        """Loading the scripts of other items writes nothing beside them, not even compiled code."""
        folders = [judges.ROOT / f"validation/runs/{p}" for p in ("M1-030", "M1-039", "M1-041", "M1-055", "M1-056", "M1-092", "M1-093", "M1-095", "M1-096")]
        seen = lambda: {str(p): p.stat().st_mtime_ns for d in folders for p in (d, *d.rglob("*"))}
        before, d = seen(), self.leg("fall_4mm")
        code = f"import sys, pathlib; sys.path.insert(0, {str(HERE)!r}); import judges, run; s = run.load_set()['cases']; judges.tool('validation/runs/M1-055/reading.py'); judges.tool('validation/runs/M1-092/analyse.py', ('.', '.', '.'), 'STORED = {{'); judges.fall(pathlib.Path({str(d / 'record.json')!r}), s['fall_4mm']); assert sys.argv == ['-c'], sys.argv"
        subprocess.run([sys.executable, "-c", code], check=True, env={k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"})
        self.assertEqual(seen(), before)


class RecordedInGit(unittest.TestCase):
    """Judges on records the release program wrote for older schemes."""
    runs = judges.ROOT / "validation/runs"

    def tank_history(self, judge, name):
        rows = np.loadtxt(self.runs / f"M1-033/histories/{name}.csv", delimiter=",", skiprows=1).tolist()
        with tempfile.TemporaryDirectory() as t:
            return judge(history_record(pathlib.Path(t), name, rows), {"scheme_not_tested": {"case_file": f"validation/runs/M1-033/cases/{name}.json"}})

    def test_drain_of_m1_033(self):
        single, double = (self.tank_history(judges.drain, n)["cd"] for n in ("drain_n10", "drain_n10_f64"))
        self.assertEqual(round(single, 5), 0.71879)
        k = run.known_failure(run.load_set(), "drain_n10", "cd")
        self.assertEqual((k["last"], k["scatter"]), (round(single, 5), round(single - double, 5)))

    def test_emitter_of_m1_033(self):
        """The history in git holds every fifth sample, so its window starts 1.5 ms later than that of the record (0.029 %, 0.029 %, 0.009 %): see RecordedRaw."""
        v = self.tank_history(judges.emitter, "emitter_n10")
        self.assertEqual({k: round(q, 4) for k, q in v["errors_with_sign_pct"].items()}, {"plane_20mm": -0.0254, "plane_floor": 0.0146, "sink": 0.0066})

    @needs_curves
    def test_dam_break_of_m1_021(self):
        """The nominal 5 mm, 80 m/s draw. Its history in git starts 20 ms before the arrival, so it holds no front speed."""
        want = next(r for r in json.loads((self.runs / "M1-031/summary.json").read_text())["sets"][9]["per_run"] if r["run"] == "a2000_4/dp5_c80_nom")
        case = json.loads((self.runs / "M1-021/cases/dp5_c80_nom.json").read_text())["dam_break"]
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t)
            text = gzip.decompress((self.runs / "M1-021/histories/a2000_4__dp5_c80_nom_s1.csv.gz").read_bytes()).decode()
            (t / "record_probes.csv").write_text(text)
            (t / "record.json").write_text(json.dumps({"stage": "dam_break", "case": case, "dam_break": {"steps": 26284, "derived": {"steps": 26284}, "simulated_time_s": float(text.splitlines()[-1].split(",")[0]), "stability": {"max_speed_over_run_m_s": 5.36}}}))
            v = judges.dam(t / "record.json", run.load_set()["cases"]["dam_5mm"])
        self.assertIsNone(v["front_speed"])
        for got, recorded in ((v["area_peak_mb"], want["area_peak"]["mb"]), (v["later_over_measured"], want["later"]["mean_over_measured_median"]), (v["impulse_88ms_mb_s"], want["impulse"]["b_mb_s"])):
            self.assertAlmostEqual(got / recorded, 1.0, 4)
        self.assertEqual((round(v["area_peak_mb"], 1), round(v["later_over_measured"], 4), round(v["impulse_88ms_mb_s"], 4)), (2490.6, 1.8098, 6.0847))

    def test_tank_of_m1_096(self):
        v = judges.tank(self.runs / "M1-096/records/cli_tank_two_sided.json", {})
        self.assertEqual((round(v["worst_pressure_error_pct"], 3), round(v["fastest_mm_s"], 2), v["none_lost"]), (1.247, 0.32, True))

    def test_couette_of_m1_002(self):
        v = judges.couette(self.runs / "M1-002/diagnostic_morris_run_record.json", {})
        self.assertEqual((round(v["torque_error_with_sign_pct"], 1), round(v["profile_error_pct"], 1)), (-35.5, 2.3))

    def test_two_bodies_of_m1_018(self):
        """Gear and cylinder of different size: only that the fields are found and read right."""
        rec = json.loads((self.runs / "M1-018/records/head_two_gears.json").read_text())
        v = judges.rollers(rec, None, {"window_s": [0.119, 0.12]})
        last = [b["series"][-1][2] for b in rec["scene"]["body_loads"]["bodies"]]
        self.assertEqual((v["torques_nm"], v["bodies_add_up"]), (last, True))
        self.assertAlmostEqual(v["torque_difference_pct"], 200 * (0.003936808983957775 - 0.0022950274173613805) / (0.003936808983957775 + 0.0022950274173613805), 9)


class Commands(unittest.TestCase):
    """The commands as a caller starts them, in a copy of this folder whose cases.json names a made-up state."""

    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.TemporaryDirectory()
        cls.tmp = t = pathlib.Path(cls.t.name).resolve()
        cls.repo, cls.bin = t / "repo", t / "bin"
        here = cls.repo / "validation/metrics/small_set"
        here.mkdir(parents=True)
        for p in HERE.glob("*.*"):
            if p.is_file():
                shutil.copy(p, here)
        for q in ("validation/runs", "validation/metrics/dam_break", "cases", "scripts"):
            (cls.repo / q).symlink_to(judges.ROOT / q)
        s = before_the_first_runs(json.loads((here / "cases.json").read_text()))
        cls.state = t / "state.bin"
        paths = run.write_cases(s, ["mixed_2mm"], t / "cases")
        cls.state.write_bytes(saved_state(json.loads(paths["mixed_2mm"].read_text())["scene"], 439999, 2.9999931818, lambda k, y: 0.0))
        s["state"] |= {"sha256": run.sha256(cls.state), "path": str(cls.state)}
        for c in s["cases"].values():
            c["time_limit_s"] = 25
        (here / "cases.json").write_text(json.dumps(s))
        git = lambda *a: subprocess.run(["git", "-C", str(cls.repo), "-c", "user.name=t", "-c", "user.email=t", *a], check=True, capture_output=True, text=True).stdout.strip()
        git("init", "-q")
        git("add", "-A")
        git("commit", "-q", "-m", "x")
        cls.rev, cls.script, cls.queue, cls.queue_files, cls.queue_film, cls.queue_known, cls.queue_jet_fall = git("rev-parse", "HEAD"), here / "run.py", here / "queue_first_run.sh", here / "queue_file_cases.sh", here / "queue_film_cases.sh", here / "queue_known_cases.sh", here / "queue_jet_fall_cases.sh"
        cls.bin.mkdir()
        cls.tool("nvidia-smi", f"""
import os, sys, time
a = " ".join(sys.argv)
if "--query-gpu=name" in a: print(os.environ.get("SMI_NAME", "NVIDIA RTX A2000 12GB"))
elif "--query-compute-apps=pid" in a: print(os.environ.get("SMI_BUSY", ""))
else:
    from test_small_set import smi_lines
    time.sleep(float(os.environ.get("SMI_DELAY", 0)))
    print("2026/12/20 07:00:00.1, 77" if "compute-apps" in a else smi_lines(time.time() - 400, time.time() + 60), end="\\n", flush=True)
    time.sleep(600)
""")
        cls.tool("gq", """
import os, sys
open(os.environ["GQ_LOG"], "a").write(" ".join(sys.argv[1:]) + "\\n")
cmd = sys.argv[sys.argv.index("--") + 1:]
if any(a.startswith("gpu.a2000") for a in sys.argv) and not os.environ.get("NO_LEASE"): os.environ.update(GQ_LEASE="t", CUDA_VISIBLE_DEVICES=os.environ.get("GQ_CARD", "2"))
os.execvp(cmd[0], cmd)
""")
        cls.tool("cargo", """
import json
for v in ([0.02364, 0.04, 0, 0, 0.1, 0], [0.02, 0.04, 0, 0, 0.2311, 0]): print(json.dumps({"worst_f32": v}))
""")
        cls.good = cls.program("good")

    @classmethod
    def tearDownClass(cls):
        cls.t.cleanup()

    @classmethod
    def tool(cls, name, text):
        p = cls.bin / name
        p.write_text(f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {str(cls.script.parent)!r})\n{text}")
        p.chmod(0o755)
        return p

    @classmethod
    def program(cls, name, **cfg):
        return cls.tool(f"program_{name}", f"import test_small_set as t\nsys.exit(t.program(sys.argv[1:], {dict(live=True, revision=cls.rev) | cfg!r}))\n")

    def call(self, *a, tool=None, lease=True, **env):
        e = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "GQ_LOG": str(self.tmp / "gq.log"), "SMALL_SET_GQ": str(self.bin / "gq"), **env}
        for k in ("GQ_LEASE", "CUDA_VISIBLE_DEVICES"):
            e.pop(k, None)
        if lease:
            e |= {"GQ_LEASE": "t", "CUDA_VISIBLE_DEVICES": "2", **env}
        return subprocess.run([*(tool or [sys.executable, str(self.script)]), *map(str, a)], env=e, capture_output=True, text=True, timeout=400)

    def out(self):
        return pathlib.Path(tempfile.mkdtemp(dir=self.tmp)) / "out"

    def test_refusals(self):
        quick = lambda out, **q: self.call("quick", "--binary", q.pop("binary", self.good), "--out", out, *q.pop("more", ()), **q)
        other = self.tmp / "other_state.bin"
        other.write_bytes(self.state.read_bytes() + b"x")
        there = self.out()
        there.mkdir()
        for code, why, q in ((7, "no gq lease", {"lease": False}), (7, "exactly one card", {"CUDA_VISIBLE_DEVICES": "2,4"}), (7, "exactly one card", {"CUDA_VISIBLE_DEVICES": ""}), (7, "not an NVIDIA RTX A2000", {"SMI_NAME": "NVIDIA GeForce RTX 3090"}),
                             (7, "another process", {"SMI_BUSY": "4711"}), (4, "uncommitted changes", {"binary": self.program("dirty", revision=self.rev + "-dirty")}), (4, "the set takes only", {"more": ("--state", other)}),
                             (4, "no state at", {"more": ("--state", self.tmp / "none.bin")}), (4, "is no program", {"binary": self.tmp / "none"}), (4, "the set says 41510", {"binary": self.program("other", splash_4mm={"particles": 5})})):
            r = quick(self.out(), **q)
            self.assertEqual(r.returncode, code, (why, r.stderr))
            self.assertIn(why, r.stderr)
        r = quick(there)
        self.assertEqual((r.returncode, "exists" in r.stderr), (2, True))
        r = quick(self.repo / "out")
        self.assertEqual((r.returncode, "outside git" in r.stderr), (2, True))
        r = self.call("full", "--binary", self.good, "--out", self.out(), lease=False)
        self.assertEqual((r.returncode, "no gq lease" in r.stderr), (7, True), r.stderr)      # every case is built: it stops for want of a card only

    def test_another_scheme_is_refused(self):
        p = self.script.parent / "cases.json"
        keep = p.read_text()
        s = json.loads(keep)
        s["scheme"]["sha256"] = "0" * 64
        p.write_text(json.dumps(s))
        try:
            r = self.call("check", "--binary", self.good)
        finally:
            p.write_text(keep)
        self.assertEqual((r.returncode, "not the locked scheme" in r.stderr), (4, True))

    def test_dry_run_prints_and_writes_nothing(self):
        out = self.out()
        for a, runs in ((("quick",), 4), (("speed", "--against", "OLD"), 16), (("drift", "--quick", out.parent / "q"), 2)):
            r = self.call(*a, "--binary", "BIN", "--out", out, "--dry-run", lease=False)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.count("record.json"), runs)
        self.assertFalse(out.exists())
        r = self.call("--dry-run", out, self.good, tool=["bash", str(self.queue)], lease=False)
        self.assertEqual((r.returncode, out.exists()), (0, False), r.stderr)
        self.assertEqual(r.stdout.count("gpu.a2000"), 1)
        self.assertEqual(r.stdout.count("record.json"), 4 + 4 + 2 + 16)
        r = self.call("--dry-run", out, self.good, tool=["bash", str(self.queue_files)], lease=False)
        self.assertEqual((r.returncode, out.exists()), (0, False), r.stderr)
        self.assertEqual((r.stdout.count("gpu.a2000"), r.stdout.count("record.json"), r.stdout.count("gq run -c gpu.a2000 -e 30m"), r.stdout.count("timeout -k 60 45m")), (1, 5, 1, 1))
        r = self.call("--dry-run", out, self.good, tool=["bash", str(self.queue_film)], lease=False)
        self.assertEqual((r.returncode, out.exists()), (0, False), r.stderr)
        self.assertEqual((r.stdout.count("gpu.a2000"), r.stdout.count("record.json"), r.stdout.count("gq run -c gpu.a2000 -e 20m"), r.stdout.count("timeout -k 60 45m")), (1, 2, 1, 1))

        r = self.call("--dry-run", out, self.good, tool=["bash", str(self.queue_known)], lease=False)
        self.assertEqual((r.returncode, out.exists()), (0, False), r.stderr)
        self.assertEqual((r.stdout.count("gpu.a2000"), r.stdout.count("record.json"), r.stdout.count("gq run -c gpu.a2000 -e 45m"), r.stdout.count("timeout -k 60 80m"), r.stdout.count("locked scheme not tested")), (1, 3, 1, 1, 2))

    def test_stopped_run_does_not_stop_the_others(self):
        out = self.out()
        r = self.call("quick", "--binary", self.program("broken", rest_4mm={"mode": "stop"}, splash_4mm={"torque": 0.3}), "--out", out)
        self.assertEqual(r.returncode, 1, r.stderr)
        q = {c["case"]: c["word"] for c in json.loads((out / "result.json").read_text())["cases"]}
        self.assertEqual(q, {"rest_4mm": "stopped", "ring_2mm": "passes", "splash_4mm": "fails, new", "mixed_2mm": "passes", "wall_read": "fails, known"})
        self.assertFalse((out / "accepted_candidate.json").exists())
        self.assertIn(f"Last accepted: `{run.accepted_record()['revision']}`", r.stdout)

    def test_without_an_accepted_record(self):
        out, p = self.out(), self.script.parent / "accepted.json"
        keep = p.read_bytes()
        p.unlink()
        try:
            r = self.call("quick", "--binary", self.good, "--out", out)
        finally:
            p.write_bytes(keep)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("There is no accepted record yet", r.stdout)
        q = {c["case"]: c["word"] for c in json.loads((out / "result.json").read_text())["cases"]}
        self.assertEqual(q, {"rest_4mm": "passes", "ring_2mm": "passes", "splash_4mm": "passes", "mixed_2mm": "cannot be told", "wall_read": "fails, known"})
        self.assertEqual(json.loads((out / "accepted_candidate.json").read_text())["revision"], self.rev)

    def test_ending_the_command_ends_the_program(self):
        out, mark = self.out(), self.tmp / "pid"
        p = self.tool("program_hang", f"import os, test_small_set as t\n'--init-only' in sys.argv or open({str(mark)!r}, 'w').write(str(os.getpid()))\nsys.exit(t.program(sys.argv[1:], {dict(revision=self.rev, rest_4mm=dict(mode='hang'))!r}))\n")
        e = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "GQ_LEASE": "t", "CUDA_VISIBLE_DEVICES": "2"}
        q = subprocess.Popen([sys.executable, str(self.script), "quick", "--binary", str(p), "--out", str(out)], env=e, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        until = time.time() + 60
        while not (mark.exists() and mark.read_text()) and time.time() < until:
            time.sleep(0.05)
        q.send_signal(signal.SIGTERM)
        self.assertEqual(q.wait(30), 143)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(mark.read_text()), 0)

    def test_option_for_the_new_program_only(self):
        """speed --reorder-every N (M1-115): B alone, in the scenes alone, named in the table; without it every command is as before."""
        a = ("speed", "--against", "OLD", "--binary", "BIN", "--out", self.out(), "--dry-run")
        plain, with_it = (self.call(*a, *more, lease=False).stdout.replace("OLD", "X") for more in ((), ("--reorder-every", "1000")))
        self.assertNotIn("reorder", plain)
        self.assertEqual(with_it.replace(" --reorder-every 1000", ""), plain)
        legs = [x.split(" > ")[0] for x in with_it.splitlines() if "--out" in x]
        self.assertEqual([(x.split("/record.json")[0][-2:], "ring_2mm" in x) for x in legs if "--reorder-every 1000" in x], [(q, False) for _ in range(3) for q in ("B1", "B2")])
        for m in (("quick",), ("drift", "--quick", "Q")):
            self.assertEqual(self.call(*m, "--binary", "BIN", "--out", self.out(), "--reorder-every", "1000", "--dry-run", lease=False).returncode, 2)

    def test_group_refusals(self):
        cases = lambda *a, binary=self.good, **q: self.call("cases", "--group", "files", "--binary", binary, "--out", self.out(), *a, **q)
        for code, why, r in ((7, "no gq lease", cases(lease=False)), (2, "not in group files: rest_4mm", cases("--only", "rest_4mm")), (2, "required: --group", self.call("cases", "--binary", self.good, "--out", self.out())),
                             (4, "refuses case tank_h40", cases(binary=self.program("strict", tank_h40={"without_card": "unknown field"}))), (4, "the set says 53664", cases(binary=self.program("fewer", two_rollers={"particles": 5})))):
            self.assertEqual((r.returncode, why in r.stderr), (code, True), r.stderr)
        r = self.call("check", "--group", "files", "--binary", self.good, lease=False)         # needs neither card nor state
        self.assertEqual((r.returncode, "two_rollers 53664" in r.stdout and "tank_h40, couette_050, blob_flight" in r.stdout), (0, True), r.stderr)

    def test_one_case_of_a_group(self):
        out = self.out()
        r = self.call("cases", "--group", "files", "--only", "couette_050", "--binary", self.program("thick", couette_050={"torque": -0.2, "exit": 1}), "--out", out)
        self.assertEqual(r.returncode, 1, r.stderr)
        q = json.loads((out / "result.json").read_text())
        self.assertEqual(([c["case"] for c in q["cases"]], q["cases"][0]["checks"]["torque_error_pct"]["word"], q["set"]), (["couette_050"], "fails, new", "files"))
        self.assertIn('`couette_050` runs with options of its own: {"wall_velocity": "mirror", "viscosity_form": "morris"}', r.stdout)

    def test_launcher_of_the_file_cases(self):
        out = self.out()
        before = (self.tmp / "gq.log").read_text() if (self.tmp / "gq.log").exists() else ""
        r = self.call(out, self.good, tool=["bash", str(self.queue_files)], lease=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((self.tmp / "gq.log").read_text()[len(before):].count("gpu.a2000"), 1)
        q = json.loads((out / "files/result.json").read_text())
        self.assertEqual({c["case"]: c["word"] for c in q["cases"]}, dict.fromkeys(["tank_h40", "rest_edges_4mm", "couette_050", "blob_flight", "two_rollers"], "passes"))
        self.assertEqual({c["case"] for c in q["cases"] if c["slices"] and c["slices"].endswith(".png")}, {"rest_edges_4mm", "blob_flight", "two_rollers"})
        self.assertFalse((out / "files/accepted_candidate.json").exists())                      # only the quick subset proposes one
        self.assertNotIn("wall_read", (out / "files/table.md").read_text())
        r = self.call(out, self.good, tool=["bash", str(self.queue_files)], lease=False)
        self.assertEqual((r.returncode, "nothing is written over" in r.stdout), (2, True))
        r = self.call(self.out(), self.good, tool=["bash", str(self.queue_files)], lease=False, NO_LEASE="1")
        self.assertEqual(r.returncode, 7, r.stdout)

    def test_launcher_of_the_film_cases(self):
        out = self.out()
        before = (self.tmp / "gq.log").read_text() if (self.tmp / "gq.log").exists() else ""
        r = self.call(out, self.program("thin", film_thin={"torque": -0.4, "exit": 1}), tool=["bash", str(self.queue_film)], lease=False)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)                               # 1: the thin film misses its torque, and that is new
        self.assertEqual((self.tmp / "gq.log").read_text()[len(before):].count("gpu.a2000"), 1)
        q = json.loads((out / "film/result.json").read_text())
        self.assertEqual(({c["case"]: c["word"] for c in q["cases"]}, q["set"]), ({"film_roll": "passes", "film_thin": "fails, new"}, "film"))
        self.assertTrue(all(c["slices"].endswith("slices.png") for c in q["cases"]))
        self.assertFalse((out / "film/rest_4mm").exists())                                     # read for the revision, not run
        self.assertIn('`film_roll` runs with options of its own: {"speed_guard_fraction": 0.3}', r.stdout)
        r = self.call(out, self.good, tool=["bash", str(self.queue_film)], lease=False)
        self.assertEqual((r.returncode, "nothing is written over" in r.stdout), (2, True))
        r = self.call(self.out(), self.good, tool=["bash", str(self.queue_film)], lease=False, NO_LEASE="1")
        self.assertEqual(r.returncode, 7, r.stdout)
        r = self.call("check", "--group", "film", "--binary", self.good, lease=False)
        self.assertEqual((r.returncode, "film_roll, film_thin" in r.stdout), (0, True), r.stderr)
        self.assertIn("revision read with rest_4mm, which is not run", r.stdout)
        r = self.call("cases", "--group", "film", "--binary", self.program("strict_film", film_thin={"without_card": "unknown field"}), "--out", self.out())
        self.assertEqual((r.returncode, "refuses case film_thin" in r.stderr), (4, True), r.stderr)

    @needs_curves
    def test_launcher_of_the_jet_and_the_falling_cubes(self):
        out = self.out()
        r = self.call("--dry-run", out, self.good, tool=["bash", str(self.queue_jet_fall)], lease=False)
        self.assertEqual((r.returncode, out.exists()), (0, False), r.stderr)
        self.assertEqual((r.stdout.count("gpu.a2000"), r.stdout.count("record.json"), r.stdout.count("gq run -c gpu.a2000 -e 40m"), r.stdout.count("timeout -k 60 70m")), (1, 2, 1, 1))
        before = (self.tmp / "gq.log").read_text() if (self.tmp / "gq.log").exists() else ""
        r = self.call(out, self.good, tool=["bash", str(self.queue_jet_fall)], lease=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((self.tmp / "gq.log").read_text()[len(before):].count("gpu.a2000"), 1)
        q = json.loads((out / "jet_fall/result.json").read_text())
        self.assertEqual(({c["case"]: c["word"] for c in q["cases"]}, q["set"]), ({"jet_032": "passes", "fall_4mm": "passes"}, "jet_fall"))
        self.assertTrue(all(c["slices"].endswith("slices.png") for c in q["cases"]))
        table = (out / "jet_fall/table.md").read_text()
        self.assertIn("`jet_032` runs with options of its own", table)
        self.assertIn("`fall_4mm` runs with options of its own", table)
        r = self.call(out, self.good, tool=["bash", str(self.queue_jet_fall)], lease=False)
        self.assertEqual((r.returncode, "nothing is written over" in r.stdout), (2, True))
        r = self.call(self.out(), self.good, tool=["bash", str(self.queue_jet_fall)], lease=False, NO_LEASE="1")
        self.assertEqual(r.returncode, 7, r.stdout)
        r = self.call("check", "--group", "jet_fall", "--binary", self.good, lease=False)
        self.assertEqual((r.returncode, "jet_032, fall_4mm" in r.stdout), (0, True), r.stderr)

    @needs_curves
    def test_full_set(self):
        """All sixteen cases and the host test in one folder and one table. The two tank cases stay named as not testing the locked scheme."""
        out = self.out()
        r = self.call("full", "--binary", self.good, "--out", out, "--dry-run", lease=False)
        self.assertEqual((r.returncode, r.stdout.count("record.json"), r.stdout.count("locked scheme not tested"), "wall-read --out" in r.stdout, out.exists()), (0, 16, 2, True, False), r.stderr)
        r = self.call("check", "--group", "full", "--binary", self.good, lease=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.call("full", "--binary", self.good, "--out", out)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)                               # 1: one draw of the dam break
        q = json.loads((out / "result.json").read_text())
        words = {c["case"]: c["word"] for c in q["cases"]}
        self.assertEqual((q["set"], len(words)), ("full", 17))
        self.assertEqual({n: w for n, w in words.items() if w != "passes"}, {"dam_5mm": "cannot be told", "drain_n10": "fails, known", "wall_read": "fails, known"})
        table = (out / "table.md").read_text()
        self.assertTrue(table.startswith("# Small set, full set"))
        self.assertEqual(table.count("wall particles, older scheme, locked scheme not tested.**"), 2)
        self.assertFalse((out / "accepted_candidate.json").exists())                         # the accepted record comes from the quick subset alone

    WITH = ("--with", "reorder_every=1000", "wall_map_reach_test", "wall_map_half")
    TAKES = {"splash_4mm": "srh", "mixed_2mm": "srh", "drain_n10": "s", "emitter_n10": "s"}    # s sort, r reach test, h half maps; every other case: r and h

    def test_options_in_the_dry_run(self):
        """full --with: every command stays, apart from the start state of the mixed case. Without the flag nothing is said of options."""
        out = self.out()
        for a, start in ((("full",), 1), (("cases", "--group", "known"), 0)):
            plain, more = (self.call(*a, "--binary", "BIN", "--out", out, "--dry-run", *w, lease=False) for w in ((), self.WITH))
            self.assertEqual((plain.returncode, more.returncode), (0, 0), more.stderr)
            self.assertNotIn("option", plain.stdout.replace("every option of", ""))
            new = [x for x in more.stdout.splitlines() if x not in plain.stdout.splitlines()]
            self.assertEqual(sum("--resume" in x and f"{out}/start_half.bin" in x for x in new), start)
            self.assertEqual([x for x in new if not x.startswith("#") and "start_half.bin" not in x], [])
            self.assertIn("reorder_every=1000, wall_map_reach_test, wall_map_half", more.stdout)
        self.assertIn("not asked: BIN is no program", more.stdout)
        r = self.call("full", "--binary", self.good, "--out", out, "--dry-run", *self.WITH, lease=False)
        self.assertEqual((r.returncode, out.exists(), "#   rest_4mm: wall_map_reach_test, wall_map_half; off: reorder_every" in r.stdout), (0, False, True), r.stdout + r.stderr)

    def test_options_wrong_calls(self):
        for a in (("--with",), ("--with", "unknown_opt=1"), ("--with", "reorder_every"), ("--with", "reorder_every=0"),
                  ("--with", "shift_interval_steps"), ("--with", "shift_interval_steps=0"),
                  ("--with", "cfl"), ("--with", "cfl=0"), ("--with", "cfl=-0.2"), ("--with", "cfl=nan"), ("--with", "cfl=inf"),
                  ("--with", "wall_map_half=1"), ("--with", "wall_map_half", "wall_map_half")):
            r = self.call("full", "--binary", self.good, "--out", self.out(), "--dry-run", *a, lease=False)
            self.assertEqual(r.returncode, 2, a)
        for m in (("quick",), ("drift", "--quick", "Q"), ("speed", "--against", "A")):
            self.assertEqual(self.call(*m, "--binary", "BIN", "--out", self.out(), "--dry-run", *self.WITH, lease=False).returncode, 2)

    def test_options_where_the_program_takes_them(self):
        """check --with asks the program, also what it would say only on a card: the walls of a tank."""
        r = self.call("check", "--group", "known", "--binary", self.good, *self.WITH, lease=False)
        if not CURVES.exists():
            self.skipTest("the dam-break curves are absent")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("dam_5mm: wall_map_reach_test, wall_map_half; off: reorder_every (wcsph.reorder_every (--reorder-every) needs a case with a particle pool", r.stdout)
        self.assertIn("drain_n10: reorder_every=1000; off: wall_map_reach_test (wcsph.wall_map_reach_test needs exact_wall_map", r.stdout)
        r = self.call("check", "--group", "files", "--binary", self.program("older", older=True), *self.WITH, lease=False)
        self.assertEqual((r.returncode, "does not know wall_map_half" in r.stderr), (4, True), r.stderr)

    def test_options_of_one_group(self):
        """A missing run can be made by name, with the options; the table and run.json name them, and the options that are off."""
        out = self.out()
        r = self.call("cases", "--group", "known", "--only", "drain_n10", "emitter_n10", "--binary", self.good, "--out", out, *self.WITH)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        meta, table = json.loads((out / "run.json").read_text()), (out / "table.md").read_text()
        self.assertEqual(meta["options"]["asked"], {"reorder_every": 1000, "wall_map_reach_test": True, "wall_map_half": True})
        self.assertEqual({n: [k for k, v in q.items() if v["on"]] for n, q in meta["options"]["cases"].items()}, {"drain_n10": ["reorder_every"], "emitter_n10": ["reorder_every"]})
        self.assertIn("**This is not a run of the plain locked scheme.**", table)
        self.assertIn("| `drain_n10` | on, 1000 | off | off |", table)
        case = json.loads((out / "cases/drain_n10.json").read_text())["tank_drain"]["wcsph"]
        self.assertEqual((case["reorder_every"], "wall_map_half" in case), (1000, False))
        self.assertEqual(json.loads((out / "drain_n10/leg.json").read_text())["command"][3:5], ["--out", str(out / "drain_n10/record.json")])

    @needs_curves
    def test_options_of_the_full_set(self):
        out = self.out()
        r = self.call("check", "--group", "full", "--binary", self.good, *self.WITH, lease=False)
        self.assertEqual((r.returncode, "the mixed case goes on from its state with half maps" in r.stdout), (0, True), r.stderr)
        r = self.call("full", "--binary", self.good, "--out", out, *self.WITH)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)                               # 1: one draw of the dam break, as without options
        q = json.loads((out / "result.json").read_text())
        self.assertEqual({c["case"]: c["word"] for c in q["cases"] if c["word"] != "passes"}, {"dam_5mm": "cannot be told", "drain_n10": "fails, known", "wall_read": "fails, known"})
        letters = {n: "".join(k for k, o in zip("srh", ("reorder_every", "wall_map_reach_test", "wall_map_half")) if v[o]["on"]) for n, v in q["options"]["cases"].items()}
        self.assertEqual(letters, {n: self.TAKES.get(n, "rh") for n in run.names(run.load_set(), "full")})
        self.assertTrue(all(v["why"] for n in q["options"]["cases"].values() for v in n.values() if not v["on"]))
        plain, files = run.write_cases(before_the_first_runs(run.load_set()), list(letters), out / "plain"), out / "cases"
        for n in letters:                                                                    # the locked scheme, the options of the table, and nothing else
            a, b = (run.solver_options(json.loads(p.read_text()), run.load_set()["cases"][n]["block"]) for p in (plain[n], files / f"{n}.json"))
            self.assertEqual({k: v for k, v in b.items() if a.get(k) != v}, {o: q["options"]["asked"][o] for o, v in q["options"]["cases"][n].items() if v["on"]})
        head, oil = judges.read_saved(out / "start_half.bin")
        self.assertTrue(head["case"]["wcsph"]["wall_map_half"])
        self.assertTrue(np.array_equal(oil, judges.read_saved(self.state)[1]))
        self.assertEqual(run.sha256(out / "start_half.bin"), q["state_half_sha256"])
        self.assertEqual(json.loads((out / "mixed_2mm/leg.json").read_text())["state"], str(out / "start_half.bin"))
        table = (out / "table.md").read_text()
        self.assertIn("| `rest_4mm` | off | on | on |", table)
        self.assertIn("- `reorder_every` is off in `rest_4mm`, `ring_2mm`", table)

    def test_options_shift_f32_and_listless_float4(self):
        """--with accepts shift_single_precision and listless_float4 and rewrites the resumed start state header."""
        with_ll = ("--with", "wall_map_reach_test", "wall_map_half", "shift_single_precision", "listless_float4")
        r = self.call("check", "--group", "full", "--binary", self.good, *with_ll, lease=False)
        if not CURVES.exists():
            self.skipTest("the dam-break curves are absent")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("the mixed case goes on from its state with wall_map_half, shift_single_precision, listless_float4", r.stdout)
        self.assertIn("mixed_2mm: wall_map_reach_test, wall_map_half, shift_single_precision, listless_float4", r.stdout)
        self.assertIn("drain_n10: shift_single_precision; off:", r.stdout)
        out = self.out()
        r = self.call("full", "--binary", self.good, "--out", out, *with_ll)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)                               # 1: one draw of the dam break
        q = json.loads((out / "result.json").read_text())
        self.assertEqual(q["options"]["asked"], {"wall_map_reach_test": True, "wall_map_half": True, "shift_single_precision": True, "listless_float4": True})
        self.assertTrue(all(q["options"]["cases"]["mixed_2mm"][k]["on"] for k in ("wall_map_reach_test", "wall_map_half", "shift_single_precision", "listless_float4")))
        self.assertTrue(q["options"]["cases"]["drain_n10"]["shift_single_precision"]["on"])
        self.assertTrue(all(not q["options"]["cases"]["drain_n10"][k]["on"] for k in ("wall_map_reach_test", "wall_map_half", "listless_float4")))
        head, oil = judges.read_saved(out / "start_options.bin")
        for k in ("wall_map_half", "shift_single_precision", "listless_float4"):
            self.assertTrue(head["case"]["wcsph"][k], k)
        self.assertTrue(np.array_equal(oil, judges.read_saved(self.state)[1]))
        self.assertEqual(run.sha256(out / "start_options.bin"), q["state_options_sha256"])
        self.assertEqual(json.loads((out / "mixed_2mm/leg.json").read_text())["state"], str(out / "start_options.bin"))

    @needs_curves
    def test_options_shift_interval_steps_and_cfl(self):
        """--with accepts shift_interval_steps=M and cfl=X: rewrites start_options.bin (omitting M=1), scales jet_032 cfl, wires --allow-other-cfl, and validates derived steps."""
        with_sprint = ("--with", "reorder_every=1000", "wall_map_reach_test", "wall_map_half", "shift_single_precision", "listless_float4", "shift_interval_steps=3", "cfl=0.41")
        # Dry-run shows start_options.bin with shift_interval_steps and --allow-other-cfl on resumed mixed_2mm only
        dry = self.call("full", "--binary", self.good, "--out", self.out(), "--dry-run", *with_sprint, lease=False)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn("shift_interval_steps", dry.stdout)
        self.assertEqual(dry.stdout.count("--allow-other-cfl"), 1)
        # shift_interval_steps=1 is omitted from start state header
        dry_m1 = self.call("full", "--binary", self.good, "--out", self.out(), "--dry-run", "--with", "wall_map_half", "shift_interval_steps=1", lease=False)
        self.assertEqual(dry_m1.returncode, 0, dry_m1.stderr)
        self.assertIn("start_half.bin", dry_m1.stdout)
        self.assertNotIn("start_options.bin", dry_m1.stdout)
        # check --group full passes with --allow-other-cfl and rewritten start_options.bin
        chk = self.call("check", "--group", "full", "--binary", self.good, *with_sprint, lease=False)
        self.assertEqual(chk.returncode, 0, chk.stderr)
        self.assertIn("the mixed case goes on from its state with wall_map_half, shift_single_precision, listless_float4, shift_interval_steps", chk.stdout)
        # full run executes all 16 GPU cases + wall_read with scaled steps and jet_032 proportional cfl
        out = self.out()
        r = self.call("full", "--binary", self.good, "--out", out, *with_sprint)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)                               # 1: one draw of dam_5mm
        q = json.loads((out / "result.json").read_text())
        self.assertEqual({c["case"]: c["word"] for c in q["cases"] if c["word"] != "passes"}, {"dam_5mm": "cannot be told", "drain_n10": "fails, known", "wall_read": "fails, known"})
        # Verify jet_032 proportional cfl scaling: (own_cfl / 0.25) * 0.41
        jet_case = json.loads((out / "cases/jet_032.json").read_text())["dam_break"]["wcsph"]
        self.assertAlmostEqual(jet_case["cfl"], (0.2727272727272727 / 0.25) * 0.41, 12)
        self.assertEqual(jet_case["shift_interval_steps"], 3)
        # Verify mixed_2mm received --allow-other-cfl and start_options.bin has shift_interval_steps: 3
        mixed_leg = json.loads((out / "mixed_2mm/leg.json").read_text())
        self.assertIn("--allow-other-cfl", mixed_leg["command"])
        head, oil = judges.read_saved(out / "start_options.bin")
        self.assertEqual(head["case"]["wcsph"]["shift_interval_steps"], 3)
        self.assertTrue(np.array_equal(oil, judges.read_saved(self.state)[1]))
        # Verify non-resumed short run is still caught as stopped under cfl override
        bad_out = self.out()
        r_bad = self.call("cases", "--group", "files", "--only", "tank_h40", "--binary", self.program("short_cfl", tank_h40={"steps": 100, "steps_wanted": 15032}), "--out", bad_out, "--with", "cfl=0.41")
        self.assertEqual(r_bad.returncode, 1, r_bad.stderr)
        self.assertEqual(json.loads((bad_out / "result.json").read_text())["cases"][0]["status"], "stopped")
        # Verify resumed short run is caught as stopped under cfl override
        mixed_rec = json.loads((out / "mixed_2mm/record.json").read_text())
        mixed_rec["scene"]["steps_done"] = mixed_rec["scene"]["resumes"][-1]["step"] + 50
        (out / "mixed_2mm/record.json").write_text(json.dumps(mixed_rec))
        self.assertEqual(run.read_leg(run.load_set(), "mixed_2mm", out / "mixed_2mm")["status"], "stopped")

    def test_loggers_poll_apps_every_one_second(self):
        """Both smi.csv and apps.csv poll every 1 second so fast listless_float4 runs (e.g. ring_2mm) are logged."""
        cmds = run.loggers("2", pathlib.Path("/tmp/example"))
        self.assertEqual(len(cmds), 2)
        for cmd, _ in cmds:
            idx = cmd.index("-l")
            self.assertEqual(cmd[idx + 1], "1", cmd)

    def test_options_wall_map_fast_f32(self):
        """--with accepts wall_map_fast_f32 on exact_wall_map+listless_float4 cases, rewrites start_options.bin, and skips tank_drain cleanly."""
        with_fast = (
            "--with", "wall_map_reach_test", "wall_map_half",
            "shift_single_precision", "listless_float4", "wall_map_fast_f32",
        )
        chk = self.call("check", "--group", "full", "--binary", self.good, *with_fast, lease=False)
        if not CURVES.exists():
            self.skipTest("the dam-break curves are absent")
        self.assertEqual(chk.returncode, 0, chk.stderr)
        self.assertIn("wall_map_fast_f32", chk.stdout)
        out = self.out()
        r = self.call("full", "--binary", self.good, "--out", out, *with_fast)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        q = json.loads((out / "result.json").read_text())
        self.assertTrue(q["options"]["cases"]["mixed_2mm"]["wall_map_fast_f32"]["on"])
        self.assertFalse(q["options"]["cases"]["drain_n10"]["wall_map_fast_f32"]["on"])
        self.assertFalse(q["options"]["cases"]["emitter_n10"]["wall_map_fast_f32"]["on"])
        head, _ = judges.read_saved(out / "start_options.bin")
        self.assertTrue(head["case"]["wcsph"]["wall_map_fast_f32"])

    def test_options_listless_slim_f32(self):
        """--with accepts listless_slim_f32 on exact_wall_map+listless_float4 cases, rewrites start_options.bin, and skips tank_drain cleanly."""
        with_slim = (
            "--with", "wall_map_reach_test", "wall_map_half",
            "shift_single_precision", "listless_float4", "wall_map_fast_f32", "listless_slim_f32",
        )
        chk = self.call("check", "--group", "full", "--binary", self.good, *with_slim, lease=False)
        if not CURVES.exists():
            self.skipTest("the dam-break curves are absent")
        self.assertEqual(chk.returncode, 0, chk.stderr)
        self.assertIn("listless_slim_f32", chk.stdout)
        out = self.out()
        r = self.call("full", "--binary", self.good, "--out", out, *with_slim)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        q = json.loads((out / "result.json").read_text())
        self.assertTrue(q["options"]["cases"]["mixed_2mm"]["listless_slim_f32"]["on"])
        self.assertFalse(q["options"]["cases"]["drain_n10"]["listless_slim_f32"]["on"])
        self.assertFalse(q["options"]["cases"]["emitter_n10"]["listless_slim_f32"]["on"])
        head, _ = judges.read_saved(out / "start_options.bin")
        self.assertTrue(head["case"]["wcsph"]["listless_slim_f32"])

    @needs_curves
    def test_options_m118_foundation_cures(self):
        """--with accepts wall_map_corner_convex_only and riemann_dissipation_gravity_gate, rewrites start_options.bin, and skips tank_drain cleanly."""
        with_cures = (
            "--with", "reorder_every=1000", "wall_map_reach_test", "wall_map_half",
            "shift_single_precision", "listless_float4", "shift_interval_steps=3", "cfl=0.41",
            "wall_map_corner_convex_only", "riemann_dissipation_gravity_gate",
        )
        chk = self.call("check", "--group", "full", "--binary", self.good, *with_cures, lease=False)
        self.assertEqual(chk.returncode, 0, chk.stderr)
        self.assertIn("wall_map_corner_convex_only", chk.stdout)
        self.assertIn("riemann_dissipation_gravity_gate", chk.stdout)
        out = self.out()
        r = self.call("full", "--binary", self.good, "--out", out, *with_cures)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)  # 1: one draw of dam_5mm
        q = json.loads((out / "result.json").read_text())
        for k in ("wall_map_corner_convex_only", "riemann_dissipation_gravity_gate"):
            self.assertTrue(q["options"]["cases"]["tank_h40"][k]["on"], k)
            self.assertTrue(q["options"]["cases"]["mixed_2mm"][k]["on"], k)
            self.assertFalse(q["options"]["cases"]["drain_n10"][k]["on"], k)
            self.assertFalse(q["options"]["cases"]["emitter_n10"][k]["on"], k)
            self.assertTrue(q["options"]["cases"]["drain_n10"][k]["why"], k)
        tank_w = json.loads((out / "cases/tank_h40.json").read_text())["wcsph"]
        self.assertTrue(tank_w["wall_map_corner_convex_only"])
        self.assertEqual(tank_w["riemann_dissipation_min_beta"], 0.5)
        self.assertEqual(tank_w["riemann_dissipation_gravity_cut"], 0.018)
        self.assertEqual(tank_w["riemann_dissipation_froude_scale"], 40.0)
        head, oil = judges.read_saved(out / "start_options.bin")
        self.assertTrue(head["case"]["wcsph"]["wall_map_corner_convex_only"])
        self.assertEqual(head["case"]["wcsph"]["riemann_dissipation_min_beta"], 0.5)
        self.assertEqual(head["case"]["wcsph"]["riemann_dissipation_gravity_cut"], 0.018)
        self.assertEqual(head["case"]["wcsph"]["riemann_dissipation_froude_scale"], 40.0)
        self.assertTrue(np.array_equal(oil, judges.read_saved(self.state)[1]))

    def test_launcher_of_the_known_cases(self):
        out = self.out()
        before = (self.tmp / "gq.log").read_text() if (self.tmp / "gq.log").exists() else ""
        r = self.call(out, self.good, tool=["bash", str(self.queue_known)], lease=False)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)                               # 1: one draw of the dam break is never a pass
        self.assertEqual((self.tmp / "gq.log").read_text()[len(before):].count("gpu.a2000"), 1)
        q = json.loads((out / "known/result.json").read_text())
        self.assertEqual(({c["case"]: c["word"] for c in q["cases"]}, q["set"]), ({"dam_5mm": "cannot be told", "drain_n10": "fails, known", "emitter_n10": "passes"}, "known"))
        self.assertEqual([c["case"] for c in q["cases"] if "scheme_not_tested" in c], ["drain_n10", "emitter_n10"])
        self.assertTrue(all(c["slices"].endswith("slices.png") for c in q["cases"]))
        table = (out / "known/table.md").read_text()
        for n in ("drain_n10", "emitter_n10"):
            self.assertIn(f"| `{n}` (locked scheme not tested) |", table)
            self.assertIn(f"**`{n}`: wall particles, older scheme, locked scheme not tested.**", table)
        self.assertNotIn("`dam_5mm` (locked", table)
        self.assertIn("60000 at the start", table)
        r = self.call("cases", "--group", "known", "--only", "drain_n10", "emitter_n10", "--binary", self.good, "--out", self.out())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)                               # a known failure alone is nothing new
        r = self.call(out, self.good, tool=["bash", str(self.queue_known)], lease=False)
        self.assertEqual((r.returncode, "nothing is written over" in r.stdout), (2, True))
        r = self.call(self.out(), self.good, tool=["bash", str(self.queue_known)], lease=False, NO_LEASE="1")
        self.assertEqual(r.returncode, 7, r.stdout)
        r = self.call("check", "--group", "known", "--binary", self.good, lease=False)
        self.assertEqual((r.returncode, "dam_5mm, drain_n10, emitter_n10" in r.stdout), (0, True), r.stderr)

    def test_launcher(self):
        """Everything the coordinator starts, with stand-ins: one lease on a card, all tables, the program against itself."""
        out = self.out()
        r = self.call(out, self.good, tool=["bash", str(self.queue)], lease=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((self.tmp / "gq.log").read_text().count("gpu.a2000"), 1)
        result = lambda n: json.loads((out / n / "result.json").read_text())
        for n in ("quick1", "quick2"):
            self.assertEqual({c["case"]: c["word"] for c in result(n)["cases"]}, {"rest_4mm": "passes", "ring_2mm": "passes", "splash_4mm": "passes", "mixed_2mm": "passes", "wall_read": "fails, known"})
            self.assertTrue((out / n / "splash_4mm/slices.png").exists())
            self.assertEqual(len(list((out / n / "splash_4mm/watch").glob("state_*.bin"))), 30)          # every saved state was kept in time
            self.assertEqual(len(list((out / n / "splash_4mm/states").glob("*.bin"))), 1)
            self.assertEqual(json.loads((out / n / "accepted_candidate.json").read_text())["revision"], self.rev)
        self.assertEqual(result("drift")["verdict"], "every drift lies inside its tolerance")
        v = result("speed_self")
        self.assertEqual((v["speed"], v["parity_within_tolerance"], set(v["parity_exact"].values())), ("the measurement passes its own test", "inside", {"identical"}), v["why"])
        self.assertIn("apart from times", r.stdout)
        r = self.call(out, self.good, tool=["bash", str(self.queue)], lease=False)
        self.assertEqual((r.returncode, "nothing is written over" in r.stdout), (2, True))
        r = self.call(self.out(), self.good, tool=["bash", str(self.queue)], lease=False, NO_LEASE="1")
        self.assertEqual(r.returncode, 7, r.stdout)

    def test_launcher_of_the_drift_draws(self):
        """Eight splash runs from shuffled states on a card that others use too, judged with the two runs of an earlier drift: one lease of 1 GB, ten values."""
        program = self.tool("program_draws", f"""
import os, pathlib, test_small_set as t
a = sys.argv[1:]
start = pathlib.Path(dict(zip(a, a[1:])).get("--resume", "none")).stem
k = int(start[5:]) if start.startswith("seed_") else 0
q = dict(torque=0.145 + (0.003 if k % 2 else -0.003) * (k > 0))
if k and os.environ.get("DRAW_STOPS") == str(k): q["mode"] = "stop"
if k and os.environ.get("DRAW_SHORT") == str(k): q["steps"] = 10999
sys.exit(t.program(a, dict(live=True, revision={self.rev!r}, splash_4mm=q)))
""")
        first, launcher = self.out(), self.script.parent / "queue_drift_draws.sh"
        first.mkdir()
        self.assertEqual(self.call("quick", "--binary", program, "--out", first / "quick1").returncode, 0)
        self.assertEqual(self.call("drift", "--quick", first / "quick1", "--binary", program, "--out", first / "drift").returncode, 0)
        files = lambda: {p: p.stat().st_mtime_ns for p in first.rglob("*")}
        before, log = files(), self.tmp / "gq.log"
        log.touch()
        start = lambda *a, **env: self.call(*a, tool=["bash", str(launcher)], lease=False, SMI_BUSY="4711", **env)
        answer = lambda out: json.loads((out / "result.json").read_text())

        out = self.out()
        r = start("--dry-run", out, first / "drift")
        self.assertEqual((r.returncode, out.exists()), (0, False), r.stderr)
        self.assertEqual((r.stdout.count("gq run -c gpu.a2000:1GB -e 60m"), r.stdout.count("timeout -k 60 100m"), r.stdout.count("record.json")), (1, 1, 8), r.stdout)
        for k in range(1, 9):
            self.assertIn(f"--shuffle {k}\n", r.stdout)
            self.assertIn(f"--resume {out}/start/seed_{k}.bin", r.stdout)

        asked = len(log.read_text().splitlines())
        r = start(out, first / "drift", GQ_CARD="4")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(["gpu.a2000:1GB" in x for x in log.read_text().splitlines()[asked:]], [True])
        q = answer(out)
        self.assertEqual((q["told"], len(q["runs"]), {x["status"] for x in q["runs"]}), (True, 10, {"done"}))
        self.assertEqual([x["values"]["torque_nm"] for x in q["runs"]], [0.145, 0.145, *[0.148, 0.142] * 4])
        self.assertAlmostEqual(q["figures"]["torque_nm"]["s"], math.sqrt(8 * 0.003**2 / 9) / 0.145, 9)
        self.assertEqual({k: v["tolerance"] for k, v in q["figures"].items()}, {"torque_nm": 0.085, "put_back_pct": 0.1})   # 3 sqrt(2) 1.95 % = 8.3 %
        self.assertEqual(len(set(q["start_states_sha256"].values())), 8)
        self.assertIn("within 8.5 %", (out / "table.md").read_text())
        self.assertEqual(files(), before)                                                     # the earlier run is only read
        self.assertEqual((start(out, first / "drift").returncode, answer(out)), (2, q))       # never over an earlier result

        for k, env, why in ((3, {"DRAW_STOPS": "3"}, "stopped"), (8, {"DRAW_SHORT": "8"}, "10999 of 11000 steps")):
            out = self.out()
            r = start(out, first / "drift", **env)
            q = answer(out)
            self.assertEqual((r.returncode, q["told"], q["figures"], [x["run"] for x in q["runs"] if x["status"] != "done"]), (1, False, {}, [f"shuffled, seed {k}"]), r.stdout)
            self.assertIn("cannot be told", r.stdout)
            self.assertIn(why, r.stdout)
        shutil.rmtree(out / "draws/seed_5")
        r = self.call("judge", out, tool=[sys.executable, str(launcher.with_name("drift_draws.py"))], lease=False)
        self.assertEqual((r.returncode, "shuffled, seed 5: missing" in r.stdout), (1, True), r.stdout + r.stderr)

        for code, env, why in ((7, {"NO_LEASE": "1"}, "no gq lease"), (7, {"GQ_CARD": "3"}, "only GPU 2 or 4"), (7, {"GQ_CARD": "2,4"}, "only GPU 2 or 4"), (7, {"SMI_NAME": "NVIDIA GeForce RTX 3090"}, "not an NVIDIA RTX A2000")):
            out = self.out()
            r = start(out, first / "drift", **env)
            self.assertEqual((r.returncode, why in (out / "card.log").read_text(), (out / "draws").exists()), (code, True, False), r.stdout + r.stderr)
        for path, why in (("drift/program_binary", "is not the program"), ("drift/cases/splash_4mm.json", "is not the case"), ("drift/splash_4mm_cell_order.bin", "start state")):
            p = first / path
            keep = p.read_bytes()
            p.write_bytes(keep + b" ")
            out = self.out()
            r = start(out, first / "drift")
            p.write_bytes(keep)
            self.assertEqual((r.returncode, why in r.stderr, out.exists()), (4, True, False), r.stderr)


@unittest.skipUnless(DATA.is_dir(), f"the data folder {DATA} is absent: the judges are not compared with the recorded figures")
class Recorded(unittest.TestCase):
    def test_splash_of_m1_109(self):
        d = DATA / "M1-109/splash_4mm_rel002_100"
        r = judges.m109().analyse_stage1_4mm(d, "t", 100, 0.02)
        self.assertEqual([r[k] for k in ("sump_10_50ms_std_pa", "guard_ever_put_back_pct", "torque_nm", "bath_spread_last_pct", "excluded_runaways")], [65.34, 0.0843, 0.1447, 0.0049, 0])

    def test_ring_of_m1_109(self):
        self.assertEqual(judges.ring(DATA / "M1-109/ring_2mm_win/record.json", {})["drag_D_14ms"], 0.9075)

    def test_rest_of_m1_108(self):
        _, scatter, _, _ = judges.m109().sump_false_pressure_stats(DATA / "M1-108/still_4mm_rel010_20", t_lo=0.01, t_hi=0.05)
        self.assertEqual(round(scatter, 2), 47.05)

    def as_release_run(self, folder, case, steps, states):
        """A folder as the release program leaves it, around states of another program."""
        (folder / "record_states").mkdir()
        for k, (t, write) in enumerate(states):
            write(folder / f"record_states/state_{k:04d}.bin")
        end = case["wcsph"]["end_time_s"]
        n = (folder / "record_states/state_0000.bin").stat().st_size // 28
        (folder / "record.json").write_text(json.dumps({"case": {**case, "state_times_s": [t for t, _ in states]}, "dam_break": {"steps": steps, "fluid_particles": n, "derived": {"steps": steps, "dt_s": end / steps}, "simulated_time_s": end, "wall_time_s": 1.0}}))
        return folder / "record.json"

    def test_jet_of_m1_092_and_m1_087(self):
        """The stored runs held the long jet, 0.96 s. Whole: the recorded force and clumps. Cut to 0.32 s and put into the form of the release program: the same force,
        which is read over 0.15 to 0.30 s, and the clumps of 0.10 to 0.32 s alone (0.1343 against 0.1771 over the whole run: they grow)."""
        s = run.load_set()["cases"]["jet_032"]
        want = json.loads((judges.ROOT / "validation/runs/M1-092/summary.json").read_text())["jet"]
        reading, n4 = judges.tool("validation/runs/M1-055/reading.py"), lambda v: float(f"{v:.4g}")
        with tempfile.TemporaryDirectory() as t:
            case = json.loads(run.write_cases(run.load_set(), ["jet_032"], pathlib.Path(t) / "cases")["jet_032"].read_text())["dam_break"]
            for name, d, clumps in (("map, guard, no shift at walls", DATA / "M1-092/jet_guard_noshift", 13.43), ("map and guard (M1-087)", DATA / "M1-087/raw/watch_jet_on_guard", 0.0)):
                self.assertEqual(judges.jet_clumps(d)["clump_share"], want[name]["clumps"]["clump_share"])
                f = pathlib.Path(t) / d.name
                f.mkdir()

                front = np.fromfile(d / "state_t0.000.bin", "<f4")[2:].reshape(-1, 7)[:, 0] - reading.DX > case["column_origin_m"][0]
                self.assertEqual(front.sum(), s["particles"])                                 # the long column reached further back; its front is the short one

                def release_form(p, front=front):
                    a = np.fromfile(p, "<f4")
                    x = a[2:].reshape(-1, 7)[front].astype(float) - [reading.DX, reading.DY, 0, 0, 0, 0, 0]
                    x[:, 6] = reading.S.C0**2 * (x[:, 6] - reading.S.RHO)
                    return struct.pack("<dd", len(x), round(float(a[1]), 2)) + x.astype("<f4").tobytes()

                states = [(round(0.01 * k, 2), lambda q, p=d / f"state_t{0.01 * k:.3f}.bin": q.write_bytes(release_form(p))) for k in range(33)]
                record = self.as_release_run(f, case, 9387, states)
                with open(d / "p.csv") as a, open(f / "record_probes.csv", "w") as b:
                    b.write(next(a))
                    b.writelines(itertools.takewhile(lambda q: float(q.split(",", 1)[0]) <= 0.32 + 1e-9, a))
                v = judges.jet(record, s)
                self.assertEqual(({"mean": n4(v["force_mean"]), "half_range": n4(v["force_half_range"])}, v["most_behind_plate_at_a_saved_time"], v["clumps_states"]), ({k: want[name]["wall"]["wall_force"][k] for k in ("mean", "half_range")}, 0, 23), name)
                self.assertAlmostEqual(v["clumps_pct"], clumps, 2)

    @unittest.skipUnless(os.environ.get("SMALL_SET_SLOW"), "reads 401 states, 3 to 6 min: set SMALL_SET_SLOW=1")
    def test_fall_of_m1_096(self):
        """Without its wall particles the stored run gives the recorded figures."""
        d = DATA / "M1-096/raw/fall_fall_shift_first_term_two_sided"
        want = json.loads((judges.ROOT / "validation/runs/M1-096/summary.json").read_text())["fall"]["runs"]["fall_shift_first_term_two_sided"]
        with tempfile.TemporaryDirectory() as t:
            case = json.loads(run.write_cases(run.load_set(), ["fall_4mm"], pathlib.Path(t) / "cases")["fall_4mm"].read_text())["dam_break"]
            record = self.as_release_run(pathlib.Path(t), case, 146667, [(round(0.005 * k, 3), lambda q, k=k: q.symlink_to(d / f"state_{k:04d}.bin")) for k in range(401)])
            v = judges.fall(record, run.load_set()["cases"]["fall_4mm"])
        late = want["windows"]["late"]
        self.assertEqual((v["folded_excess_points"], v["clumps_pct"], v["deepest_oil_in_wall_spacings"], v["fewest_folded"], v["fewest_never_at_surface"], v["states_in_window"]),
                         (late["delta_fold"], late["clump_clean_max"], want["meta"]["deepest_oil_in_wall_spacings"], late["surf_n_min"], late["never_n_min"], 101))
        self.assertEqual(round(v["folded_excess_points"], 4), -0.0002)

    def test_saved_state_becomes_the_watch_state(self):
        """Saved at step 10 999 by the program, against the watch file of step 11 000: one step of motion apart."""
        d = DATA / "M1-109/splash_4mm_rel002_100"
        with tempfile.TemporaryDirectory() as t:
            p = pathlib.Path(t) / "state_000.bin"
            judges.write_watch_state(d / "full.state_0000010999.bin", p)
            (ta, a), (tb, b) = judges.m109().read_state(p), judges.m109().read_state(d / "state_030.bin")
        self.assertEqual(a.shape, b.shape)
        self.assertAlmostEqual(tb - ta, 0.15 / 11000, 9)
        self.assertLess(abs(a[:, :3] - b[:, :3]).max(), abs(a[:, 3:6]).max() * 0.15 / 11000 * 1.1)
        m = (a[:, 1] > 0.008) & (a[:, 1] < 0.052) & (a[:, 0] > 0.012) & (a[:, 0] < 0.250)
        self.assertLess(abs(a[m, 6].mean() - b[m, 6].mean()), 5.0)


@unittest.skipUnless((RAW / "M1-033-out").is_dir() and (RAW / "M1-021-runs").is_dir(), f"the raw records of M1-021 and M1-033 under {RAW} are absent")
class RecordedRaw(unittest.TestCase):
    """The new judges on whole records of the release program, without a detour through the histories in git."""

    def test_tank_of_m1_033(self):
        s, want = run.load_set(), json.loads((judges.ROOT / "validation/runs/M1-033/summary.json").read_text())
        self.assertEqual(judges.drain(RAW / "M1-033-out/drain_n10.json", s["cases"]["drain_n10"])["cd"], want["drain"]["drain_n10"]["cd"])
        v = judges.emitter(RAW / "M1-033-out/emitter_n10.json", s["cases"]["emitter_n10"])
        self.assertEqual({k: q / 100 for k, q in v["errors_with_sign_pct"].items()}, want["emitter"]["emitter_n10"]["relative_error"])
        self.assertEqual((round(v["plane_20mm_error_pct"], 3), round(v["plane_floor_error_pct"], 3)), (0.029, 0.029))

    @needs_curves
    def test_dam_break_of_m1_021(self):
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t)
            for a, b in (("json", "record.json"), ("csv", "record_probes.csv")):
                (t / b).symlink_to(RAW / f"M1-021-runs/a2000_4/dp5_c80_nom.{a}")
            v = judges.dam(t / "record.json", run.load_set()["cases"]["dam_5mm"])
        self.assertEqual([round(v[k], 4) for k in ("front_speed", "area_peak_mb", "later_over_measured", "impulse_88ms_mb_s")], [1.6052, 2490.594, 1.8098, 6.0847])


if __name__ == "__main__":
    unittest.main()
