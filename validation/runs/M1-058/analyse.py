#!/usr/bin/env python3
"""Analysis of M1-058 by RULES.md: analyse.py DSPH_RAW_DIR M1_051_RAW_DIR M1_056_RAW_DIR -> summary.json, splash.png, history.png. LLM-built.
The same measures for DualSPHysics and for the stored frames of M1-051 and M1-056. No comparison with the measured flow."""
import csv, json, pathlib, re, sys
import numpy as np

here = pathlib.Path(__file__).parent
sys.path.insert(0, str(here))
from make_case import OMEGA, R, WALL, WIDTH, geometry
from vtkread import read

raw, ours, ours56 = (pathlib.Path(a) for a in (sys.argv + [""] * 3)[1:4])
LIMIT_ML, RIM = 1.0, OMEGA * R


def num(x, n=4):
    return None if x is None else float(f"{x:.{n}g}")


def dsph_frames(d):
    """(time, id, position, velocity) of the oil, axes of DualSPHysics: x, along the shaft, up"""
    t = {}
    for r in csv.reader((d / "run/RunPARTs.csv").read_text().splitlines(), delimiter=";"):
        if r and r[0].isdigit():
            t[int(r[0])] = float(r[1])
    for f in sorted((d / "vtk").glob("fluid_*.vtk")):
        a = read(f)
        yield t[int(f.stem.split("_")[1])], a["Idp"], a["points"].astype(float), a["Vel"].astype(float)


def our_frames(d):
    """our frames: id,x,y,z,speed with y up -> the same axes; the speed stands in the first velocity column"""
    for f in sorted(d.glob("frame_[0-9]*.csv")):
        head, *rows = f.read_text().splitlines()
        a = np.array([[float(v) for v in r.split(",")] for r in rows[1:]])
        yield float(head.split("=")[1]), a[:, 0].astype(int), a[:, [1, 3, 2]], np.stack([a[:, 4], 0 * a[:, 4], 0 * a[:, 4]], 1)


def shape(x, g):
    """distances: to the disk's surface (0 inside), depth inside disk, depth in tank wall, depth in housing wall; and: inside the tank's outline"""
    (ax, ay, az), ((x0, y0), (x1, y1)), ((wy0, wy1), (wz0, wz1)) = g["axis"], g["tank"], g["window"]
    dr, dy = np.hypot(x[:, 0] - ax, x[:, 2] - az) - R, np.abs(x[:, 1] - ay) - WIDTH / 2
    to_disk = np.hypot(np.maximum(dr, 0), np.maximum(dy, 0))
    in_disk = np.maximum(0, np.minimum(-dr, -dy))
    outside = np.minimum.reduce([x[:, 0] - x0, x1 - x[:, 0], x[:, 1] - y0, y1 - x[:, 1]])            # > 0 inside the outline, depth from the outer faces
    inner = np.minimum.reduce([x[:, 0] - x0 - WALL, x1 - WALL - x[:, 0], x[:, 1] - y0 - WALL, y1 - WALL - x[:, 1]])     # > 0 in the tank's room
    tunnel = np.minimum.reduce([x[:, 1] - wy0, wy1 - x[:, 1], x[:, 2] - wz0, wz1 - x[:, 2]])
    front = x[:, 0] < x0 + WALL
    in_tank_wall = np.maximum(0, np.minimum(outside, -inner))
    in_tank_wall = np.where(front & (tunnel > -np.inf), np.minimum(in_tank_wall, np.maximum(0, -tunnel)), in_tank_wall)
    in_housing = np.maximum(0, np.max(np.maximum(-x, x - np.array(g["size"])), 1))
    return to_disk, in_disk, in_tank_wall, in_housing, outside > 0


