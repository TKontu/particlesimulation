#!/usr/bin/env python3
"""Upper bounds on the gain of each M1-115 step, and the hours behind an exit target for FZG (R26/A56, LLM-built, not expert-reviewed).

usage: python3 step_bounds.py R26_FOLDER        (numpy, scipy, numba, matplotlib; no GPU)
Reads two saved states and nine frames of base_2mm (read only, SHA-256 checked, one state at a time) and committed records.
Writes summary.json and slice_3s.png beside itself. Method and limits: NOTES.md."""
import hashlib, importlib.util, io, json, math, pathlib, sys

import numba
import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[3]
RUN = "M1-035-out"
INPUTS = {                                                          # file: SHA-256. A changed file is refused.
    "base_2mm.state_0000432706.bin": "1045025430940fff7170913c59fd0ec67701932ccab95a6a9030e48bfb016b55",
    "base_2mm.state_0000439999.bin": "d003dc9194e174e4f708683b40df479da46f65c2f9f020ffdba92bf3918b789a",
    "base_2mm.json": "4811e00290cc7e3aed5d0351eef9067f075fa62a2d71ea46bb148cbf51d2bb93",
    "look_base_2mm/frame_0.csv": "c4ddd12f600bb1ff6e8d3f30dd40c1524cdfd1d951d24d5aa37fe68fb93543d5",
    "look_base_2mm/frame_1.csv": "58bff7a4f91811ee18b32834efb210238b732d4039d6c0eafbaf7247c44bf799",
    "look_base_2mm/frame_2.csv": "ceff612e8bb2f27c685cf3a36cf2c64f70caefc6418ccd5ea2d4619fc71ef4f5",
    "look_base_2mm/frame_3.csv": "88d45f32b75adf165d7b0d0e6e9e82b5d381f399f2a48091e5828bc559391caa",
    "look_base_2mm/frame_4.csv": "860040d87bf3c59a3df0cfb03bf584fad4e4af95cf3c9f1a0764afdadf64e816",
    "step2_base_2mm/frame_1.csv": "0483df39afa6dacdae049570750f13a3d64b76d18f5fb5af00f38559f93e534b",
    "step2_base_2mm/frame_2.csv": "be69117f470759c02170d5072af8563fde4f7a048d14408a888fa0dac7a3943d",
    "step2_base_2mm/frame_3.csv": "b1d351f34374f4c4c23bd681d00730aa863c790b6a0ced0d37d492404b08020e",
    "step2_base_2mm/frame_4.csv": "30d7ac1271dcec2d2616facea2c07cafddd042c043eb716670176964ce34f336"}
FRAMES = {0.0: "look_base_2mm/frame_0.csv", 0.075: "look_base_2mm/frame_1.csv", 0.15: "look_base_2mm/frame_2.csv", 0.225: "look_base_2mm/frame_3.csv", 0.3: "look_base_2mm/frame_4.csv",
          0.75: "step2_base_2mm/frame_1.csv", 1.5: "step2_base_2mm/frame_2.csv", 2.25: "step2_base_2mm/frame_3.csv", 3.0: "step2_base_2mm/frame_4.csv"}
LATE, BEFORE = "base_2mm.state_0000439999.bin", "base_2mm.state_0000432706.bin"
SKINS = [0.05, 0.1, 0.2, 0.3, 0.4, 0.5]                              # in spacings; the radius today is 3 spacings (2h, h = 1.5 spacings)
EXEMPT = [0.0, 1e-4, 1e-3, 1e-2]                                     # share of the particles the displacement rule may leave out
FIELDS = {"rates": 13, "density rate after the kick": 13, "sums": 7, "shift projection": 1, "guard": 1}     # numbers read per map node (kernels/wall_map.cu)
SLOTS = 344068
KEPT = 1.05                                                          # M1-115 Acceptance 4: a step is kept from this gain on


class Refused(Exception):
    pass


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


reorder = load("reorder_state", HERE.parent / "order_test/reorder_state.py")
step34 = load("step34_analyse", REPO / "validation/runs/M1-035/step34_analyse.py")
fzg = load("fzg_estimate", REPO / "validation/data/fzg_cpt/estimate.py")


def read(root, name, sha=None):
    raw = (pathlib.Path(root) / name).read_bytes()
    got = hashlib.sha256(raw).hexdigest()
    if got != (sha or INPUTS[name]):
        raise Refused(f"{name}: SHA-256 {got[:12]}, expected {(sha or INPUTS[name])[:12]}")
    return raw


def frame(root, t):
    """Position [m] and speed [m/s] by slot; NaN where a slot is empty."""
    v = np.loadtxt(io.StringIO(read(root, FRAMES[t]).decode()), delimiter=",", skiprows=2)
    x, u = np.full((SLOTS, 3), np.nan), np.full(SLOTS, np.nan)
    i = slots(v[:, 0].astype(np.int64), SLOTS)
    x[i], u[i] = v[:, 1:4], v[:, 4]
    return x, u


