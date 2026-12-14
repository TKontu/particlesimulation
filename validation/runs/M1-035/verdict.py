#!/usr/bin/env python3
"""From the run records of M1-035 to flow, steadiness, uncertainties and one of three words, by validation/runs/M1-050/RULES.md.
LLM-built (R25/A43), not expert-reviewed. Python standard library only.

usage: python3 -I verdict.py RECORD.json [RECORD.json ...] [--out RESULT.json]

Give every record of M1-035 at once, one per case (of a continued run only the last record). The program tells the cases apart by
their geometry, not by file name. The rules decide; what they leave open is listed as an assumption in every output."""
import argparse, json, math, pathlib, sys

MEASURED, U_EXP, U_EXP_BESIDE = 177.5, 14.2, 9.9          # mL/s, RULES "Uncertainties"
WINDOW, LATER = (1.0, 3.0), (3.0, 5.0)                     # s, RULES "Start-up and steady window"
BLOCKS, T_FACTOR = 8, 2.36
FLOW_DRIFT, LEVEL_DRIFT = 14.0, 0.5                        # mL/s, mm
INSIDE_SHARE = 0.01                                        # of the liquid counted at the window
REFILL, REFILL_FROM = 192.0, 1.0                           # mL, s: the test without return
SWITCH = 0.30                                              # Q(3) against Q(2): tests move to 2 mm
HOUSING_AT = 2                                             # mm: the solver refuses the other housing at 3 mm (RULES "Changes")
DROP = (2.0, 4.0)                                          # mm: range of the level test
EPS = 1e-9                                                 # round-off only: a value on a limit is inside it
AGREES, NOT, OPEN = "agrees", "does not agree", "cannot be told"
LAYER = ("Two or three spacings this close do not prove an order. The oil layer on the disk is about 1.3 mm by the paper's own formula, "
         "so it is at most one particle thick at both spacings.")
TESTS = {"tank": ("width 60", "width 84", "length 60", "length 90"), "level": ("level",), "fall": ("no return",), "housing": ("housing",)}
# What the rules leave open, and the reading used here. Printed with every result; proposals in NOTES.md.
ASSUMPTIONS = {
    "count between rows": "the count at a block edge is interpolated linearly between two rows of the series (one row every readback)",
    "level": "the mean level of a half is the plain mean of the near_wall rows in it",
    "housing": "a particle has left the housing when it is beyond the outer edge of the wall particles (max_escaped); liquid inside the housing walls has a limit of its own, see 'inside'",
    "ledger": "a doubled particle id, or a count in the ledger that differs from the last row of the series, also counts as a ledger that does not close",
    "holes": "a series with a gap longer than 1.5 readback intervals does not count",
    "inside": "the tank with its walls and the housing walls may each hold 1 %; a record without the housing walls does not count; the 1 % is taken of the liquid counted in the window used for the flow; a run that gives no flow is held against all it counted; liquid inside the disk is reported, not limited",
    "window choice": "a run that is steady over 1-3 s is judged there even if it goes on to 5 s",
    "revision": "runs or resumes with different code revisions are named, not refused",
    "U_exp": "14.2 mL/s as printed in the rules (the root sum of squares is 14.24)",
    "30 %": "|Q(3) - Q(2)| / Q(2)",
    "3 mm missing": "U_num comes from 2 and 1.5 mm alone; the assumption tests run at 2 mm",
    "combined U_stat": "root sum of squares of the two runs, over Q(base); the floor applies to each changed run, then the largest d of an assumption is used",
    "no return": "Q = 192 mL over the time they need after t = 1 s; that time is cut into 8 equal blocks for U_stat; the steady test does not apply, the level falls on purpose",
    "level test": "drop = near_wall level at t = 0 minus its mean in the steady window of the base run, at least 2 and at most 4 mm; the test must match it to 0.1 mm",
    "flow of zero": "Q(1.5) = 0 gives U_in = 0 without tests; a base flow of zero at the spacing of a test leaves d undefined, so U_in is unknown",
}