def measure(t, x, v, g, dp):
    vp = dp**3 * 1e6
    to_disk, in_disk, in_wall, in_house, tank = shape(x, g)
    u = np.linalg.norm(v, axis=1)
    up = (x[:, 2] > g["axis"][2]) & ~tank
    rim = (to_disk < 1.5 * dp) & (np.hypot(x[:, 0] - g["axis"][0], x[:, 2] - g["axis"][2]) > R) & (np.abs(x[:, 1] - g["axis"][1]) < WIDTH / 2)
    deep = {k: (d > 0.5 * dp) for k, d in (("disk", in_disk), ("tank_wall", in_wall), ("housing", in_house))}
    gauge = (x[:, 0] < 0.04).sum() * dp**3 / (0.04 * 0.104) * 1e3
    return dict(t_s=num(t), oil_particles=len(x), nearest_oil_spacings=num(to_disk.min() / dp, 3), nearest_oil_mm=num(to_disk.min() * 1e3), oil_within_1_spacing_mL=num((to_disk < dp).sum() * vp),
                above_axis_free_mL=num((up & (to_disk > 2 * dp)).sum() * vp), above_axis_at_disk_mL=num((up & (to_disk <= 2 * dp)).sum() * vp),
                highest_above_axis_mm=num((x[~tank, 2].max() - g["axis"][2]) * 1e3), fastest_m_s=num(u.max()), faster_than_rim_mL=num((u > RIM).sum() * vp),
                speed_at_rim_over_rim_speed=num(u[rim].mean() / RIM, 3) if rim.any() else None, oil_at_rim_mL=num(rim.sum() * vp),
                in_tank_mL=num(tank.sum() * vp), deeper_than_half_spacing_mL={k: num(m.sum() * vp) for k, m in deep.items()},
                deepest_in_wall_spacings=num(max(in_disk.max(), in_wall.max(), in_house.max()) / dp, 3), level_near_wall_mm=num(gauge))


class Window:
    """particles that cross the window's plane between two frames, each once"""
    def __init__(self, g, dp):
        self.g, self.dp, self.seen, self.leak, self.last, self.series = g, dp, set(), set(), None, []

    def frame(self, t, i, x):
        g, o = self.g, np.argsort(i)
        i, x = i[o], x[o]
        inside = shape(x, g)[4]
        if self.last is not None:
            i0, x0, in0 = self.last
            _, a, b = np.intersect1d(i0, i, assume_unique=True, return_indices=True)
            new = ~in0[a] & inside[b]
            p, q, ids = x0[a][new], x[b][new], i[b][new]
            plane, tol = g["tank"][0][0], self.dp
            (wy0, wy1), (wz0, wz1) = g["window"]
            front = (p[:, 0] < plane) & (q[:, 0] >= plane)
            s = np.where(front, (plane - p[:, 0]) / np.where(front, q[:, 0] - p[:, 0], 1), 0)
            c = p + s[:, None] * (q - p)
            ok = front & (c[:, 1] > wy0 - tol) & (c[:, 1] < wy1 + tol) & (c[:, 2] > wz0 - tol) & (c[:, 2] < wz1 + tol)
            self.seen.update(ids[ok].tolist())
            self.leak.update(ids[~ok].tolist())
        self.last = (i, x, inside)
        self.series.append([num(t), len(self.seen)])


class Origin:
    """Not in RULES.md, added after the runs: was the oil that arrived ever inside the disk, or ever faster than the rim, in any saved frame up to then?"""
    def __init__(self, g, n):
        self.g, self.deep, self.touch, self.fast = g, *(np.zeros(n, bool) for _ in range(3))
        self.window = {}

    def frame(self, i, x, v, new, dp):
        k, d = i - self.base(i), shape(x, self.g)[1]
        self.touch[k] |= d > 0
        self.deep[k] |= d > 0.5 * dp
        self.fast[k] |= np.linalg.norm(v, axis=1) > 1.1 * RIM
        for p in new:
            j = p - self.first
            self.window[p] = (self.touch[j], self.deep[j], self.fast[j])

    def base(self, i):
        self.first = getattr(self, "first", int(i.min()))
        return self.first

    def split(self, flags, vp):
        f = np.array(flags, bool).reshape(-1, 3)
        return dict(total_mL=num(len(f) * vp), never_deeper_than_half_spacing_in_disk_and_never_over_1_1_rim_speed_mL=num((~f[:, 1] & ~f[:, 2]).sum() * vp),
                    never_in_disk_at_all_and_never_over_1_1_rim_speed_mL=num((~f[:, 0] & ~f[:, 2]).sum() * vp), was_deeper_than_half_spacing_in_disk_mL=num(f[:, 1].sum() * vp), was_over_1_1_rim_speed_mL=num(f[:, 2].sum() * vp))


