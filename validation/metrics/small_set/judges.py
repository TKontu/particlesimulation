"""Figures of the small set (M1-118), read from what the release program writes. LLM-built (R26/A57 to R26/A62), not expert-reviewed.

No figure is defined here a second time: scatter, bath spread, torque, put-back share and D come from validation/runs/M1-109/analyse.py (the
first is the function of M1-108), clocks and the run time inside a saved state from validation/runs/M1-115/order_test/analyse_order_test.py,
the discharge coefficient and the three flows of the tank from validation/runs/M1-033/analyse.py, the dam-break scores from
validation/metrics/dam_break/dam_break_scores.py, the force and the clumps of the jet from validation/runs/M1-055/reading.py and
validation/runs/M1-092/analyse.py, the density comparison of the falling cubes from validation/runs/M1-096/analyse.py.
Those functions read what the watch programs of M1-108 and M1-109 wrote. The release program writes saved states and another record, so
`bridge` puts them into that form: the same numbers (position, velocity, pressure from the stored density), in f32 as there."""
import contextlib, importlib.util, json, math, os, pathlib, struct, sys, tempfile

import numpy as np
from scipy.spatial import cKDTree

ROOT = pathlib.Path(__file__).resolve().parents[3]
_loaded = {}


def tool(path, args=None, upto=None):
    """A script of the repository as a module. Nothing is written beside it, and a script that ends itself on import is a ValueError here.
    args: what a script that reads its command line on import finds there. upto: only the source before this text, for a script without a main guard."""
    if path not in _loaded:
        spec = importlib.util.spec_from_file_location("small_set_" + path.replace("/", "_").removesuffix(".py").replace("-", "_"), ROOT / path)
        mod = importlib.util.module_from_spec(spec)
        keep, sys.dont_write_bytecode = (sys.dont_write_bytecode, sys.argv), True
        if args is not None:
            sys.argv = [path, *args]
        try:
            if upto is None:
                spec.loader.exec_module(mod)
            else:
                source = (ROOT / path).read_text()
                exec(compile(source[:source.index(upto)], str(ROOT / path), "exec"), mod.__dict__)
        except SystemExit as e:
            raise ValueError(f"{path} cannot be used here: {e}") from None
        finally:
            sys.dont_write_bytecode, sys.argv = keep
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
    """A block in free flight: worst distance of its centre from the parabola, and of a particle from its place in the block, over all saved times and all
    layers. A place is the particle's start position moved along with the centre of the block. The slab has no end: a particle that leaves it on one side
    comes back on the other, so its way along the slab is added up from one saved time to the next.

    This needs a row of the states to be the same particle every time. The program never moves particles in memory and writes them in that order
    (neighbours.rs, dam_break.rs: write_state); here the first state must be the block as dam_break.rs fills it, row by row. A later change of the order
    would show as rows that jump while the block as a whole stays where it was: then nothing is judged. Particles that creep away from their places over
    several states are no such change: they fail the limit."""
    case, _, files = dam_states(record_path)
    dp, deep, g, v = case["spacing_m"], case["slab_layers"] * case["spacing_m"], case["wcsph"]["gravity_m_s2"], case["initial_velocity_m_s"]
    nx, ny = (round(q / dp) for q in case["column_m"])
    k, j, i = (q.ravel() for q in np.meshgrid(np.arange(case["slab_layers"]), np.arange(ny), np.arange(nx), indexing="ij"))
    filled = np.stack([case["column_origin_m"][0] + (i + 0.5) * dp, case["column_origin_m"][1] + (j + 0.5) * dp, (k + 0.5) * dp], 1)
    t0, first = m109().read_state(files[0])
    if t0 != 0 or len(first) != len(filled) or np.abs(first[:, :3] - filled).max() > 1e-3 * dp:
        raise ValueError("the first state is not the block as the program fills it, row by row at 0 s")
    in_slab = lambda z: np.where(z % deep >= deep, 0.0, z % deep)
    last, moved, largest_step = first[:, :3], np.zeros_like(filled), 0.0
    centre, place, size, pressure = [], [], [], []
    for p in files:
        t, a = m109().read_state(p)
        x = a[:, :3]
        step = x - last
        step[:, 2] -= deep * np.round(step[:, 2] / deep)
        jump = float(np.linalg.norm(step - step.mean(0), axis=1).max())
        if jump > dp:
            now, before = (np.column_stack([q[:, :2] - q[:, :2].mean(0) + 10.0, in_slab(q[:, 2])]) for q in (x, last))
            if cKDTree(now, boxsize=[100.0, 100.0, deep]).query(before)[0].max() < 0.5 * dp:
                raise ValueError(f"the rows at {t:.4g} s stand in another order than before")
        moved, last, largest_step = moved + step, x, max(largest_step, jump)
        c = moved.mean(0)
        off = np.linalg.norm(moved - c, axis=1)
        centre.append((float(np.linalg.norm(c - [v[0] * t, v[1] * t - g * t * t / 2, 0.0])) / dp, t))
        place.append((float(off.max()) / dp, t, int((off > dp).sum()), float(np.sqrt((off**2).mean())) / dp))
        size.append([t, *(float(np.ptp(x[:, q])) / dp for q in (0, 1))])
        pressure.append([t, float(a[:, 6].min()), float(a[:, 6].mean()), float(a[:, 6].max())])
    worst = max(place)
    return {"centre_off_parabola_spacings": max(centre)[0], "worst_place_off_spacings": worst[0], "centre_worst_at_s": round(max(centre)[1], 4), "worst_place_off_at_s": round(worst[1], 4),
            "particles_beyond_one_spacing_at_the_end": place[-1][2], "rms_place_off_at_the_end_spacings": place[-1][3], "place_off_over_time": [[t, w, n] for w, t, n, _ in place],
            "largest_step_of_a_row_between_two_times_spacings": largest_step / dp, "particles_judged": len(filled), "times": len(files),
            "block_spacings": {"columns": ["t_s", "length", "height"], "start": size[0][1:], "end": size[-1][1:], "over_time": size},
            "pressure_pa": {"lowest": min(q[1] for q in pressure), "highest": max(q[3] for q in pressure), "columns": ["t_s", "lowest", "mean", "highest"], "over_time": pressure}}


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