def slots(ids, n):
    """Slot of each row of a frame. Rows are in slot order and an id below n is the slot it started in; a returned particle has a new id and is put
    in the first slot after the row before it. At 3.0 s 99.88 % of the rows get the slot of the saved state, the others miss by at most 14."""
    old = ids < n
    at = np.maximum.accumulate(np.where(old, np.arange(len(ids)), -1))                       # row of the last old id
    s = np.where(at >= 0, ids[np.maximum(at, 0)], -1) + np.arange(len(ids)) - at
    if not (np.diff(s) > 0).all() or s[-1] >= n:
        raise Refused("the rows of a frame are not in slot order")
    return s


# ---- pairs ---------------------------------------------------------------------------------------------------------------------------------
def cells(x, edge):
    """Particles sorted by cell: (order, first particle of each cell, cell of each particle, cells per axis). Coordinates are in spacings."""
    lo = x.min(axis=0)
    c = np.floor((x - lo) / edge).astype(np.int64)
    n = c.max(axis=0) + 1
    key = c[:, 0] + n[0] * (c[:, 1] + n[1] * c[:, 2])
    order = np.argsort(key, kind="stable")
    return order, np.concatenate([[0], np.cumsum(np.bincount(key, minlength=int(n.prod())))]), c, n


@numba.njit(parallel=True)
def _count(x, order, start, c, n, r2):
    out = np.zeros((len(x), len(r2)), np.int64)
    for i in numba.prange(len(x)):
        for a in range(max(c[i, 0] - 1, 0), min(c[i, 0] + 2, n[0])):
            for b in range(max(c[i, 1] - 1, 0), min(c[i, 1] + 2, n[1])):
                for d in range(max(c[i, 2] - 1, 0), min(c[i, 2] + 2, n[2])):
                    k = a + n[0] * (b + n[1] * d)
                    for q in range(start[k], start[k + 1]):
                        j = order[q]
                        if j == i:
                            continue
                        dx, dy, dz = x[j, 0] - x[i, 0], x[j, 1] - x[i, 1], x[j, 2] - x[i, 2]
                        s = (dx * dx + dy * dy) + dz * dz
                        for e in range(len(r2)):
                            if s <= r2[e]:
                                out[i, e] += 1
    return out


def count_pairs(x, radii, test=np.float64):
    """Neighbours per particle within each radius (inclusive). test = float32: the solver's own test, positions and square in single precision."""
    g = cells(x, max(radii) * (1 + 1e-6))
    return _count(x.astype(test), *g, np.array([test(r * r) for r in radii]))


@numba.njit(parallel=True)
def _approach(x, v, order, start, c, n, r, skins, uses):
    """Straight lines: first moment at which a pair left out of the list (farther than r + skin) comes within r, per skin; and how many have done so when
    a list that serves 'uses' steps is read for the last time (after uses - 1 moves)."""
    t_min = np.full((len(x), len(skins)), np.inf)
    late = np.zeros((len(x), len(skins), len(uses)), np.int64)
    for i in numba.prange(len(x)):
        for a in range(max(c[i, 0] - 1, 0), min(c[i, 0] + 2, n[0])):
            for b in range(max(c[i, 1] - 1, 0), min(c[i, 1] + 2, n[1])):
                for e in range(max(c[i, 2] - 1, 0), min(c[i, 2] + 2, n[2])):
                    k = a + n[0] * (b + n[1] * e)
                    for q in range(start[k], start[k + 1]):
                        j = order[q]
                        if j <= i:
                            continue
                        rr = vv = rv = 0.0
                        for d in range(3):
                            p, w = x[j, d] - x[i, d], v[j, d] - v[i, d]
                            rr += p * p; vv += w * w; rv += p * w
                        if rr <= r * r or rv >= 0.0:
                            continue
                        disc = rv * rv - vv * (rr - r * r)
                        if disc < 0.0:
                            continue
                        t, far = (-rv - math.sqrt(disc)) / vv, math.sqrt(rr)
                        for s in range(len(skins)):
                            if far > r + skins[s]:
                                t_min[i, s] = min(t_min[i, s], t)
                                for m in range(len(uses)):
                                    if t <= uses[m] - 1:
                                        late[i, s, m] += 1
    return t_min, late


def approach(x, v, r, skins, uses, search):
    """x in spacings, v in spacings per step. Pairs farther apart than search are not seen: no result beyond seen_until steps is claimed."""
    t, late = _approach(x, v, *cells(x, search), r, np.array(skins), np.array(uses))
    seen_until = (search - r) / (2 * np.sqrt((v ** 2).sum(1)).max())
    return np.minimum(t.min(axis=0), seen_until), late.sum(axis=0), seen_until


