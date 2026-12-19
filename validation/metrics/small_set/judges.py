"""Figures of the small set (M1-118), read from what the release program writes. LLM-built (R26/A57), not expert-reviewed.

No figure is defined here a second time: scatter, bath spread, torque, put-back share and D come from validation/runs/M1-109/analyse.py (the
first is the function of M1-108), clocks and the run time inside a saved state from validation/runs/M1-115/order_test/analyse_order_test.py.
Those functions read what the watch programs of M1-108 and M1-109 wrote. The release program writes saved states and another record, so
`bridge` puts them into that form: the same numbers (position, velocity, pressure from the stored density), in f32 as there."""
import importlib.util, json, pathlib, struct

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[3]
_loaded = {}


def tool(path):
    """A script of the repository as a module."""
    if path not in _loaded:
        spec = importlib.util.spec_from_file_location("small_set_" + path.replace("/", "_").removesuffix(".py").replace("-", "_"), ROOT / path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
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
    c = record.get("couette")
    s = c or record["scene"]
    p = s["performance"]
    n = s["fluid_particles"] if c else s["initial_state"]["fluid_particles"]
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
    return {"particles": n, "steps": steps, "loop_s": loops[basis], "loop_basis": basis, "saving_s": saving, "psps": n * steps / loops[basis],
            "psps_by_basis": {k: n * steps / v for k, v in loops.items()}, "stages": stages, "not_covered_s": uncovered, "peak_memory_mib": memory,
            "wall_map_bytes": (s.get("wall_map") or {}).get("bytes")}
