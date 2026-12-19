"""Figures of the small set (M1-118), read from what the release program writes. LLM-built (R26/A57 to R26/A60), not expert-reviewed.

No figure is defined here a second time: scatter, bath spread, torque, put-back share and D come from validation/runs/M1-109/analyse.py (the
first is the function of M1-108), clocks and the run time inside a saved state from validation/runs/M1-115/order_test/analyse_order_test.py,
the discharge coefficient and the three flows of the tank from validation/runs/M1-033/analyse.py, the dam-break scores from
validation/metrics/dam_break/dam_break_scores.py.
Those functions read what the watch programs of M1-108 and M1-109 wrote. The release program writes saved states and another record, so
`bridge` puts them into that form: the same numbers (position, velocity, pressure from the stored density), in f32 as there."""
import importlib.util, json, math, pathlib, struct, sys

import numpy as np
from scipy.spatial import cKDTree

ROOT = pathlib.Path(__file__).resolve().parents[3]
_loaded = {}


def tool(path):
    """A script of the repository as a module. Nothing is written beside it, and a script that ends itself on import is a ValueError here."""
    if path not in _loaded:
        spec = importlib.util.spec_from_file_location("small_set_" + path.replace("/", "_").removesuffix(".py").replace("-", "_"), ROOT / path)
        mod = importlib.util.module_from_spec(spec)
        keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True
        try:
            spec.loader.exec_module(mod)
        except SystemExit as e:
            raise ValueError(f"{path} cannot be used here: {e}") from None
        finally:
            sys.dont_write_bytecode = keep
        _loaded[path] = mod
    return _loaded[path]


def m109():
    return tool("validation/runs/M1-109/analyse.py")


def order_test():
    return tool("validation/runs/M1-115/order_test/analyse_order_test.py")


def read_saved(path):
    """Header of a saved state and its liquid: x, y, z, vx, vy, vz, rho of the slots in the bath (saved_state.rs, format 2). The program has
    checked the checksum of what it reads; here only the form is checked."""
    b = path.read_bytes()
    fmt, n = struct.unpack("<IQ", b[8:20]) if len(b) >= 28 else (None, 0)
    if b[:8] != b"PSSTATE\0" or fmt != 2:
        raise ValueError(f"{path} is not a saved state of format 2")
    header, at = json.loads(b[20:20 + n]), 20 + n

    def array():
        nonlocal at
        size, count = struct.unpack("<IQ", b[at:at + 12])
        if size not in (4, 8) or at + 12 + size * count > len(b) - 8:
            raise ValueError(f"{path} is cut off")
        v = np.frombuffer(b, f"<u{size}", count, at + 12)
        at += 12 + size * count
        return v

    for _ in range(header["host_arrays"]):
        array()
    fluid = np.stack([array().view("<f8") for _ in range(7)], axis=1)
    return header, fluid[array() == 0]


def write_watch_state(saved, out):
    """One saved state as state_*.bin of the watch programs: count and time, then x, y, z, vx, vy, vz, p per particle."""
    header, f = read_saved(saved)
    case = header["case"]
    f = f.copy()
    f[:, 6] = case["sound_speed_m_s"] ** 2 * (f[:, 6] - case["density_kg_m3"])               # wcsph.rs, eos_pressure
    out.write_bytes(struct.pack("<dd", len(f), header["time_s"]) + f.astype("<f4").tobytes())


def bridge(record, states, out):
    """The watch form of a scene run in the new folder `out`: record.json and state_*.bin, also what scripts/render_2d_slices.py reads."""
    out.mkdir()
    s = record["scene"]
    c = s.get("circulation") or {}
    body = s["body_loads"]["bodies"][0]
    rec = {"note": "made from the record and the saved states of the release program", "case": record["case"], "code_revision": record["code_revision"],
           "steps_done": s.get("steps_done", s["steps"]), "end_time_s": s["end_time_s"], "initial_particles": s["initial_state"]["fluid_particles"],
           "wall_map_guard": s.get("wall_map_guard", {}), "ledger": c.get("ledger"), "excluded": (c.get("excluded_oil") or {}).get("each", []),
           "disk_columns": ["t_s", "force_n", "torque_about_axis_nm"], "disk": [r[:3] for r in body["series"]],
           "elapsed_s": s["performance"]["elapsed_s"], "device_memory_mib": s["performance"].get("peak_device_memory_mib")}
    (out / "record.json").write_text(json.dumps(rec) + "\n")
    for k, p in enumerate(sorted(states)):
        write_watch_state(p, out / f"state_{k:03d}.bin")