class Bad(Exception):
    """A record that cannot be judged; the text says why."""


def get(d, path):
    for k in path.split("."):
        if not isinstance(d, dict) or d.get(k) is None:
            raise Bad(f"field {path} is missing")
        d = d[k]
    return d


def at(t, y, x):
    """y at time x, linear between rows."""
    k = next((i for i, v in enumerate(t) if v >= x - EPS), None)
    if k is None:
        raise Bad(f"the series ends before {x:g} s")
    if k == 0 or abs(t[k] - x) <= EPS:
        return y[k]
    return y[k - 1] + (y[k] - y[k - 1]) * (x - t[k - 1]) / (t[k] - t[k - 1])


def flow(t, ml, a, b):
    """Mean flow and U_stat from 8 equal blocks between a and b."""
    edge = [at(t, ml, a + (b - a) * i / BLOCKS) for i in range(BLOCKS + 1)]
    q = [(v - u) * BLOCKS / (b - a) for u, v in zip(edge, edge[1:])]
    mean = sum(q) / BLOCKS
    return mean, T_FACTOR * math.sqrt(sum((v - mean) ** 2 for v in q) / (BLOCKS - 1)) / math.sqrt(BLOCKS)


def steady(t, ml, level_t, level, a, b):
    m = (a + b) / 2
    means = []
    for lo, hi in ((a, m), (m, b)):
        rows = [v for s, v in zip(level_t, level) if lo - EPS <= s < hi - EPS]
        if not rows:
            raise Bad(f"no level between {lo:g} and {hi:g} s")
        means.append(sum(rows) / len(rows))
    dq = abs((at(t, ml, b) - at(t, ml, m)) / (b - m) - (at(t, ml, m) - at(t, ml, a)) / (m - a))
    dl = abs(means[1] - means[0])
    return dict(window_s=[a, b], flow_drift_mL_s=dq, level_drift_mm=dl, steady=dq <= FLOW_DRIFT + EPS and dl <= LEVEL_DRIFT + EPS)


def removed_and_collected(c, case, t, window=None, why="see the reasons"):
    """Removed beside collected oil (M1-084/RULES.md): the whole run and, if there is one, the steady window."""
    x = c.get("excluded_oil")
    if not isinstance(x, dict) or not x.get("series"):
        return dict(whole_run=None, steady_window=None, steady_window_note="the record has no removed oil")
    kg, rows = get(case, "density_kg_m3") * get(case, "spacing_m") ** 3, get(c, "series")
    xt, xn, n = [r[0] for r in x["series"]], [r[1] for r in x["series"]], [r[1] for r in rows]

    def part(a, b):
        removed, collected = ((at(u, y, b) - at(u, y, a)) * kg for u, y in ((xt, xn), (t, n)))
        rate = lambda m: m / (b - a) if b > a else None
        out = dict(from_s=a, to_s=b, removed_kg=removed, collected_kg=collected, removed_kg_s=rate(removed), collected_kg_s=rate(collected), removed_over_collected=removed / collected if collected > 0 else None)
        return out if collected > 0 else out | dict(removed_over_collected_note="not defined: nothing was collected")
    return dict(whole_run=part(t[0], t[-1]), steady_window=part(*window) if window else None) | ({} if window else dict(steady_window_note=f"no steady window: {why}"))