def verdict(last, counted, stopped=False, lost=0.0):
    thrown = counted >= LIMIT_ML or last["above_axis_free_mL"] >= LIMIT_ML
    d = last["deeper_than_half_spacing_mL"]
    return dict(thrown=bool(thrown), reaches_window=bool(counted >= LIMIT_ML), gap_at_disk=bool(last["nearest_oil_spacings"] > 1), oil_inside_walls=bool(sum(d.values()) >= LIMIT_ML),
                points_to=None if stopped is None else "cannot be told" if stopped or lost > 0.01 else "our scheme" if counted >= LIMIT_ML
                else "our scheme for the throwing, cannot be told for the window" if thrown else "setup or spacing")


def run_dsph(d):
    dp = float(re.search(r"_([\d.]+)mm$", d.name)[1]) / 1000
    g, vp = geometry(dp), dp**3 * 1e6
    w, frames, keep, o = Window(g, dp), [], {}, None
    for t, i, x, v in dsph_frames(d):
        before = set(w.seen)
        w.frame(t, i, x)
        o = o or Origin(g, len(i))
        o.frame(i, x, v, w.seen - before, dp)
        frames.append(measure(t, x, v, g, dp))
        keep[round(t, 4)] = (x, np.linalg.norm(v, axis=1))
    to_disk, _, _, _, tank = shape(x, g)
    free = (x[:, 2] > g["axis"][2]) & ~tank & (to_disk > 2 * dp)
    k = i[free] - o.first
    origin = dict(window=o.split(list(o.window.values()), vp), thrown_free_in_last_frame=o.split(np.stack([o.touch[k], o.deep[k], o.fast[k]], 1), vp))
    log = (d / "dsph.log").read_text()
    start = d / "start.json"
    g1 = lambda p: (m := re.search(p, log)) and m[1].replace(",", "")
    info = json.loads((d / "exit.json").read_text())
    parts = [r for r in csv.reader((d / "run/RunPARTs.csv").read_text().splitlines(), delimiter=";") if r]
    col = {k: n for n, k in enumerate(parts[0])}
    rows = [r for r in parts[1:] if r[0].isdigit()]
    out = {k: sum(int(r[col[c]].replace(",", "")) for r in rows) for k, c in (("position", "NpOutPos"), ("density", "NpOutRho"), ("speed", "NpOutMov"))}
    n0, last = frames[0]["oil_particles"], frames[-1]
    lost = (n0 - last["oil_particles"]) / n0
    asked = float(re.search(r'key="TimeMax" value="([\d.]+)"', next(d.glob("*_Def.xml")).read_text())[1])
    stopped = info["exit_code"] != 0 or last["t_s"] < asked - 1e-3
    counted = len(w.seen) * vp
    half = [f for f in frames if f["t_s"] >= 0.1]
    return keep, dict(start_state=json.loads(start.read_text()) if start.exists() and start.stat().st_size else None, version=g1(r"(DualSPHysics5 v[\d.]+)"), device=g1(r'Device default: \d+ +"([^"]+)"'), exit_code=info["exit_code"], stopped=bool(stopped), end_time_s=last["t_s"], steps=int(g1(r"Steps of simulation\.+: ([\d,]+)") or 0),
                      wall_time_s=info["wall_s"], oil_particles=n0, all_particles=int(rows[0][col["NpSim"]].replace(",", "")), sound_speed_m_s=num(float(g1(r"Cs0=([\d.]+)"))),
                      excluded_particles=n0 - last["oil_particles"], excluded_by=out, excluded_share=num(lost), excluded_mL=num((n0 - last["oil_particles"]) * vp),
                      through_window_mL=num(counted), through_window_particles=len(w.seen), first_through_window_s=next((q[0] for q in w.series if q[1]), None), in_tank_through_wall_mL=num(len(w.leak) * vp), in_tank_at_end_mL=last["in_tank_mL"],
                      origin_after_the_runs=origin,
                      level_fall_by_oil_in_tank_mm=num(last["in_tank_mL"] / ((g["size"][0] * g["size"][1] - 0.08 * 0.064) * 1e3)),
                      **verdict(last, counted, stopped, lost), from_full_speed=dict(nearest_oil_spacings=[num(min(f["nearest_oil_spacings"] for f in half), 3), num(max(f["nearest_oil_spacings"] for f in half), 3)],
                                                                         fastest_m_s=num(max(f["fastest_m_s"] for f in half))) if half else None,
                      window_series=[[a, num(n * vp)] for a, n in w.series], frames=frames)