def rest(record, watch, spec):
    """Scatter of the pressure about the hydrostatic one, pooled over 10-50 ms, and uses of the guard at the housing (wall group 0)."""
    s = record["scene"]
    _, scatter, _, _ = m109().sump_false_pressure_stats(watch, t_lo=0.01, t_hi=0.05)
    totals = s["wall_map_guard"]["totals"]
    return {"sump_scatter_pa": None if scatter is None else round(scatter, 2), "housing_guard_uses": int(totals[0]["uses"])}


def splash(record, watch, spec):
    """The figures of stage 1 of M1-109. Without saved states over 10-50 ms (speed mode) the scatter is None."""
    w = record["case"]["wcsph"]
    r = m109().analyse_stage1_4mm(watch, "small_set", w["density_reset_interval_steps"], w["density_reset_relaxation"])
    return {"sump_scatter_pa": r["sump_10_50ms_std_pa"], "runaways": r["excluded_runaways"], "torque_nm": r["torque_nm"],
            "late_bath_spread_pct": r["bath_spread_last_pct"], "put_back_pct": r["guard_ever_put_back_pct"],
            "ledger_closes": record["scene"]["circulation"]["ledger_closes_every_step"] is True}


def ring(record_path, spec):
    r = m109().analyse_ring(record_path)
    return {"drag_D_14ms": r["D_14ms"], "deepest_oil_in_wall_spacings": r["deepest_oil_in_wall_spacings"], "oil_inside_gap": r["oil_inside_gap"]}


def mixed(record, spec):
    """Torque: mean of the samples after the start state. The case samples every 200 steps and the state fixes that, so 400 steps give three."""
    s = record["scene"]
    start = s["resumes"][-1]["time_s"]
    disk = next(b for b in s["body_loads"]["bodies"] if b["label"] == "disk")
    tq = [abs(float(r[2])) for r in disk["series"] if r[0] >= start - 1e-9]
    return {"ledger_closes": s["circulation"]["ledger_closes_every_step"] is True, "runaways": int(s["circulation"]["ledger"]["excluded"]),
            "torque_nm": round(sum(tq) / len(tq), 5) if tq else None, "torque_samples": len(tq)}


def edges(record, watch, spec):
    """The figures of rest, and the uses of the guard at the box under the oil. The record names the body of each wall group."""
    g = record["scene"]["wall_map_guard"]
    return {**rest(record, watch, spec), "box_guard_uses": int(g["totals"][g["wall_groups"].index("edge_box")]["uses"])}


def rollers(record, watch, spec):
    """Mean torque of each of the two bodies about its own axis over the window; mirror images add up to zero. The difference is their sum over
    their mean size, so two torques of the same sign differ by 200 %. The sum over the bodies is the program's own check."""
    loads, (lo, hi) = record["scene"]["body_loads"], spec["window_s"]
    means = []
    for b in loads["bodies"]:
        t = [float(r[2]) for r in b["series"] if lo - 1e-9 <= r[0] <= hi + 1e-9]
        means.append(sum(t) / len(t) if t else math.nan)
    if len(means) != 2 or not sum(map(abs, means)) > 0:
        raise ValueError(f"torques {means}: the case needs two bodies under load in {lo}-{hi} s")
    a, b = means
    return {"torque_difference_pct": 200 * abs(a + b) / (abs(a) + abs(b)), "bodies_add_up": loads["sum_check"]["within_tolerance"] is True, "torques_nm": means}


# ---- cases whose figures stand in the record: no saved states

def tank(record_path, spec):
    """The program's own acceptance (cases/hydrostatic/README.md): pressure at three depths of the centre column, fastest particle, liquid lost."""
    w = json.loads(record_path.read_text())["wcsph"]
    a, errors = w["acceptance"], [q["relative_error"] for q in w["pressure_samples"]]
    if len(errors) != 3 or None in errors:
        raise ValueError(f"pressure at three depths expected, the record has {errors}")
    return {"worst_pressure_error_pct": 100 * max(map(abs, errors)), "fastest_mm_s": 1000 * a["residual_velocity_m_s"], "none_lost": a["mass_conserved"] is True}