def serves(move, skin):
    """Steps served by one build when nothing may move farther than half the skin: the step that builds, and as many as the moves allow."""
    return 1 + math.floor(0.5 * skin / move * (1 + 1e-12)) if move > 0 else None


# ---- shifting (kernels/wcsph.cu particle_shift_impl, liquid part only) -----------------------------------------------------------------------
@numba.njit(parallel=True)
def _shift(x, vol, u, order, start, c, n, h, dp, coef, dt):
    out = np.zeros(len(x))
    alpha = 21.0 / (16.0 * math.pi * h ** 3)
    w = lambda r: alpha * (1 - 0.5 * r / h) ** 4 * (2 * r / h + 1)
    wdp = w(dp)
    for i in numba.prange(len(x)):
        gam = vol[i] * alpha
        gx = gy = gz = cx = cy = cz = 0.0
        for a in range(max(c[i, 0] - 1, 0), min(c[i, 0] + 2, n[0])):
            for b in range(max(c[i, 1] - 1, 0), min(c[i, 1] + 2, n[1])):
                for e in range(max(c[i, 2] - 1, 0), min(c[i, 2] + 2, n[2])):
                    k = a + n[0] * (b + n[1] * e)
                    for q in range(start[k], start[k + 1]):
                        j = order[q]
                        dx, dy, dz = x[j, 0] - x[i, 0], x[j, 1] - x[i, 1], x[j, 2] - x[i, 2]
                        r = math.sqrt(dx * dx + dy * dy + dz * dz)
                        if j == i or r >= 2 * h or r <= 1e-12 * h:
                            continue
                        W = w(r)
                        gam += vol[j] * W
                        g = vol[j] * alpha / h * 5 * (r / h) * (1 - 0.5 * r / h) ** 3 / r
                        t = 1 + 0.2 * (W / wdp) ** 4
                        gx += g * dx; gy += g * dy; gz += g * dz
                        cx += g * t * dx; cy += g * t * dy; cz += g * t * dz
        if gam < 0.4:
            continue
        D = -coef * h * u[i] * dt
        ex, ey, ez = D * cx, D * cy, D * cz
        if gam < 0.9:
            gg = gx * gx + gy * gy + gz * gz
            if gg == 0.0:
                continue
            p = (ex * gx + ey * gy + ez * gz) / gg
            ex -= p * gx; ey -= p * gy; ez -= p * gz
        out[i] = min(math.sqrt(ex * ex + ey * ey + ez * ez), 0.05 * dp)
    return out


# ---- walls ---------------------------------------------------------------------------------------------------------------------------------
def boxes_without_hole(lo, hi, hole):
    """The box lo..hi without the box hole, as up to six boxes that do not overlap."""
    if hole is None:
        return [(lo, hi)]
    out, lo, hi = [], list(lo), list(hi)
    for d in range(3):
        a, b = max(hole[0][d], lo[d]), min(hole[1][d], hi[d])
        for p, q in ((lo[d], a), (b, hi[d])):
            if q > p:
                l, k = list(lo), list(hi)
                l[d], k[d] = p, q
                out.append((l, k))
        lo[d], hi[d] = a, b
    return out


def to_box(x, lo, hi):
    return np.sqrt((np.maximum(np.maximum(np.array(lo) - x, x - np.array(hi)), 0.0) ** 2).sum(1))


def walls(case):
    """(name, distance to the surface for liquid, box around the solid or None) per wall map, shapes as in scene.rs wall_shapes. Housing: distance to the nearest of its six walls."""
    dp = case["spacing_m"]
    space = np.array([math.floor(v / dp * (1 + 1e-9)) * dp for v in case["housing"]["size_m"]])
    out = [("housing", lambda x: np.minimum(x, space - x).min(axis=1), None)]
    for b in case["bodies"]:
        if c := b["shape"].get("cylinder"):
            o, r, hl = np.array(c["centre_m"]), c["radius_m"], c["length_m"] / 2
            f = lambda x, o=o, r=r, hl=hl: np.hypot(np.maximum(np.hypot(x[:, 0] - o[0], x[:, 1] - o[1]) - r, 0), np.maximum(np.abs(x[:, 2] - o[2]) - hl, 0))
            out.append((b["label"], f, (o - [r, r, hl], o + [r, r, hl])))
            continue
        s = b["shape"]["box"]
        o, e = np.array(s["centre_m"]), np.array(s["size_m"]) / 2
        lo, hi, hole = np.maximum(o - e, 0), np.minimum(o + e, space), None
        w = (case.get("circulation") or {}).get("window")
        if w and w["body"] == b["label"]:
            n, u, c, depth = np.array(w["normal"]), np.array(w["axis_u"]), np.array(w["centre_m"]), (case["wcsph"]["wall_layers"] + 1) * dp
            half = np.abs(u) * w["half_extents_m"][0] + np.abs(np.cross(n, u)) * w["half_extents_m"][1]
            hole = (np.maximum(c - half + np.minimum(n * depth, 0), lo), np.minimum(c + half + np.maximum(n * depth, 0), hi))
        parts = boxes_without_hole(lo, hi, hole)
        out.append((b["label"], lambda x, parts=parts: np.min([to_box(x, *p) for p in parts], axis=0), (lo, hi)))
    return out