def run_ours(name, ours, item, key):
    dp = float(re.search(r"_([\d.]+)mm$", name)[1]) / 1000
    g, vp, keep, frames = geometry(dp), dp**3 * 1e6, {}, []
    for t, _, x, v in our_frames(ours / "splash" / name):
        frames.append(measure(t, x, v, g, dp))
        keep[round(t, 4)] = (x, np.linalg.norm(v, axis=1))
    old = json.loads((here.parent / item / "summary.json").read_text())["splash"][key]
    rec = json.loads((ours / "splash" / f"{name}.json").read_text())["scene"]["circulation"]["series"]
    v = verdict(frames[-1], old["counted_at_window_mL"], None)
    v.pop("points_to")
    return keep, dict(revision=old["revision"], end_time_s=old["end_time_s"], stopped=old["stopped"], sound_speed_m_s=100.0, through_window_mL=old["counted_at_window_mL"], fastest_m_s=old["fastest_oil_m_s"], **v,
                      window_series=[[num(q[0]), num(q[1] * vp)] for q in rec], frames=frames)


if __name__ == "__main__":
    S, K = dict(note="LLM-built. Rules: RULES.md. No flow is compared with the measurement.", dualsphysics={}, ours_m1_051={}, ours_m1_056={}), {}
    for n in ("splash_mdbc_4mm", "splash_mdbc_2mm", "splash_dbc_4mm"):
        if (raw / n / "exit.json").exists():
            K[n], S["dualsphysics"][n] = run_dsph(raw / n)
    S["invalid_setup_errors"] = {}
    for n, why in (("a_splash_mdbc_4mm", "middle layer of the tank wall looked into the empty tank; holes in the disk"), ("b_splash_mdbc_4mm", "holes in the disk; stopped by us"),
                   ("b_splash_mdbc_2mm", "holes in the disk; stopped by us")):
        if (raw.parent / "invalid" / n / "exit.json").exists():
            r = run_dsph(raw.parent / "invalid" / n)[1]
            S["invalid_setup_errors"][n] = dict(error=why, **{k: r[k] for k in ("end_time_s", "wall_time_s", "excluded_particles", "through_window_mL")}, deeper_than_half_spacing_mL=r["frames"][-1]["deeper_than_half_spacing_mL"],
                                                fastest_m_s=num(max(f["fastest_m_s"] for f in r["frames"])))
    for n in ("opt_4mm", "opt_2mm", "default_4mm", "default_tensile_floor_4mm"):
        K[n], S["ours_m1_051"][n] = run_ours(n, ours, "M1-051", n)
    for n in ("new_4mm", "new_2mm"):
        K[n], S["ours_m1_056"][n] = run_ours(n, ours56, "M1-056", n)
    q = S["dualsphysics"]
    S["answer"] = dict(by_2mm=q.get("splash_mdbc_2mm", {}).get("points_to"), by_4mm=q.get("splash_mdbc_4mm", {}).get("points_to"), by_4mm_dynamic_boundary=q.get("splash_dbc_4mm", {}).get("points_to"))
    def at(series, t):
        return next(v for u, v in reversed(series) if u <= t + 1e-4)
    t = min(q["splash_mdbc_2mm"]["end_time_s"], 0.3)
    S["window_at_same_time_2mm_mL"] = dict(t_s=t, dualsphysics=at(q["splash_mdbc_2mm"]["window_series"], t), ours_m1_056=at(S["ours_m1_056"]["new_2mm"]["window_series"], t), ours_m1_051=at(S["ours_m1_051"]["opt_2mm"]["window_series"], t))
    S["sum_of_run_times_h"] = num(sum(r["wall_time_s"] for r in [*q.values(), *S["invalid_setup_errors"].values()]) / 3600, 3)
    (here / "summary.json").write_text(json.dumps(S, indent=1) + "\n")
    import plots
    plots.draw(S, K, here)