def geometry(case):
    """The numbers of the rules, in mm, from the case in the record."""
    bodies = get(case, "bodies")
    disk = [b["shape"]["cylinder"] | {"w": b.get("omega_rad_s") or 0, "ramp": b.get("ramp_s")} for b in bodies if "cylinder" in b["shape"]]
    win, h = get(case, "circulation.window"), get(case, "housing.size_m")
    tank = [b["shape"]["box"] for b in bodies if "box" in b["shape"] and b["label"] == win["body"]]
    if len(bodies) != 2 or len(disk) != 1 or len(tank) != 1:
        raise Bad("the case is not one disk and one tank")
    (d,), (k,), c = disk, tank, win["centre_m"]
    if win["axis_u"] != [0, 1, 0] or win["normal"] != [1, 0, 0]:
        raise Bad("the window is not upright in the near face of the tank")
    ax, ay, az = d["centre_m"]
    g = {"disk radius": d["radius_m"], "disk thickness": d["length_m"], "window plane from axis": c[0] - ax, "window bottom above axis": c[1] - win["half_extents_m"][0] - ay,
         "window top above axis": c[1] + win["half_extents_m"][0] - ay, "window width": 2 * win["half_extents_m"][1], "window off centre": c[2] - h[2] / 2, "disk off centre": az - h[2] / 2,
         "tank off centre": k["centre_m"][2] - h[2] / 2, "tank off floor": k["centre_m"][1] - k["size_m"][1] / 2, "tank below ceiling": h[1] - k["size_m"][1],
         "axis height": ay, "axis from near wall": ax, "level below axis": ay - get(case, "fill_height_m"),
         "tank width": k["size_m"][2], "tank length": k["size_m"][0], "housing length": h[0], "housing height": h[1], "housing depth": h[2]}
    g = {n: v * 1e3 for n, v in g.items()}
    g |= {"speed [rad/s]": d["w"], "ramp [s]": d["ramp"], "density": get(case, "density_kg_m3"), "viscosity [mm2/s]": get(case, "wcsph.viscosity_pa_s") / get(case, "density_kg_m3") * 1e6}
    return g, case["circulation"].get("return") is not None


FIXED = {"disk radius": 80.5, "disk thickness": 25, "window plane from axis": 130, "window bottom above axis": 20, "window top above axis": 115, "window width": 40, "window off centre": 0,
         "disk off centre": 0, "tank off centre": 0, "tank off floor": 0, "tank below ceiling": 0, "speed [rad/s]": 1000 * math.pi / 30, "ramp [s]": 0.1, "density": 885, "viscosity [mm2/s]": 117}
BASE = {"tank width": 64, "tank length": 80, "housing length": 394, "housing height": 266, "housing depth": 104, "level below axis": 60.4}


def role(case):
    """Which case of the rules this is: 'base', one of the tests, or Bad."""
    g, ret = geometry(case)
    off = [f"{n} {g[n]:g} instead of {v:g}" for n, v in FIXED.items() if abs(g[n] - v) > 1e-3]
    off += [f"{n} {g[n]:g}, more than 2 mm from {v}" for n, v in (("axis height", 138), ("axis from near wall", 135)) if abs(g[n] - v) > 2 + 1e-6]
    if off:
        raise Bad("not the operating point of the rules: " + "; ".join(off))
    diff = {n: g[n] for n, v in BASE.items() if abs(g[n] - v) > 1e-3}
    near = lambda want: diff.keys() == want.keys() and all(abs(diff[n] - v) < 1e-3 for n, v in want.items())
    if not ret:
        if not diff:
            return "no return", g
    elif not diff:
        return "base", g
    elif diff.keys() == {"level below axis"}:
        return "level", g
    elif near({"tank width": 60, "housing length": 400, "housing height": 260, "housing depth": 93}):
        return "housing", g
    else:
        for n, v in (("tank width", 60), ("tank width", 84), ("tank length", 60), ("tank length", 90)):
            if near({n: v}):
                return f"{n.split()[1]} {v}", g
    raise Bad("no case of the rules: " + "; ".join([f"{n} {v:g}" for n, v in diff.items()] + ([] if ret else ["no return"])))


# Settings that may differ between spacings: they name size, length or sampling, not the scheme.
FREE = {"end_time_s", "max_neighbours", "neighbour_pool_entries", "guard_interval_steps", "sample_depth_fractions"}