_PRE_0038_WCSPH_DEFAULTS = {
    "exact_wall_map": False, "wall_map_guard": False, "wall_map_sparse": False,
    "wall_map_ksum_lattice": False, "wall_map_corner_exact_normal": False, "wall_map_pinch_relief": False,
    "shift_wall_tangent_exact_normal": False, "shift_interval_steps": 1,
    "density_rate_from_new_velocity": False, "density_reset_interval_steps": 0,
    "density_reset_two_sided": False, "density_reset_relaxation": 1.0,
    "wall_dissipation_normal_only": False, "riemann_dissipation_min_beta": 0.0,
    "riemann_dissipation_gravity_cut": 0.0, "riemann_dissipation_froude_scale": 0.0,
}


def tank_run(record_path, spec):
    """Record, its block and its samples of a whole run of the tank with a slot. ValueError when it is not the committed case of M1-033, stopped
    early, lost a particle or has an open ledger: the conditions of M1-033, analyse.py, main."""
    rec = json.loads(record_path.read_text())
    d, case, want = rec["tank_drain"], rec["case"], json.loads((ROOT / spec["scheme_not_tested"]["case_file"]).read_text())["tank_drain"]
    other = [k for k in want if k != "wcsph" and case.get(k) != want[k]] + [
        k for k in want["wcsph"]
        if case["wcsph"].get(k, _PRE_0038_WCSPH_DEFAULTS.get(k)) != want["wcsph"][k]
    ]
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


# ---- jet on a plate, falling cubes: all particles at the times of `state_times_s`

def dam_states(record_path):
    """Case, record block and state files of a whole dam_break run that saved states: each of the times the case asks for has its file, with every
    particle, at the first step at or after the time. ValueError otherwise, and when a figure in a file is not finite. One state is in memory at a time."""
    rec = json.loads(record_path.read_text())
    case, r = rec["case"], rec["dam_break"]
    n, dt = r["fluid_particles"], r["derived"]["dt_s"]
    if r["steps"] != r["derived"]["steps"]:
        raise ValueError(f"stopped after {r['steps']} of {r['derived']['steps']} steps")
    files = [record_path.with_name("record_states") / f"state_{k:04d}.bin" for k in range(len(case["state_times_s"]))]
    gone = [t for t, p in zip(case["state_times_s"], files) if not p.is_file()]
    if gone or not files:
        raise ValueError(f"{len(gone)} of {len(files)} states are missing, the first at {gone[0] if gone else '-'} s")
    for want, p in zip(case["state_times_s"], files):
        if p.stat().st_size != 16 + 28 * n:
            raise ValueError(f"{p.name} has {p.stat().st_size} bytes, {n} particles take {16 + 28 * n}: cut off, or a particle is lost")
        t, a = m109().read_state(p)
        if len(a) != n or not -1e-5 * dt <= t - want <= 1.00001 * dt:
            raise ValueError(f"{p.name} holds {len(a)} particles at {t} s, the case asks for {n} at {want} s")
        if not np.isfinite(a).all():
            raise ValueError(f"{p.name}: a particle without a place, speed or pressure at {want} s")
    return case, r, files