def couette(record_path, spec):
    """The program's own acceptance (cases/couette/README.md): means over 0.2-0.3 s at seven radii, and the torque on the inner cylinder."""
    a = json.loads(record_path.read_text())["couette"]["acceptance"]
    torque = 100 * a["torque_relative_error"]
    return {"profile_error_pct": 100 * a["profile_max_abs_error_over_omega_r1"], "torque_error_pct": abs(torque), "torque_error_with_sign_pct": torque,
            "oil_inside_gap": a["fluid_conserved_inside_gap"] is True}


def film(record_path, spec):
    """A thin film on a turning wall: torque against the thin-film solution, thickness on the rising over that on the falling side, and particles that
    left the film. The program takes the means over the window and follows every particle (film.rs); its definitions stand in the record."""
    c = json.loads(record_path.read_text())["couette"]
    f, t = c["film"], c["torque"]
    torque = 100 * t["relative_error"]
    return {"torque_error_pct": abs(torque), "rising_over_falling": f["thickness"]["rising_over_falling"], "thrown_off": int(f["thrown_off"]["particles_ever"]), "lost": int(f["lost"]["particles_ever"]),
            "torque_error_with_sign_pct": torque, "torque_over_weight_moment": t["mean_per_length_n"] / t["weight_moment_mean_per_length_n"], "first_thrown_off_s": f["thrown_off"]["first_time_s"],
            "first_outside_the_domain_s": f["lost"]["first_time_outside_the_domain_s"], "guard_uses": c["wall_map_guard"]["uses"],
            "thickness_mm": {k: 1000 * f["thickness"][k + "_m"] for k in ("rising", "top", "falling")}, "steady_film_mm": {k: 1000 * f["analytic"][k + "_m"] for k in ("rising", "top", "falling")}}


def film_pictures(record_path, out):
    """The first layer along the axis at the end, in the form scripts/render_2d_slices.py reads: the axis moved to the middle of a box that is the domain."""
    r = json.loads(record_path.read_text())
    case, (_, t) = r["case"], r["couette"]["averaging_window_s"]
    edge, layer = case["r_inner_m"] + case["film"]["room_m"], case["spacing_m"]
    a = np.array(r["couette"]["film"]["last_layer"], float)
    out.mkdir()
    roller = {"label": "roller", "shape": {"cylinder": {"centre_m": [edge, edge, layer / 2], "radius_m": case["r_inner_m"], "length_m": layer}}, "omega_rad_s": case["omega_rad_s"]}
    (out / "record.json").write_text(json.dumps({"note": "made from the last layer in the record of the release program", "case": {"housing": {"size_m": [2 * edge, 2 * edge, layer]}, "bodies": [roller], "spacing_m": layer}}) + "\n")
    f = np.zeros((len(a), 7))
    f[:, :2], f[:, 2], f[:, 3] = a[:, :2] + edge, 0.5 * layer, a[:, 2]
    (out / "state_000.bin").write_bytes(struct.pack("<dd", len(f), t) + f.astype("<f4").tobytes())


def read_frame(path):
    """Time, and x, y, speed, p of the first layer along the slab (dam_break.rs, write_frame)."""
    with path.open() as f:
        head = f.readline()
    return float(head.split("t_s=")[1].split(";")[0]), np.loadtxt(path, delimiter=",", skiprows=2, ndmin=2)