def alike(a, b, exact):
    """Settings in which two cases differ though the rules want them equal."""
    def part(c):
        w = {k: v for k, v in c["wcsph"].items() if k not in FREE}
        w |= {k: c.get(k) for k in ("sound_speed_m_s", "density_kg_m3", "clearance_spacings")} | {"readback_interval_steps": c["circulation"].get("readback_interval_steps")}
        r = c["circulation"].get("return")
        if r and b["circulation"].get("return") and a["circulation"].get("return"):
            w |= {f"return.{k}": r.get(k) for k in ("averaging_s", "max_flow_m3_s")}
        if exact:
            w |= {"bodies": c["bodies"], "housing": c["housing"], "fill_height_m": c["fill_height_m"], "circulation": c["circulation"]}
        return w
    x, y = part(a), part(b)
    return sorted(k for k in x.keys() | y.keys() if x.get(k) != y.get(k))


def gates(s, c, rows):
    """RULES "When a run counts": the reasons why it does not."""
    l, why = get(c, "ledger"), []
    if c.get("stopped"):
        why.append(f"the run stopped: {c['stopped']}")
    elif get(s, "steps_done") != get(s, "steps"):
        why.append(f"the run did {s['steps_done']} of {s['steps']} steps")
    if not (get(c, "ledger_closes_every_step") is True and get(l, "max_abs_residual") == 0 and get(l, "steps_not_closing") == 0 and get(l, "steps_checked") == s["steps_done"]):
        why.append("the particle ledger does not close on every step")
    if get(c, "ids_unique") is not True:
        why.append("a particle id occurs twice")
    if not c.get("stopped") and get(l, "drained") != rows[-1][1]:
        why.append("the count of the ledger is not that of the series")
    if get(l, "max_escaped") > 0:
        why.append(f"{l['max_escaped']} particles left the housing")
    if get(l, "emit_deficit") > 0:
        why.append(f"the pool was empty: {l['emit_deficit']} particles could not be returned")
    return why


def housing_walls(s):
    """Liquid inside the housing walls at the end, or None when the record does not say."""
    w = s.get("fluid_inside_housing_walls_end")
    n = w.get("inside") if isinstance(w, dict) else None
    return w if type(n) is int and n >= 0 else None


def too_much_inside(parts, counted, of):
    """The places that hold more than 1 % of the liquid counted."""
    return [f"{n} particles inside {place} at the end, more than 1 % of the {of}" for place, n in parts.items() if n > INSIDE_SHARE * counted + EPS]