BEHIND = 1e-4                                                                                # spacings: above the rounding of a place in f32 (2e-5 at 1.6 m), far below any leak


def jet_clumps(folder, later_s=0.0):
    """The clump count of M1-092 on the states state_t*.bin of a folder, one state in memory at a time. It takes the states from 0.10 s on and also
    reports the last 0.1 s of a jet of 0.96 s: the states of a shorter one are handed over `later_s` later, so that its end falls on 0.96 s."""
    m = tool("validation/runs/M1-092/analyse.py", (".", ".", "."), "STORED = {")
    files = [(float(f.stem[7:]), f) for f in sorted(folder.glob("state_t*.bin"))]
    m.states = lambda _: ((round(t + later_s, 3), np.fromfile(f, "<f4")[2:].reshape(-1, 7).astype(float)) for t, f in files if t > 0.1 - 1e-6)
    try:
        return m.clumps(folder)
    except ZeroDivisionError:
        raise ValueError("no liquid at the plate from 0.10 s on") from None


def jet(record_path, spec):
    """Force on the plate over the momentum flux of the jet, clumps at the plate, and liquid behind it, by the rules of M1-047 and M1-092.
    Force and clumps: the states every 10 ms go into the form of the M1-052 watch tool, which the two scripts read. The force has a value only if
    mean and half range lie on one side of the limit. Behind the plate: the largest count over all saved times, **not** over every step."""
    reading = tool("validation/runs/M1-055/reading.py")
    case, r, files = dam_states(record_path)
    (plate, high), dp = case["tank_size_m"], case["spacing_m"]
    if (plate, 2 * reading.C.AXIS, dp, case["density_kg_m3"], case["sound_speed_m_s"]) != (reading.C.LX, high, reading.DP, reading.S.RHO, reading.S.C0):
        raise ValueError("not the plate, axis, spacing or liquid of M1-047")
    behind, farthest, first = 0, -math.inf, None
    with tempfile.TemporaryDirectory(dir=record_path.parent) as t:
        d = pathlib.Path(t)
        (d / "p.csv").symlink_to(record_path.with_name("record_probes.csv").absolute())
        for want, p in zip(case["state_times_s"], files):
            _, a = m109().read_state(p)
            if min(a[:, 0].min(), a[:, 1].min()) < -0.5 * dp or a[:, 1].max() > high + 0.5 * dp:
                raise ValueError(f"liquid left the tank at {want} s, not through the plate")
            count = int((a[:, 0] > plate + BEHIND * dp).sum())
            behind, farthest = max(behind, count), max(farthest, float(a[:, 0].max() - plate) / dp)
            first = want if count and first is None else first
            if abs(100 * want - round(100 * want)) < 1e-6:
                a[:, 6] = case["density_kg_m3"] + a[:, 6] / case["sound_speed_m_s"] ** 2     # the M1-052 form holds the density
                a[:, :2] += reading.DX, reading.DY
                (d / f"state_t{want:.3f}.bin").write_bytes(struct.pack("<ff", len(a), want) + a.astype("<f4").tobytes())
        v, c = reading.read(d), jet_clumps(d, 0.64)
    seen = f"{behind} particles behind the plate, clumps {100 * c['clump_share']:.3g} %"
    if not v["level"] or "wall_force_over_momentum_flux" not in v:
        raise ValueError(f"the jet is not level ({v['why_not_level']}), so nothing is judged; seen: {seen}")
    f, (lo, hi) = v["wall_force_over_momentum_flux"], spec["checks"]["force_over_momentum_flux"]["limit"]["range"]
    off, limit = abs(f["mean"] - 1), (hi - lo) / 2
    told = off + f["half_range"] <= limit or off - f["half_range"] > limit
    return {"force_over_momentum_flux": f["mean"] if told else None, "clumps_pct": 100 * c["clump_share"], "most_behind_plate_at_a_saved_time": behind,
            "force_mean": f["mean"], "force_half_range": f["half_range"], "force_blocks": [float(q) for q in f["blocks"]], "clumps_states": c["states"], "clumps_worst_state_pct": 100 * c["worst_state"],
            "farthest_beyond_plate_spacings": farthest, "first_behind_plate_s": first, "saved_times": len(files), "steps_between_saved_times": r["steps"] / (len(files) - 1),
            "guard_uses": (r.get("wall_map_guard") or {}).get("uses")}