def flight(record_path, spec):
    """A block in free flight: worst distance of its centre from the parabola, and of a particle from its place in the block, over all frames.
    The program writes x and y of the first of the layers along the slab, so that layer is judged: all layers start alike. A place is the
    particle's start position moved along with the centre of the block; a row of the frames is the same particle in each of them."""
    case = json.loads(record_path.read_text())["case"]
    dp, g, v = case["spacing_m"], case["wcsph"]["gravity_m_s2"], np.array(case["initial_velocity_m_s"])
    n = round(case["column_m"][0] / dp) * round(case["column_m"][1] / dp)
    frames = sorted((read_frame(p) for p in (record_path.parent / "frames").glob("frame_t*.csv")), key=lambda q: q[0])
    if [round(t, 6) for t, _ in frames] != [round(t, 6) for t in sorted(case["frame_times_s"])] or frames[0][0] != 0:
        raise ValueError(f"{len(frames)} frames, the case asks for {len(case['frame_times_s'])} from 0 s on")
    off = [(len(a), t) for t, a in frames if len(a) != n or not np.isfinite(a).all()]
    if off:
        raise ValueError(f"{off[0][0]} good particles in the first layer at {off[0][1]} s, the block has {n}: one left the layer")
    start = frames[0][1][:, :2]
    centre_off = place_off = 0.0
    for t, a in frames:
        c = a[:, :2].mean(0)
        way = np.linalg.norm(a[:, :2] - c - (start - start.mean(0)), axis=1)
        order = cKDTree(a[:, :2] - c).query(start - start.mean(0))[0]
        if way.max() > dp and order.max() < 0.5 * dp:                                        # the block is whole, only the rows are not
            raise ValueError(f"the rows at {t} s stand in another order than at the start")
        centre_off = max(centre_off, float(np.linalg.norm(c - (start.mean(0) + v * t - [0.0, g * t * t / 2]))))
        place_off = max(place_off, float(way.max()))
    return {"centre_off_parabola_spacings": centre_off / dp, "worst_place_off_spacings": place_off / dp, "frames": len(frames), "particles_judged": n}