def judge(rec, name):
    """One record: what it is, whether it counts, its flow."""
    out = dict(record=name, role=None, spacing_mm=None, status="does not count", reasons=[], notes=[])
    try:
        if rec.get("made_up"):
            out["made_up"] = rec["made_up"]
        case, s = get(rec, "case"), get(rec, "scene")
        dp = out["spacing_mm"] = round(get(case, "spacing_m") * 1e3, 6)
        c = get(s, "circulation")
        rows, levels, vp = get(c, "series"), get(c, "levels"), dp ** 3 * 1e-3          # mL per particle
        if len(rows) < 2 or len(levels) != len(rows):
            raise Bad("the series is empty or has no level for every row")
        numbers = [v for r in rows for v in r] + [r[0] for r in levels] + [v for r in levels for v in r[1]]
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in numbers):
            raise Bad("the series holds a value that is not a number")
        t, ml = [r[0] for r in rows], [r[1] * vp for r in rows]
        l, dt = get(c, "ledger"), get(s, "dt_s")
        out["seen"] = dict(end_s=t[-1], crossed_the_window_particles=rows[-1][1], fastest_oil_m_s=s.get("max_speed_m_s"), speed_limit_m_s=s.get("guard_speed_m_s"),
                           code_revision=rec.get("code_revision"), precision=case["wcsph"].get("precision"),
                           resumes=[dict(at_s=r.get("time_s"), end_before_s=r.get("end_time_before_s"), end_s=r.get("end_time_s")) for r in s.get("resumes") or []])
        revs = {rec.get("code_revision")} | {(r.get(k) or {}).get("code_revision") for r in s.get("resumes") or [] for k in ("stopped", "resumed")}
        if len(revs) > 1 or any(str(r).endswith("-dirty") for r in revs):
            out["notes"].append("code revisions: " + ", ".join(sorted(map(str, revs))))
        if (s.get("saved_states") or {}).get("errors"):
            out["notes"].append(f"{len(s['saved_states']['errors'])} states could not be saved")
        if (s.get("acceptance") or {}).get("pass") is False:
            out["notes"].append("the solver's own checks failed (scene.acceptance); the rules judge by their own list")
        out["removed_and_collected"] = removed_and_collected(c, case, t)
        why = out["reasons"]
        why += gates(s, c, rows)
        # Liquid inside the tank, its walls and its hollow: every particle inside the outline of the box.
        ends = {b["label"]: b["inside"] for b in get(s, "fluid_inside_bodies_end")}
        tank = case["circulation"]["window"]["body"]
        if tank not in ends:
            raise Bad("the liquid inside the tank is missing")
        out["seen"]["inside_at_end_particles"] = ends
        parts, walls = {"the tank or its walls": ends[tank]}, housing_walls(s)
        out["seen"]["inside_housing_walls_at_end"] = walls
        if walls is None:
            why.append("the record does not say how much liquid is inside the housing walls")
        else:
            parts["the housing walls"] = walls["inside"]
        why += too_much_inside(parts, rows[-1][1], f"{rows[-1][1]:g} counted")
        if any(b <= a for a, b in zip(t, t[1:])) or any(b < a for a, b in zip(ml, ml[1:])):
            why.append("time or count runs backwards in the series")
        if t[0] > EPS or max(b - a for a, b in zip(t, t[1:])) > 1.5 * get(case, "circulation.readback_interval_steps") * dt:
            why.append("the series has a hole")
        try:
            out["role"], g = role(case)
        except Bad as e:
            why.append(str(e))
        fall = out["role"] == "no return"
        if not fall and t[-1] < WINDOW[1] - 1e-6:
            why.append(f"it ends at {t[-1]:.4g} s, before the window of {WINDOW[0]:g} to {WINDOW[1]:g} s is over")
        if dp not in (3, 2, 1.5):
            why.append(f"{dp:g} mm is not a spacing of the rules")
        if why:
            return out
        k = [x["name"] for x in get(case, "circulation.gauges")].index("near_wall")
        lt, lev = [r[0] for r in levels], [r[1][k] * 1e3 for r in levels]
        if fall:
            goal = at(t, ml, REFILL_FROM) + REFILL
            i = next((i for i, v in enumerate(ml) if v >= goal - EPS), None)
            if i is None:
                why.append(f"{REFILL:g} mL have not crossed by {t[-1]:.4g} s: go on to a later end")
                return out
            end = t[i] if ml[i] <= goal + EPS else t[i - 1] + (t[i] - t[i - 1]) * (goal - ml[i - 1]) / (ml[i] - ml[i - 1])
            a, b = REFILL_FROM, end
            out["removed_and_collected"] = removed_and_collected(c, case, t, why="without return the level falls on purpose")
        else:
            tried = [steady(t, ml, lt, lev, *WINDOW)]
            if not tried[0]["steady"] and t[-1] >= LATER[1] - 1e-6:
                tried.append(steady(t, ml, lt, lev, *LATER))
            out["steadiness"] = tried
            if not tried[-1]["steady"]:
                out["status"] = "not steady"
                why.append("not steady over 3-5 s either" if len(tried) == 2 else "not steady over 1-3 s: go on once to 5 s")
                return out
            a, b = tried[-1]["window_s"]
            out["removed_and_collected"] = removed_and_collected(c, case, t, (a, b))
            out["near_wall_drop_mm"] = lev[0] - sum(r := [v for s_, v in zip(lt, lev) if a - EPS <= s_ < b - EPS]) / len(r)
        crossed = (at(t, ml, b) - at(t, ml, a)) / vp
        why += too_much_inside(parts, crossed, f"{crossed:.0f} counted from {a:g} to {b:.4g} s")
        if why:
            return out
        q, u = flow(t, ml, a, b)
        out |= dict(status="counts", window_s=[a, b], Q_mL_s=q, U_stat_mL_s=u, level_below_axis_mm=g["level below axis"])
        if out["role"] == "base":
            out["E_mL_s"] = q - MEASURED
    except (Bad, KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError) as e:
        out["status"] = "does not count"
        out["reasons"].append(str(e) if isinstance(e, Bad) else f"the record cannot be read ({type(e).__name__}: {e})")
    return out