@contextlib.contextmanager
def numba_cache(folder):
    """A script of M1-095 keeps compiled code beside itself. While it loads, numba is sent to `folder`."""
    keep = os.environ.get("NUMBA_CACHE_DIR")
    os.environ["NUMBA_CACHE_DIR"] = str(folder)
    try:
        import numba
        numba.config.reload_config()
        yield
    finally:
        os.environ.pop("NUMBA_CACHE_DIR")
        if keep is not None:
            os.environ["NUMBA_CACHE_DIR"] = keep


ENOUGH = 50                                                                                  # particles a group needs in every state of the window (M1-093, RULES.md)


def fall(record_path, spec):
    """Excess of folded oil, clumps in deep clean oil over 1.5-2.0 s, and the deepest oil in a wall over the whole run, by the rules of M1-096.
    Its function follows every particle through all states, so it needs each of them. It also reads the wall particles, which a run with the wall map
    does not have: they only enter kernel sums, and oil that is judged lies at least 3 spacings from a wall and 3.5 from a wall particle, out of reach of
    the sums (3 spacings). So an empty list of them gives the same figures (tested on the stored run of M1-096)."""
    case, r, files = dam_states(record_path)
    with tempfile.TemporaryDirectory(dir=record_path.parent) as t:
        d = pathlib.Path(t)
        with numba_cache(d / "numba"):
            m = tool("validation/runs/M1-096/analyse.py", (".", "."))
        for p in files:
            (d / p.name).symlink_to(p.absolute())
        (d / "walls.bin").write_bytes(b"")
        (d / "record.json").write_text(json.dumps({"case": case, "oil": r["fluid_particles"], "walls": 0, "dt_s": r["derived"]["dt_s"], "steps": r["derived"]["steps"], "steps_done": r["steps"],
                                                   "end_time_s": r["simulated_time_s"], "stopped": None, "elapsed_s": r["wall_time_s"], "code": None}))
        meta, windows, _, _ = m.read_fall("fall_4mm", str(d))
    late, (lo, hi) = windows["late"], m.LATE
    wanted = sum(lo - 1e-6 <= q <= hi + 1e-6 for q in case["state_times_s"])
    if late is None or late["states"] != wanted:
        raise ValueError(f"{(late or {}).get('states', 0)} states in {lo}-{hi} s, the case asks for {wanted}")
    enough = min(late["surf_n_min"], late["never_n_min"]) >= ENOUGH
    return {"folded_excess_points": late["delta_fold"] if enough else None, "clumps_pct": late["clump_clean_max"] if late["clean_G"] is not None else None, "deepest_oil_in_wall_spacings": meta["deepest_oil_in_wall_spacings"],
            "fewest_folded": late["surf_n_min"], "fewest_never_at_surface": late["never_n_min"], "folded_excess_smallest_that_counts": late["delta_fold_threshold"], "states_in_window": late["states"],
            "early_folded_excess_points": (windows["early"] or {}).get("delta_fold"), "guard_uses": (r.get("wall_map_guard") or {}).get("uses")}


def state_pictures(record_path, out):
    """The last saved state in the form scripts/render_2d_slices.py reads. Of the tall tank of the jet only the 1.6 m around its axis."""
    case = json.loads(record_path.read_text())["case"]
    t, a = m109().read_state(max(record_path.with_name("record_states").glob("state_*.bin")))
    (wide, high), deep = case["tank_size_m"], case["slab_layers"] * case["spacing_m"]
    low, high = (high / 2 - 0.8, 1.6) if high > 2 * wide else (0.0, high)
    a = a[(a[:, 1] >= low) & (a[:, 1] <= low + high)] - [0, low, 0, 0, 0, 0, 0]
    out.mkdir()
    (out / "record.json").write_text(json.dumps({"note": "made from the last saved state of the release program", "case": {"housing": {"size_m": [wide, high, deep]}, "bodies": [], "spacing_m": case["spacing_m"]}}) + "\n")
    (out / "state_000.bin").write_bytes(struct.pack("<dd", len(a), t) + a.astype("<f4").tobytes())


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