def reach(x, case):
    """Share of the liquid each wall can act on (nearer than 2h), and the share a test can skip."""
    dp = case["spacing_m"]
    r, d = 2 * case["wcsph"]["h_ratio"] * dp, {}
    rows = {}
    for name, dist, box in walls(case):
        d[name] = dist(x)
        in_box = np.ones(len(x), bool) if box is None else ((x > box[0] - r - dp / 2) & (x < box[1] + r + dp / 2)).all(axis=1)     # 2h and one map cell
        # The map is read between nodes half a spacing apart: a particle up to one cell diagonal beyond 2h can still read a value above 0.
        rows[name] = dict(within_reach=float((d[name] < r).mean()), within_reach_plus_one_map_cell=float((d[name] < r + math.sqrt(3) * dp / 2).mean()), within_bounding_box=float(in_box.mean()))
    mean = lambda q: float(np.mean([v[q] for v in rows.values()]))
    near = np.array([v < r for v in d.values()]).sum(axis=0)
    return dict(particles=len(x), bodies=rows, reads_skipped_by_reach_test=1 - mean("within_reach_plus_one_map_cell"), reads_skipped_by_reach_test_at_most=1 - mean("within_reach"),
                reads_skipped_by_bounding_boxes=1 - mean("within_bounding_box"), out_of_reach_of_every_wall=float((near == 0).mean())), near


def map_work(bodies, needed):
    """Work of the wall-map launches per particle and step, counted from the kernels: today, and with fewer passes. needed: mean share of the reads a reach test leaves."""
    p = len(FIELDS)
    before = 3 * 8 + 4                                               # position and the removed flag are read before any test
    nodes = {k: 8 * 4 * v for k, v in FIELDS.items()}
    row = lambda launches, reads, state: dict(launches_per_step=launches, map_reads_per_particle_step=round(reads, 3), state_bytes_read_before_any_test=state)
    return dict(today=row(p * bodies, p * bodies, p * bodies * before), one_launch_for_all_bodies_with_reach_test=row(p, p * bodies * needed, p * before),
                also_one_read_per_position=row(3, 3 * bodies * needed, 3 * before),
                map_bytes_per_particle_step_today=bodies * sum(nodes.values()), map_bytes_per_particle_step_with_reach_test=round(bodies * needed * sum(nodes.values())),
                note="5 passes at 3 places of the particle: rates and density rate (start of the step), sums and shift projection (after the drift), guard (after the shift). Resets every 100 steps add 2 passes. Bytes are those used, not those moved")


# ---- order in memory -----------------------------------------------------------------------------------------------------------------------
def slot_order(x, grid):
    """src: new slot k takes what lay in slot src[k]; empty slots stay, as reorder_state.py does it."""
    live = np.flatnonzero(~np.isnan(x[:, 0]))
    c = [np.clip(np.floor((x[live, d] - grid["origin"][d]) / grid["cell"]), 0, grid["dims"][d] - 1).astype(np.int64) for d in range(3)]
    key = c[0] + grid["dims"][0] * (c[1] + grid["dims"][1] * c[2])
    src = np.arange(len(x))
    src[live] = live[np.argsort(key, kind="stable")]
    return src, live, key


def lines(x, dp):
    x = x[~np.isnan(x[:, 0])]
    return step34.spread(x, dp)[0]                                   # the count of STEP34_PREP.md: 400 groups of 32, evenly spaced


def after_sort(a, b, grid, dp):
    """Sort the slots by cell at moment a, let the run move the particles to moment b, count there."""
    src, live, _ = slot_order(a, grid)
    both = live[~np.isnan(b[live, 0])]
    cell = lambda x: np.floor((x - grid["origin"]) / grid["cell"]).astype(np.int64)
    left = (cell(a[both]) != cell(b[both])).any(axis=1)
    return dict(lines_at_sort=round(lines(a[src], dp), 3), lines_after=round(lines(b[src], dp), 3), lines_after_without_sort=round(lines(b, dp), 3), share_in_another_cell=round(float(left.mean()), 4))


def steps_to_leave(x, move, grid):
    """Straight lines: steps until each particle leaves its cell."""
    f = (x - grid["origin"]) / grid["cell"] % 1.0 * grid["cell"]
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(move > 0, (grid["cell"] - f) / move, np.where(move < 0, -f / move, np.inf))
    return t.min(axis=1)