def numerical(q3, q2, q15):
    """U_num and how it was found (RULES "Two spacings")."""
    u = 3 * abs(q15 - q2)
    if q3 is None:
        return u, "3 x |Q(1.5) - Q(2)|; no 3 mm run to see the trend"
    a, b = q2 - q3, q15 - q2
    if a * b >= -EPS and abs(b) / 0.5 <= abs(a) / 1.0 + EPS:
        return u, "3 x |Q(1.5) - Q(2)|"
    return max(u, max(q3, q2, q15) - min(q3, q2, q15)), "the spacings are not in order: the larger of 3 x |Q(1.5) - Q(2)| and the full range"


def assumptions(runs, cases, base):
    """U_in / Q(1.5), the spacing of the tests, one line per assumption, and what is missing."""
    if base[1.5]["Q_mL_s"] <= 0:
        return 0.0, None, {}, []
    b3, q2 = base.get(3), base[2]["Q_mL_s"]
    tests_at = 3 if b3 and abs(b3["Q_mL_s"] - q2) <= SWITCH * q2 + EPS else 2
    parts, missing, total = {}, [], 0.0
    for name, tests in TESTS.items():
        dp = HOUSING_AT if name == "housing" else tests_at
        ref, ds = base[dp], []
        if ref["Q_mL_s"] <= 0:
            missing.append(f"the flow of the base run at {dp} mm is zero: the relative change of '{name}' is not defined")
            continue
        for test in tests:
            r = runs.get((test, dp))
            why = None
            if r is None:
                why = "is missing"
            elif r["status"] != "counts":
                why = f"{r['status']}: " + "; ".join(r["reasons"])
            elif diff := alike(cases[test, dp], cases["base", dp], False):
                why = "differs from the base run in " + ", ".join(diff)
            elif test != "level" and (moved := [n for n in ("axis height", "axis from near wall") if abs(geometry(cases[test, dp])[0][n] - geometry(cases["base", dp])[0][n]) > 1e-3]):
                why = "has another " + " and ".join(moved) + " than the base run"
            elif test == "level":
                want = min(max(ref["near_wall_drop_mm"], DROP[0]), DROP[1])
                has = ref["level_below_axis_mm"] - r["level_below_axis_mm"]
                if abs(want - has) > 0.1 + 1e-6:
                    why = f"has its level {has:.2f} mm higher, the rules ask for {want:.2f} mm"
            if why:
                missing.append(f"test '{test}' at {dp} mm {why}")
                continue
            floor = math.hypot(r["U_stat_mL_s"], ref["U_stat_mL_s"]) / ref["Q_mL_s"]
            ds.append(max(abs(r["Q_mL_s"] - ref["Q_mL_s"]) / ref["Q_mL_s"], floor))
        if len(ds) == len(tests):
            parts[name] = max(ds)
            total += parts[name] ** 2
    return (None if missing else math.sqrt(total)), tests_at, parts, missing


def word(e, u_sim):
    if abs(e) <= U_EXP + EPS and u_sim <= U_EXP + EPS:
        return AGREES
    return NOT if abs(e) > U_EXP + u_sim + EPS else OPEN