def flight_pictures(record_path, out):
    """First, middle and last frame in the form scripts/render_2d_slices.py reads; the speed stands in the first velocity column."""
    case = json.loads(record_path.read_text())["case"]
    out.mkdir()
    layer = case["spacing_m"]
    box = {"housing": {"size_m": [*case["tank_size_m"], layer]}, "bodies": [], "spacing_m": layer}
    (out / "record.json").write_text(json.dumps({"note": "made from the frames of the release program", "case": box}) + "\n")
    frames = sorted(map(read_frame, (record_path.parent / "frames").glob("frame_t*.csv")), key=lambda q: q[0])
    for k in sorted({0, len(frames) // 2, len(frames) - 1}):
        t, a = frames[k]
        f = np.zeros((len(a), 7))
        f[:, :2], f[:, 2], f[:, 3], f[:, 6] = a[:, :2], 0.5 * layer, a[:, 2], a[:, 3]
        (out / f"state_{k:03d}.bin").write_bytes(struct.pack("<dd", len(f), t) + f.astype("<f4").tobytes())


# ---- known failures: tank with a slot, dam break

def tank_run(record_path, spec):
    """Record, its block and its samples of a whole run of the tank with a slot. ValueError when it is not the committed case of M1-033, stopped
    early, lost a particle or has an open ledger: the conditions of M1-033, analyse.py, main."""
    rec = json.loads(record_path.read_text())
    d, case, want = rec["tank_drain"], rec["case"], json.loads((ROOT / spec["scheme_not_tested"]["case_file"]).read_text())["tank_drain"]
    other = [k for k in want if k != "wcsph" and case.get(k) != want[k]] + [k for k in want["wcsph"] if case["wcsph"].get(k) != want["wcsph"][k]]
    if other or not d["wall_particles"] > 0:
        raise ValueError(f"not the case {spec['scheme_not_tested']['case_file']}: {other or 'no wall particles'}")
    wrong = [k for k, v in d["acceptance"].items() if v is False]
    if d["ledger"]["closes_every_step"] is not True or d["acceptance"]["pass"] is not True or d["steps"] != d["derived"]["steps"] or d["flooding"]["flagged"]:
        raise ValueError(f"not a whole run: {d['steps']} of {d['derived']['steps']} steps, failed checks of the program: {wrong}")
    return case, d, np.array(d["samples"], dtype=float)


def drain(record_path, spec):
    """Discharge coefficient over the head band, and its spread over four parts of the band, by the rules of M1-033. The head is the liquid above the floor."""
    a = tool("validation/runs/M1-033/analyse.py")
    case, d, s = tank_run(record_path, spec)
    head = s[:, 4] * d["particle_volume_m3"] / (a.W * case["tank_size_m"][2])
    v = a.drain(s[:, 0], head)
    if v["cd"] is None or not v["full_band"]:
        raise ValueError(f"the head fell to {head[-1] / a.A:.2f} slot widths only, the band ends at {a.LO / a.A:g}")
    return {"cd": v["cd"], "cd_spread_pct": 100 * v["spread_over_cd"], "cd_per_head_band": [q["cd"] for q in v["sub_bands"]], "rms_head_mm": v["rms_head_mm"], "window_s": v["window_s"]}


def emitter(record_path, spec):
    """Error of the flow through two planes and the sink against the prescribed one, over 0.3-1.3 s, by the rules of M1-033."""
    a = tool("validation/runs/M1-033/analyse.py")
    _, d, s = tank_run(record_path, spec)
    (lo, hi), apart = a.EMIT_WINDOW, float(np.diff(s[:, 0]).max())
    v = a.emitter(s, d["particle_volume_m3"], d["supply_m3_s"])
    if v["window_s"][0] > lo + apart or v["window_s"][1] < hi - 1e-9:
        raise ValueError(f"the samples cover {v['window_s']} s, not {lo}-{hi} s")
    e = {k: 100 * q for k, q in v["relative_error"].items()}
    return {**{f"{k}_error_pct": abs(q) for k, q in e.items()}, "errors_with_sign_pct": e, "window_s": v["window_s"]}


def tank_pictures(record_path, out):
    """The last frame in the form scripts/render_2d_slices.py reads, moved so that the sink lies at y = 0; the floor as one box per layer and side."""
    case = json.loads(record_path.read_text())["case"]
    with (record_path.parent / "frames/frame_4_end.csv").open() as f:
        t = float(f.readline().split("t_s=")[1])
        a = np.loadtxt(f, delimiter=",", skiprows=1, ndmin=2)
    dp, (wide, high, deep), o = case["spacing_m"], case["tank_size_m"], case["outlets"][0]
    up, middle, half = -o["centre_m"][1], o["centre_m"][0], o["half_extents_m"][0]
    floor = []
    for k in range(round(case["slot"]["floor_thickness_m"] / dp)):                           # cut back at 45 degrees (tank_drain.rs)
        for lo, hi in ((0.0, middle - half - k * dp), (middle + half + k * dp, wide)):
            floor.append({"label": "floor", "shape": {"box": {"centre_m": [(lo + hi) / 2, up - (k + 0.5) * dp, deep / 2], "size_m": [hi - lo, dp, deep]}}})
    out.mkdir()
    (out / "record.json").write_text(json.dumps({"note": "made from the last frame of the release program", "case": {"housing": {"size_m": [wide, high + up, deep]}, "bodies": floor, "spacing_m": dp}}) + "\n")
    f = np.zeros((len(a), 7))
    f[:, :3], f[:, 3] = a[:, 1:4] + [0.0, up, 0.0], a[:, 4]
    (out / "state_000.bin").write_bytes(struct.pack("<dd", len(f), t) + f.astype("<f4").tobytes())


def dam_rules(spec):
    """The scores script of M1-031, with the limits of the set compared with its bands. It reads curves that are not in git (M1-075)."""
    m = tool("validation/metrics/dam_break/dam_break_scores.py")
    for check, band in (("front_speed", m.FRONT_BAND), ("area_peak_mb", m.PEAK_BAND), ("later_over_measured", m.LATER_BAND), ("impulse_88ms_mb_s", m.IMPULSE_BAND)):
        limit = spec["checks"][check]["limit"]["range"]
        if max(abs(a - b) for a, b in zip(limit, band)) > 1e-9:
            raise ValueError(f"the limit of {check} is {limit}, the scores script has {list(band)}")
    return m


def dam(record_path, spec):
    """Front speed, sensor-area peak, later pressure and 88 ms impulse of one draw, by the rules of M1-031 (validation/metrics/dam_break/DEFINITIONS.md).
    The script refuses any other case. Without 88 ms after the arrival no pressure figure is given, not even a peak that is already too high."""
    m, r = dam_rules(spec), json.loads(record_path.read_text())["dam_break"]
    run = {"run": "small set", "history": record_path.with_name("record_probes.csv"), "record": record_path}
    try:
        v = m.load_run(run, {"spacing_m": spec["spacing_m"], "c0_m_s": spec["c0_m_s"], "probes": {"line": "p_s1_pa", "area": "pa_s1_pa"}}, ROOT)
    except SystemExit as e:
        raise ValueError(str(e)) from None
    if v["stopped"] or abs(v["last_sample_s"] - r["simulated_time_s"]) > 1e-6:
        raise ValueError(f"the probe history ends at {v['last_sample_s']} s, the run at {r['simulated_time_s']} s")
    out = {"front_speed": v["front"].get("speed"), "arrival_s": v["arrival_s"], "recorded_after_arrival_ms": v.get("recorded_after_arrival_ms"),
           "impulse_a_mb_s": v["impulse"].get("a_mb_s"), "impulse_a_right_by_cancellation": v["impulse"].get("cancellation"), "verdicts_of_the_scores_script": {k: v[k]["verdict"] for k in m.SCORES},
           "max_speed_m_s": r["stability"]["max_speed_over_run_m_s"], "guard_uses": (r.get("wall_map_guard") or {}).get("uses")}
    if (out["recorded_after_arrival_ms"] or 0.0) >= m.SPAN:
        out |= {"area_peak_mb": v["area_peak"]["mb"], "later_over_measured": v["later"]["mean_over_measured_median"], "impulse_88ms_mb_s": v["impulse"]["b_mb_s"]}
    return out


def wall_read(log):
    """Worst error of the f32 map over every wall of the host test of M1-115 step 4: S, G and d."""
    rows = [json.loads(line) for line in log.read_text().splitlines() if line.startswith("{")]
    if not rows:
        raise ValueError("the host test printed no figures")
    worst = lambda k: max(r["worst_f32"][k] for r in rows)
    return {"S_error": round(worst(0), 5), "G_error_of_full_push": round(worst(1), 5), "distance_error_spacings": round(worst(4), 4), "walls": len(rows)}


def speed(record, state_elapsed_s=0.0):
    """Fluid-particle-steps per second over the step loop, the stages the record has, peak memory.
    Saving states is taken out of the loop time: it happens for the judges, and its cost is that of the disk."""
    c = next((record[k] for k in ("couette", "wcsph", "dam_break", "tank_drain") if k in record), None)
    s = c or record["scene"]
    p = s["performance"]
    tank = "tank_drain" in record
    n = s["initial_liquid_particles"] if tank else s["fluid_particles"] if c else s["initial_state"]["fluid_particles"]
    at_work = n
    if tank:                                                                                 # liquid comes and goes: the mean over the samples, not the pool
        t, active = np.array([r[:2] for r in s["samples"]], dtype=float).T
        at_work = float(np.trapezoid(active, t) / (t[-1] - t[0]))
        if not at_work > 0:
            raise ValueError("the samples show no liquid")
    first = 0 if c or not s.get("resumes") else s["resumes"][-1]["step"]
    steps = (s["steps"] if c else s.get("steps_done", s["steps"])) - first
    saved = s.get("saved_states") or {}
    saving = saved.get("seconds_per_save_mean", 0.0) * saved.get("written", 0)
    own = p.get("wall_time_s") is not None and p.get("particle_steps_per_second") is not None
    loops = {"elapsed_s": p["elapsed_s"] - state_elapsed_s - saving} if "elapsed_s" in p else {}
    if own:
        loops["wall_time_s"] = p["wall_time_s"] - saving
    if not loops or min(loops.values()) <= 0 or steps <= 0:
        raise ValueError("the record gives no time of the step loop")
    stages = {}
    for name, q in (p.get("stages") or {}).items():
        t = q.get("total_s_estimate", q.get("total_s"))
        stages[name] = {"seconds": t, "gpu": str(q.get("kind", "")).startswith("gpu")}
    basis = "wall_time_s" if own else "elapsed_s"
    gpu = [q["seconds"] for q in stages.values() if q["gpu"]]
    uncovered = None
    if gpu and None not in gpu:                                                              # the guard readback waits for the card: not added
        uncovered = loops[basis] + saving - sum(gpu) - ((stages.get("io") or {}).get("seconds") or 0.0)
    memory = p.get("peak_device_memory_mib") if not c else s["device_memory"]["peak_used_bytes"] / 1048576
    return {"particles": n, **({"mean_particles": at_work} if tank else {}), "steps": steps, "loop_s": loops[basis], "loop_basis": basis, "saving_s": saving, "psps": at_work * steps / loops[basis],
            "psps_by_basis": {k: at_work * steps / v for k, v in loops.items()}, "stages": stages, "not_covered_s": uncovered, "peak_memory_mib": memory,
            "wall_map_bytes": (s.get("wall_map") or {}).get("bytes")}