# ---- bounds --------------------------------------------------------------------------------------------------------------------------------
def gain(saved):
    return 1 / (1 - saved)


def reuse(share, served, longer, dearer):
    """Time of a step saved by a list that serves several steps. share: list stages / step. no_cost: a build costs what it does today and longer lists cost nothing (the bound).
    with_build: a build reads more candidates. pair_share_break_even: share of the pair loops at which the longer lists eat the saving, if their time grows with the list."""
    bound, real = share * (1 - 1 / served), share * (1 - min(dearer / served, 1.0) if served > 1 else 0.0)
    return dict(saved_at_most=round(bound, 4), gain_at_most=round(gain(bound), 3), saved_with_dearer_build=round(real, 4), pair_share_break_even=round(real / (longer - 1), 3))


def records():
    """Figures of committed records: stage shares, time per step, rates."""
    j = lambda p: json.loads((REPO / p).read_text())
    shares = {}
    for item, f in (("M1-096", "cli_ring_2mm_map_first_term_two_sided.json"), ("M1-095", "cli_ring_2mm_map_first_term.json")):
        s = j(f"validation/runs/{item}/records/{f}")["couette"]["performance"]["stages"]
        g = lambda *k: round(sum(s[q]["fraction_of_wall"] for q in k), 4)
        shares[item] = dict(list_stages=g("neighbour_hash", "neighbour_sort", "neighbour_list"), rates=g("rates"), integration=g("integration"), record=f"validation/runs/{item}/records/{f}")
    s34 = j("validation/runs/M1-035/step34_summary.json")
    us = {(r["run"], r["from_s"], r["to_s"]): r["us_per_step_per_1000_particles"] for r in s34["time_per_step"]}
    line = s34["time_against_memory_order"]["base_2mm"]
    look = j("validation/runs/M1-035/step1_summary.json")["runs"]["base_2mm"]
    big = j("validation/runs/M1-110/summary.json")
    return shares, us, line, look, big


def hours(rate, particles, steps):
    return particles * steps / rate / 3600


def fzg_work():
    """Particle-steps per simulated second of the operating points, with the arithmetic of the M1-111 cost model."""
    under = lambda r: fzg.circle_segment_area(r, max(0.0, r - fzg.Z_OIL_REL))
    net = fzg.LX * fzg.LZ * fzg.H_OIL - fzg.FACE_W * (under(fzg.R_W1) + under(fzg.R_W2))
    out = {}
    for op, rpm in (("OP-03", 540.0), ("OP-10", 2734.0), ("OP-11", 4101.0)):
        tip = 2 * math.pi * rpm / 60 * fzg.R_A1
        for dp in (2.0e-3, 1.5e-3, 1.0e-3):
            c0, dt, limit = fzg.solver_dt(dp, tip, fzg.NU_FVA3)
            out[f"{op} at {dp * 1e3:.1f} mm"] = dict(particles=round(net / dp ** 3), steps_per_s=math.ceil(1 / dt), particle_steps=net / dp ** 3 * math.ceil(1 / dt), limit=limit, adaptive_step_gain_at_most=round(1.1 * c0 / (c0 + tip), 3))
    return out


def draw(x, far, near, case, path):
    import matplotlib
    matplotlib.use("Agg")
    r2d = load("render_2d_slices", REPO / "scripts/render_2d_slices.py")
    plt = r2d.plt
    from matplotlib.colors import LinearSegmentedColormap, LogNorm
    from matplotlib.lines import Line2D
    blue = LinearSegmentedColormap.from_list("blue", ["#cde2fb", "#6da7ec", "#2a78d6", "#184f95", "#0d366b"])
    cut = np.abs(x[:, 2] - case["housing"]["size_m"][2] / 2) <= case["spacing_m"] / 2
    p = x[cut] * 1e3
    fig, ax = plt.subplots(1, 2, figsize=(12.4, 4.9), layout="constrained")
    for a in ax:
        r2d.draw_geometry_xy(a, case, show_bath_line=False)
        a.set_xlabel("x [mm]")
    ax[0].set_ylabel("y [mm]")
    s = ax[0].scatter(p[:, 0], p[:, 1], c=np.maximum(far[cut], 1), s=3.2, lw=0, cmap=blue, norm=LogNorm(1e2, 2e5), zorder=3)
    fig.colorbar(s, ax=ax[0], shrink=0.75, label="median distance in memory to its neighbours [slots]")
    ax[0].set_title("How far apart neighbours lie in memory", loc="left", fontsize=10.5)
    kinds = ((near == 0, "#86b6ef", "out of reach"), (near == 1, "#184f95", "within 6 mm of one wall"), (near > 1, "#eb6834", "of two or more"))
    for k, colour, _ in kinds:
        k = k[cut]
        ax[1].scatter(p[k, 0], p[k, 1], c=colour, s=3.2, lw=0, zorder=3)
    ax[1].legend(handles=[Line2D([], [], marker="o", ls="", color=c, label=l) for _, c, l in kinds], loc="upper center", bbox_to_anchor=(0.5, -0.13), ncols=3, fontsize=8, frameon=False)
    ax[1].set_title("Which oil a wall map can act on", loc="left", fontsize=10.5)
    fig.suptitle("base_2mm at 3.0 s, slice one spacing thick at half depth. Disc turns, collector tank on the right", x=0.01, ha="left", fontsize=10.5)
    fig.savefig(path, dpi=140, metadata={"Software": None})
    plt.close(fig)