def combine(records):
    """[(name, record)] -> the whole result."""
    judged = [judge(r, n) for n, r in records]
    runs, cases, reasons = {}, {}, []
    for j, (_, rec) in zip(judged, records):
        if j["role"] is None or j["spacing_mm"] not in (3, 2, 1.5):
            continue
        key = (j["role"], j["spacing_mm"])
        if key in runs:
            reasons.append(f"two records of the case '{key[0]}' at {key[1]:g} mm ({runs[key]['record']}, {j['record']}): no run may be dropped, the planner decides which one counts")
            continue
        runs[key], cases[key] = j, rec["case"]
    made_up = [j for j in judged if j.get("made_up")]
    if made_up and len(made_up) != len(judged):
        reasons.append("made-up records are mixed with records of real runs")
    base = {dp: runs["base", dp] for dp in (3, 2, 1.5) if ("base", dp) in runs and runs["base", dp]["status"] == "counts"}
    for dp in (2, 1.5):
        if dp not in base:
            r = runs.get(("base", dp))
            reasons.append(f"the {dp:g} mm run " + (f"{r['status']}: " + "; ".join(r["reasons"]) if r else "is missing"))
    ref = next((dp for dp in (1.5, 2) if dp in base), None)
    for dp in base:
        if ref and dp != ref and (diff := alike(cases["base", dp], cases["base", ref], True)):
            reasons.append(f"the {dp:g} and {ref:g} mm runs differ in " + ", ".join(diff))
    out = dict(note="LLM-built, by validation/runs/M1-050/RULES.md" + (". MADE-UP RECORDS: no simulation behind these numbers" if made_up else ""),
               measured_mL_s=MEASURED, U_exp_mL_s=U_EXP, reported_beside_mL_s=U_EXP_BESIDE, runs=judged)
    if 2 in base and 1.5 in base and not reasons:
        q = {dp: r["Q_mL_s"] for dp, r in base.items()}
        u_num, how = numerical(q.get(3), q[2], q[1.5])
        rel, dp, parts, missing = assumptions(runs, cases, base)
        out["uncertainty"] = u = dict(U_stat_mL_s=base[1.5]["U_stat_mL_s"], U_num_mL_s=u_num, U_num_from=how, assumption_tests_at_mm=dp, d=parts)
        reasons += missing
        if rel is not None:
            u["U_in_mL_s"] = q[1.5] * rel
            u["U_sim_mL_s"] = math.sqrt(u["U_stat_mL_s"] ** 2 + u_num ** 2 + u["U_in_mL_s"] ** 2)
    if reasons:
        out["verdict"] = OPEN
    else:
        e, u_sim = base[1.5]["E_mL_s"], out["uncertainty"]["U_sim_mL_s"]
        out["verdict"] = word(e, u_sim)
        reasons.append(f"|E| = {abs(e):.1f}, U_exp = {U_EXP}, U_sim = {u_sim:.1f} mL/s")
    out |= dict(reasons=reasons, always_said=LAYER, assumptions=ASSUMPTIONS)
    return out


def show_removed(o):
    if not o["whole_run"]:
        return ["  removed oil: not in the record"]
    p = []
    for name, w in (("whole run", o["whole_run"]), ("steady window", o["steady_window"])):
        if w:
            ratio, per_s = w["removed_over_collected"], lambda v: "no rate" if v is None else f"{v:.4g} kg/s"
            p.append(f"  {name} {w['from_s']:g}-{w['to_s']:.4g} s: removed {w['removed_kg']:.4g} kg ({per_s(w['removed_kg_s'])}), collected {w['collected_kg']:.4g} kg ({per_s(w['collected_kg_s'])}), "
                     + ("ratio not defined: nothing was collected" if ratio is None else f"removed / collected {ratio:.4g}"))
        else:
            p.append(f"  {o['steady_window_note']}")
    return p


def show(r):
    p = [r["note"], ""]
    for j in r["runs"]:
        p.append(f"{j['record']}: {j['role'] or 'unknown case'}" + (f", {j['spacing_mm']:g} mm" if j["spacing_mm"] else "") + f": {j['status'].upper()}")
        p += [f"  - {w}" for w in j["reasons"]] + [f"  note: {w}" for w in j["notes"]]
        for s in j.get("steadiness", []):
            p.append(f"  {s['window_s'][0]:g}-{s['window_s'][1]:g} s: flow drifts {s['flow_drift_mL_s']:.2f} mL/s (limit 14), level {s['level_drift_mm']:.3f} mm (limit 0.5)")
        if s := j.get("seen"):
            p.append(f"  seen: end {s['end_s']:.4g} s, {s['crossed_the_window_particles']:g} particles crossed the window, fastest oil {s['fastest_oil_m_s'] or math.nan:.2f} of {s['speed_limit_m_s'] or math.nan:g} m/s, "
                     f"inside at the end {s.get('inside_at_end_particles')}, resumed at {[x['at_s'] for x in s['resumes']] or 'never'}")
            if "inside_housing_walls_at_end" in s:
                w = s["inside_housing_walls_at_end"]
                p.append("  inside the housing walls at the end: " + (f"{w['inside']} particles, {w.get('deeper_than_spacing')} deeper than one spacing, deepest {(w.get('max_depth_m') or 0) * 1e3:.2f} mm"
                                                                      if w else "not in the record"))
        if o := j.get("removed_and_collected"):
            p += show_removed(o)
        if j["status"] == "counts":
            p.append(f"  Q = {j['Q_mL_s']:.2f}, U_stat = {j['U_stat_mL_s']:.2f}" + (f", E = {j['E_mL_s']:+.2f}" if "E_mL_s" in j else "") + f" mL/s over {j['window_s'][0]:g}-{j['window_s'][1]:.4g} s")
        if j["status"] == "counts" and j["role"] == "base":
            p.append(f"  near_wall_drop_mm = {j['near_wall_drop_mm']:.3f} (for make_cases.py --level-drop)")
    if u := r.get("uncertainty"):
        p += ["", "uncertainties of the 1.5 mm run [mL/s]: " + ", ".join(f"{k[:-5]} {v:.2f}" for k, v in u.items() if k.endswith("_mL_s")), f"  U_num: {u['U_num_from']}",
              "  assumption tests: " + (f"at {u['assumption_tests_at_mm']} mm (housing at {HOUSING_AT} mm), d = " + (", ".join(f"{k} {v:.3f}" for k, v in u["d"].items()) or "none")
                                         if u["assumption_tests_at_mm"] else "not needed, Q(1.5) = 0")]
    p += ["", f"VERDICT: {r['verdict']}"] + [f"  - {w}" for w in r["reasons"]]
    p += [f"  {r['always_said']}", "", "Assumptions made where the rules are open:"] + [f"  - {k}: {v}" for k, v in r["assumptions"].items()]
    return "\n".join(p)


def main(argv=None):
    a = argparse.ArgumentParser(description="Verdict of M1-035 by the rules of M1-050.")
    a.add_argument("records", nargs="+")
    a.add_argument("--out")
    a = a.parse_args(argv)
    records = []
    for p in map(pathlib.Path, a.records):
        try:
            rec = json.loads(p.read_text())
            if not isinstance(rec, dict):
                raise ValueError("not a run record")
        except (OSError, ValueError) as e:
            sys.exit(f"{p.name} cannot be read: {e.__class__.__name__}. A run that was killed has no record; resume it from its newest state.")
        records.append((p.name, rec))
    r = combine(records)
    if a.out:
        pathlib.Path(a.out).write_text(json.dumps(r, indent=1) + "\n")
    print(show(r))


if __name__ == "__main__":
    main()