@numba.njit(parallel=True)
def _memory_distance(x, slot, order, start, c, n, r2):
    out = np.zeros(len(x))
    for i in numba.prange(len(x)):
        d = []
        for a in range(max(c[i, 0] - 1, 0), min(c[i, 0] + 2, n[0])):
            for b in range(max(c[i, 1] - 1, 0), min(c[i, 1] + 2, n[1])):
                for e in range(max(c[i, 2] - 1, 0), min(c[i, 2] + 2, n[2])):
                    k = a + n[0] * (b + n[1] * e)
                    for q in range(start[k], start[k + 1]):
                        j = order[q]
                        if j != i and (x[j, 0] - x[i, 0]) ** 2 + (x[j, 1] - x[i, 1]) ** 2 + (x[j, 2] - x[i, 2]) ** 2 <= r2:
                            d.append(float(abs(slot[j] - slot[i])))
        out[i] = np.median(np.array(d)) if len(d) else 0.0
    return out


def main(r26):
    root = pathlib.Path(r26) / RUN
    numba.set_num_threads(min(8, numba.config.NUMBA_NUM_THREADS))
    r3 = lambda v: round(float(v), 3)
    rec = json.loads(read(root, "base_2mm.json"))
    case, dt, pool = rec["case"], rec["scene"]["dt_s"], rec["scene"]["performance"]["neighbour_pool"]
    dp = case["spacing_m"]

    # the state 7293 steps earlier: kept as positions by slot only
    s = reorder.State(read(root, BEFORE))
    xyz = lambda s: np.where(s.a["removed"][:, None] == 0, np.column_stack([s.a[q].view("<f8") for q in "xyz"]), np.nan)
    earlier, step_a, grid, ids_a = xyz(s), s.header["step"], s.grid, s.a["ids"].copy()
    s = reorder.State(read(root, LATE))
    late, step_b = xyz(s), s.header["step"]
    live = s.a["removed"] == 0
    x = late[live]
    v = np.column_stack([s.a[q].view("<f8") for q in ("vx", "vy", "vz")])[live]
    rho, reused_slots = s.a["rho"].view("<f8")[live], int((s.a["ids"] != ids_a)[live].sum())
    del s
    u = np.sqrt((v ** 2).sum(1))

    # 1. list reuse
    n = count_pairs(x / dp, [3.0 + q for q in [0.0, *SKINS]])
    n32 = count_pairs(x, [2 * (1.5 * dp)], np.float32)[:, 0]
    start, _ = frame(root, 0.0)
    lattice = (np.rint(start / dp - 0.5) + 0.5) * dp                 # the frame has 7 digits; the solver starts on this lattice (case.rs lattice_state)
    first = int(count_pairs(lattice, [2 * (1.5 * dp)], np.float32).sum())
    if first != pool["initial_build_demand"]:
        raise Refused(f"pairs of the first build: {first} counted, {pool['initial_build_demand']} recorded")
    near_any = reach(x, case)[1] > 0
    shift = _shift(x, 885.0 * dp ** 3 / rho, u, *cells(x, 3 * dp * (1 + 1e-6)), 1.5 * dp, dp, 2.0, dt)
    free = ~near_any & (u > np.quantile(u, 0.99))
    ratio = shift[free] / (u[free] * dt)
    uses = [2, 3, 4, 6, 9, 12, 18, 24, 35]
    t_pair, missed, seen = approach(x / dp, v * dt / dp, 3.0, SKINS, uses, 5.0)
    speed = {"3.0 s": u}
    for t in list(FRAMES)[1:-1]:
        w = frame(root, t)[1]
        speed[f"{t} s"] = w[~np.isnan(w)]
    shares, us, line, look, big = records()
    skin = {}
    for k, q in enumerate(SKINS, 1):
        longer, dearer = n[:, k].mean() / n[:, 0].mean(), (1 + q / 3) ** 3
        m = serves(u.max() * dt / dp, q)
        skin[str(q)] = dict(
            steps_per_build={t: serves(w.max() * dt / dp, q) for t, w in speed.items()},
            steps_per_build_at_3s_leaving_out_the_fastest={f"{100 * e:g} %": serves(np.quantile(u, 1 - e) * dt / dp, q) for e in EXEMPT[1:]},
            steps_until_a_pair_is_missed_at_3s=dict(steps=r3(t_pair[k - 1]), at_least=bool(t_pair[k - 1] >= seen)),
            pairs_missed_if_a_build_serves={str(a): int(b) for a, b in zip(uses, missed[k - 1])},
            list=dict(mean=round(float(n[:, k].mean()), 1), longest=int(n[:, k].max()), times_longer=r3(longer), above_256=int((n[:, k] > 256).sum()), entries=int(n[:, k].sum()), fits_the_pool_of_128_per_slot=bool(n[:, k].sum() <= pool["entries"])),
            by_stage_share={i: reuse(h["list_stages"], m, longer, dearer) for i, h in shares.items()},
            by_stage_share_leaving_out_1_percent={i: reuse(h["list_stages"], serves(np.quantile(u, 0.99) * dt / dp, q), longer, dearer) for i, h in shares.items()})

    # 2. wall maps
    walls_at = {}
    for t in (0.0, 0.075, 0.3):
        f = frame(root, t)[0]
        walls_at[f"{t} s"] = reach(f[~np.isnan(f[:, 0])], case)[0]
    walls_at["3.0 s"], near = reach(x, case)
    skipped = walls_at["3.0 s"]["reads_skipped_by_reach_test"]

    # 3. order in memory
    order = {f"{step_b - step_a} steps before 3.0 s (saved states)": dict(steps=step_b - step_a, **after_sort(earlier, late, grid, dp))}
    times = list(FRAMES)
    for a, b in zip(times[3:], times[4:]):
        order[f"{a} to {b} s (frames)"] = dict(steps=round((b - a) / dt), **after_sort(frame(root, a)[0], frame(root, b)[0], grid, dp))
    leave = steps_to_leave(x, v * dt, grid)
    mixed, fresh, look_us = us[("base_2mm", 2.25, 3.0)], us[("base_2mm", 0.0, 0.075)], 1e9 * look["wall_time_s"] / look["steps_done"] / look["initial_particles"]
    ordered = line["intercept"] + line["slope"] * next(iter(order.values()))["lines_at_sort"]
    grows = next(iter(order.values()))
    per_line, per_step = line["slope"], (grows["lines_after"] - grows["lines_at_sort"]) / grows["steps"]
    sort = {}
    for k in (100, 1000, 7293):
        lost = per_line * per_step * k / 2                           # mean over the interval, growth taken as a straight line
        sort[str(k)] = dict(mean_loss_us_per_1000_particles=r3(lost), sort_pays_below_steps=round(k * (mixed - ordered - lost) / ordered), sort_for_1_percent_of_the_step=r3(0.01 * k))

    # 5. and 6.
    rate = lambda v: 1e9 / v
    size = us[("base_1.5mm", 0.0, 0.075)] / fresh
    rates_ = dict(fresh_0_to_0_3s=rate(look_us), fresh_0_to_0_075s=rate(fresh), mixed_2_25_to_3s=rate(mixed), mixed_base_1_5mm_2_25_to_2_3s=rate(us[("base_1.5mm", 2.25, 2.3)]))
    work = fzg_work()
    target = {}
    for name, r in dict(looser=2.0e6, proposed=2.8e6, stricter=3.6e6, today_mixed=rate(mixed), today_fresh=rate(look_us)).items():
        big_rate = r / size                                           # 755 k particles at 1.0 mm against 344 k in the measuring case
        sum_h = lambda keys, t=1.0: sum(hours(big_rate if "1.0 mm" in k else r, 1, work[k]["particle_steps"]) * t for k in keys)
        target[name] = dict(rate=round(r), us_per_step_per_1000_particles=round(1e9 / r, 1), times_todays_mixed_rate=round(r / rate(mixed), 2), share_of_the_slow_down_to_recover=r3((mixed - 1e9 / r) / (mixed - fresh)),
                            rate_taken_for_1_0_mm=round(big_rate), hours={k: dict(for_1_s=round(sum_h([k]), 1), for_0_5_s=round(sum_h([k], 0.5), 1)) for k in work},
                            hours_op03_three_spacings_1s_and_op11_three_spacings_0_5s=round(sum_h([k for k in work if "OP-03" in k]) + sum_h([k for k in work if "OP-11" in k], 0.5), 1),
                            hours_the_same_without_1_0_mm=round(sum_h([k for k in work if "OP-03" in k and "1.0 mm" not in k]) + sum_h([k for k in work if "OP-11" in k and "1.0 mm" not in k], 0.5), 1),
                            minutes_for_2000_steps_of_the_measuring_case=round(2000 * len(x) / r / 60, 1))
    need, no_order = 1 - 1 / KEPT, 1 - target["proposed"]["us_per_step_per_1000_particles"] / mixed
    out = dict(
        note="LLM-built (R26/A56), not expert-reviewed. Counted from states of one run (base_2mm) and from committed records; no GPU was used. A bound is not a gain",
        inputs=INPUTS, dt_s=dt, steps=dict(before=step_a, late=step_b),
        pairs=dict(first_build_counted=first, first_build_recorded=pool["initial_build_demand"], at_3s_counted_f64=int(n[:, 0].sum()), at_3s_counted_f32=int(n32.sum()), largest_of_all_steps_recorded=pool["max_demand_all_builds"],
                   longest_at_3s=int(n[:, 0].max()), longest_of_all_steps_recorded=pool["longest_list"], mean_at_3s=r3(n[:, 0].mean()), pool_entries=pool["entries"]),
        speed_at_3s=dict(particles=len(u), **{f"quantile_{q}": r3(np.quantile(u, q)) for q in (0.5, 0.9, 0.99, 0.999, 0.9999)}, largest=r3(u.max()), largest_move_per_step_in_spacings=round(float(u.max() * dt / dp), 5),
                         share_faster_than_half_the_largest=float((u > u.max() / 2).mean())),
        largest_speed={t: r3(w.max()) for t, w in speed.items()},
        shift=dict(population="the fastest 1 % at 3.0 s out of reach of every wall; liquid part of the shift only", particles=int(free.sum()), shift_over_drift_median=r3(np.median(ratio)), shift_over_drift_99=r3(np.quantile(ratio, 0.99)), shift_over_drift_largest=r3(ratio.max())),
        list_reuse=skin, pair_search_sees_until_steps=r3(seen),
        walls=walls_at, map_work={t: map_work(3, 1 - w["reads_skipped_by_reach_test"]) for t, w in walls_at.items()},
        memory_order=dict(after_a_sort=order, slots_reused_between_the_states=reused_slots, steps_until_a_share_has_left_its_cell_straight_lines={str(q): round(float(np.quantile(leave, q))) for q in (0.01, 0.1, 0.5)},
                          us_per_step_per_1000_particles=dict(fresh=fresh, mixed=mixed, in_cell_order_by_the_line=round(ordered, 1)), line=line, sort=sort,
                          gain_at_most=dict(mixed_back_to_fresh=r3(mixed / fresh), mixed_to_cell_order_by_the_line=r3(mixed / ordered), fresh_to_cell_order_by_the_line=r3(fresh / ordered))),
        stage_shares=shares,
        map_share_bounds=dict(reads_skipped=r3(skipped), gain_if_map_reading_is={f"{m} % of the step": dict(reach_test=r3(gain(m / 100 * skipped)), half_precision=r3(gain(m / 200)), both=r3(gain(m / 100 * (1 - (1 - skipped) / 2)))) for m in (5, 10, 20, 30, 40)},
                              cap_if_all_of_rates_and_integration_were_map_reading={i: dict(reach_test=r3(gain((h["rates"] + h["integration"]) * skipped)), half_precision=r3(gain((h["rates"] + h["integration"]) / 2))) for i, h in shares.items()},
                              map_share_needed_to_be_kept=dict(reach_test=r3(need / skipped), half_precision=r3(2 * need))),
        half_precision=dict(map_bytes_today=rec["scene"]["wall_map"]["bytes"], map_bytes_then=rec["scene"]["wall_map"]["bytes"] // 2),
        adaptive_step=dict(gain_at_most=1.1, gain_at_most_with_the_speed_at_3s=r3(1.1 * 100 / (100 + u.max()))),
        if_order_is_not_the_cause=dict(share_of_the_mixed_step_to_save_for_the_proposed_target=r3(no_order), map_share_needed_with_reach_test=r3(no_order / skipped), map_share_needed_with_half_precision_too=r3(no_order / (1 - (1 - skipped) / 2))),
        rates=dict({k: round(q) for k, q in rates_.items()}, size_penalty_1_5mm_against_2mm_fresh=r3(size), size_penalty_mixed=r3(us[("base_1.5mm", 2.25, 2.3)] / mixed)),
        fzg_work={k: dict(w, particle_steps=round(w["particle_steps"])) for k, w in work.items()}, targets=target)
    far = _memory_distance(x / dp, np.flatnonzero(live), *cells(x / dp, 3.0 * (1 + 1e-6)), 9.0)
    out["memory_order"]["median_distance_to_neighbours_at_3s_slots"] = {f"quantile_{q}": round(float(np.quantile(far, q))) for q in (0.1, 0.5, 0.9)}
    (HERE / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
    draw(x, far, near, case, HERE / "slice_3s.png")
    return out


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except Refused as e:
        sys.exit(f"REFUSED {e}")
