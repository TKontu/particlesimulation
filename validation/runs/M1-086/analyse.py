#!/usr/bin/env python3
"""Analysis of M1-086 by RULES.md: analyse.py RAW_OF_M1_081 RAW_OF_M1_085_LONG LAST_STATE RAW_OF_THIS_ITEM WALLS_2MM WALLS_4MM -> summary.json, where.png, bath.png. LLM-built.
Kernel sums: the functions of validation/runs/M1-064/forecast.py. Cover of the dipped rim: the same layer as there, checked against the published values."""
import hashlib, json, math, pathlib, sys
import numpy as np
from follow import partner

here = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M1-064"))
import forecast as F

raw81, raw85, last85, own = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), int(sys.argv[3]), pathlib.Path(sys.argv[4])
walls = {0.002: np.fromfile(sys.argv[5], "<f8").reshape(-1, 4), 0.004: np.fromfile(sys.argv[6], "<f8").reshape(-1, 4)}
RAD, HALF, DEEP, REST = F.RAD, F.WID / 2, F.DEEP, math.degrees(math.acos(F.DEEP / F.RAD))
PUBLISHED = [0.533, 0.409, 0.439, 0.382]


def num(x, n=3):
    return None if x is None or not np.isfinite(x) else float(f"{x:.{n}g}")


class Run:
    """States of one run, with the disk centre of its case; places from the axis."""
    def __init__(self, files, dp, cy):
        self.dp, self.c, self.files = dp, np.array([0.134, cy, 0.052]), files
        got = [F.state(f) for f in files]
        self.t, self.a = np.array([t for t, _ in got]), [a for _, a in got]
        self.x = [a[:, :3] - self.c for a in self.a]

    def at(self, a, b):
        return [i for i, t in enumerate(self.t) if a - 1e-4 <= t <= b + 1e-4]


def polar(x):
    """Height off the rim, angle from the lowest point (positive where the rim comes up), within the width of the disk or not."""
    return np.hypot(x[:, 0], x[:, 1]) - RAD, np.degrees(np.arctan2(x[:, 0], -x[:, 1])), np.abs(x[:, 2]) <= HALF


def cover(x, dp, lo=-REST, hi=REST, d0=0.0, d1=1.0):
    """Share of a full layer from d0 to d1 spacings off the rim (over the area of the rim itself, as in M1-064), angles lo to hi."""
    s, an, w = polar(x)
    n = (w & (s > d0 * dp) & (s < d1 * dp) & (an > lo) & (an < hi)).sum()
    return n * dp**2 / (math.radians(hi - lo) * RAD * F.WID * (d1 - d0)) if hi > lo else np.nan


def surface(x, dp, side, near=3, far=10, full=0.5, upward=False):
    """Height from the axis of the oil surface beside the rim (side -1: where it goes down): top of the highest two neighbouring rows, each one spacing high, that are at least half full between near and far spacings off the rim, within the width of the disk.
    upward: instead the first row from 18 mm under the disk upwards that is not half full, so any hole in the oil counts as surface."""
    h, d, w = x[:, 1], x[:, 0] * side, np.abs(x[:, 2]) <= HALF
    rows = np.arange(-round(0.1 / dp), 1) * dp                                          # from 100 mm below the axis up to it
    ok = []
    for y in rows:
        mid = y + dp / 2
        rim = math.sqrt(RAD**2 - mid**2) if abs(mid) < RAD else 0.0
        n = (w & (h >= y) & (h < y + dp) & (d >= rim + near * dp) & (d < rim + far * dp)).sum()
        ok.append(n * dp**3 / (dp * F.WID * (far - near) * dp) >= full)
    if upward:
        bare = [i for i in range(1, len(ok)) if not ok[i]]
        return rows[bare[0]] if bare else dp
    k = [i for i in range(1, len(ok)) if ok[i] and ok[i - 1]]
    return rows[k[-1]] + dp if k else -0.1


def dip(y):
    """Angle at which the rim passes the height y."""
    return math.degrees(math.acos(min(max(-y / RAD, -1), 1)))


def level(x, dp, lo, hi):
    """Mean oil height over the floor area between two distances from the axis plane, whole width of the housing, counting only oil below 20 mm over the level at rest."""
    m = (x[:, 0] >= lo) & (x[:, 0] < hi) & (x[:, 1] < -DEEP + 0.02)
    return m.sum() * dp**3 / ((hi - lo) * round(0.104 / dp) * dp)


def across(x, dp):
    """Cover of the dipped arc by its three parts, for the middle third of the width of the disk and for the two outer thirds."""
    s, an, _ = polar(x)
    z, layer = np.abs(x[:, 2]), (s > 0) & (s < dp)
    full = lambda lo, hi, width: math.radians(hi - lo) * RAD * width / dp**2
    return {f"{q}_{n}": float((layer & (an > lo) & (an < hi) & m).sum() / full(lo, hi, width)) for q, lo, hi in (("first", -REST, -14), ("low", -14, 14), ("last", 14, REST), ("arc", -REST, REST))
            for n, m, width in (("middle", z < HALF / 3, F.WID / 3), ("outer", (z >= HALF / 3) & (z <= HALF), 2 * F.WID / 3))}


def mean(v):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    return float(v.mean()) if len(v) else np.nan
two = Run(sorted(raw81.glob("both_2mm/state_*.bin"))[:61] + [raw85 / f"state_{k:03}.bin" for k in range(61, last85 + 1)], 0.002, 0.1384)
four = Run(sorted(own.glob("both_4mm/state_*.bin")), 0.004, 0.1364)
BEFORE, SHORT, AFTER = (0.10, 0.145), (0.12, 0.145), (0.165, 0.30)

# ---- premises
rim2 = np.array([cover(x, 0.002) for x in two.x])
fifty = [num(rim2[k:k + 10].mean()) for k in (20, 30, 40, 50)]
assert fifty == PUBLISHED, fifty
ids = [np.genfromtxt(raw81 / f"both_2mm/frame_{q}.csv", delimiter=",", skip_header=2) for q in range(5)]
link = [partner(two.a[i], two.a[i + 1], two.t[i + 1] - two.t[i]) for i in range(60)]
followed = []
for q in range(4):
    assert all(len(ids[k]) == len(two.a[15 * k]) and np.abs(ids[k][:, 1:4] - two.a[15 * k][:, :3]).max() < 1e-6 for k in (q, q + 1))
    j = np.arange(len(ids[q]))
    for k in range(15 * q, 15 * q + 15):
        j = np.where(j >= 0, link[k][j], -1)
    both = np.isin(ids[q][:, 0], ids[q + 1][:, 0])
    good = both & (j >= 0) & (ids[q + 1][j, 0] == ids[q][:, 0])
    followed.append(dict(from_s=num(two.t[15 * q]), to_s=num(two.t[15 * q + 15]), with_an_id_in_both=int(both.sum()), same_id=int(good.sum()), gone_but_kept=int((~both & (j >= 0)).sum())))
    assert good.sum() >= 0.999 * both.sum()


# ---- measure, level, entry, inside: one row per state
def rows(r):
    out = []
    for t, x in zip(r.t, r.x):
        dp = r.dp
        down, up = surface(x, dp, -1), surface(x, dp, 1)
        e, u = -dip(down), dip(up)
        s, an, w = polar(x)
        bins = 2 * math.ceil(REST / 2.5)                                                # nearest oil over each patch of the dipped rim
        away = np.full((bins, round(F.WID / dp)), 99.0)
        near = w & (s > 0) & (s < 10 * dp) & (np.abs(an) < REST) & (np.abs(x[:, 2]) < HALF)
        np.minimum.at(away, (np.clip(((an[near] + REST) / (2 * REST) * bins).astype(int), 0, bins - 1), np.clip(((x[near, 2] + HALF) / F.WID * away.shape[1]).astype(int), 0, away.shape[1] - 1)), s[near] / dp)
        out.append(across(x, dp) | dict(t=float(t), fixed=cover(x, dp), to_1_5=cover(x, dp, d1=1.5), to_2=cover(x, dp, d1=2), to_3=cover(x, dp, d1=3), with_inside=cover(x, dp, d0=-1) * 2, patch_bare=float((away > 1.5).mean()), patch_bare_3=float((away > 3).mean()),
                        real=cover(x, dp, e, u), entry_moved=cover(x, dp, e, REST), real_10_20=cover(x, dp, -dip(surface(x, dp, -1, 10, 20)), REST), real_any_hole=cover(x, dp, -dip(surface(x, dp, -1, upward=True)), REST), entry=cover(x, dp, -55, -REST), first=cover(x, dp, -REST, -14), low=cover(x, dp, -14, 14), last=cover(x, dp, 14, REST),
                        rise=cover(x, dp, REST, 120), top=cover(x, dp, 120, 180) / 2 + cover(x, dp, -180, -120) / 2, fall=cover(x, dp, -120, -55),
                        entry_angle=e, exit_angle=u, down_mm=1e3 * (down + DEEP), down_low_mm=1e3 * (surface(x, dp, -1, full=0.3) + DEEP), down_high_mm=1e3 * (surface(x, dp, -1, full=0.7) + DEEP), down_10_20_mm=1e3 * (surface(x, dp, -1, 10, 20) + DEEP), up_mm=1e3 * (up + DEEP),
                        left_mean_mm=1e3 * (level(x, dp, -0.132, -0.08) - level(r.x[0], dp, -0.132, -0.08)), right_mean_mm=1e3 * (level(x, dp, 0.08, 0.128) - level(r.x[0], dp, 0.08, 0.128)),
                        raised_mL=float((x[:, 1] > -DEEP).sum() * dp**3 * 1e6), left_mL=float(((x[:, 0] < 0) & (x[:, 1] <= -DEEP)).sum() * dp**3 * 1e6), right_mL=float(((x[:, 0] >= 0) & (x[:, 1] <= -DEEP)).sum() * dp**3 * 1e6)))
    return out


def over(r, table, w):
    k = r.at(*w)
    return {q: num(mean([table[i][q] for i in k])) for q in table[0] if q != "t"}


T2, T4 = rows(two), rows(four)
means = {n: dict(before=over(r, t, BEFORE), before_short=over(r, t, SHORT), after=over(r, t, AFTER)) for n, r, t in (("2mm", two, T2), ("4mm", four, T4))}


def losses(r, t, w):
    """Share of the loss that is gone with another reading; enters_bare: drop of the cover at the entry over the loss."""
    d = {q: mean([t[i][q] for i in r.at(*w)]) - mean([t[i][q] for i in r.at(*AFTER)]) for q in t[0]}
    whole, part = d["fixed"], lambda q: num(1 - d[q] / d["fixed"])
    return dict(loss=num(whole), measure_layer_1_5=part("to_1_5"), measure_layer_2=part("to_2"), level_both_sides=part("real"), level_entry_side_only=part("entry_moved"), level_10_to_20_spacings_off=part("real_10_20"), level_entry_side_any_hole_counts=part("real_any_hole"), enters_bare=num(d["entry"] / whole), into_the_disk=part("with_inside"),
                by_third_of_the_arc={q: num(d[q] * s / (2 * REST) / whole) for q, s in (("first", REST - 14), ("low", 28), ("last", REST - 14))})


# ---- how the rim gets wet again after the place where it really enters
def rewet(r, t, w, step=10, n=8):
    out = np.full((len(r.at(*w)), n), np.nan)
    for q, i in enumerate(r.at(*w)):
        for k in range(n):
            lo = t[i]["entry_angle"] + k * step
            if lo + step <= REST + 10:
                out[q, k] = cover(r.x[i], r.dp, lo, lo + step)
    return np.array([mean(c) for c in out.T])


def shifted(r, t):
    """Cover of the fixed arc after, if the rim got wet after its real entry exactly as it did before: only the level has changed."""
    curve, out = rewet(r, t, BEFORE, 5, 18), {}
    for n, w in (("before", BEFORE), ("after", AFTER)):
        got = []
        for i in r.at(*w):
            an = np.arange(-REST + 0.25, REST, 0.5)
            k = np.floor((an - t[i]["entry_angle"]) / 5).astype(int)
            got.append(np.where(k < 0, 0.03, curve[np.clip(k, 0, 17)]).mean())
        out[n] = mean(got)
    return dict(cover_before=num(out["before"]), cover_after=num(out["after"]), share_of_the_loss=num((out["before"] - out["after"]) / (mean([t[i]["fixed"] for i in r.at(*BEFORE)]) - mean([t[i]["fixed"] for i in r.at(*AFTER)]))))


# ---- oil that comes and goes, followed over 5 ms
PLACES = ("layer_dipped", "layer_above_the_level", "on_a_side_of_the_disk", "inside_the_disk", "further_off_below_the_level", "further_off_above_the_level")


def where(x, dp, lo=-REST, hi=REST):
    s, an, w = polar(x)
    side = ~w & (s <= 0) & (np.abs(x[:, 2]) < HALF + dp)
    layer = w & (s > 0) & (s < dp)
    k = np.where(x[:, 1] < -DEEP, 4, 5)
    k[side], k[w & (s <= 0)], k[layer] = 2, 3, 1
    k[layer & (an > lo) & (an < hi)] = 0
    return k


def books(w, lo=-REST, hi=REST):
    """Per state: oil in the layer from lo to hi, and where it is 5 ms later or was 5 ms earlier. In percent of a full layer."""
    here_, came, went, gone = [], np.zeros(6), np.zeros(6), 0
    k = [i for i in two.at(*w) if i < 60]
    for i in k:
        j = link[i]
        p, q, m = where(two.x[i], 0.002, lo, hi), where(two.x[i + 1], 0.002, lo, hi), j >= 0
        here_.append((p == 0).sum())
        went += np.bincount(q[j[m & (p == 0)]], minlength=6)
        gone += int((~m & (p == 0)).sum())
        came += np.bincount(p[m][q[j[m]] == 0], minlength=6)
    unit = 100 * 0.002**2 / (math.radians(hi - lo) * RAD * F.WID) / len(k)
    return dict(in_the_layer=num(sum(here_) * unit), stayed=num(went[0] * unit), left_to={n: num(v * unit) for n, v in zip(PLACES[1:], went[1:])} | dict(out_of_the_run=num(gone * unit)), came_from={n: num(v * unit) for n, v in zip(PLACES[1:], came[1:])}, pairs=len(k))


def forces(w):
    """Pressure, kernel sum and oil neighbours in the dipped layer; of oil that is further off 5 ms later against oil still in the layer."""
    got = []
    for i in [i for i in two.at(*w) if i < 60][::2]:
        rel, _ = F.summed(two.a[i][:, :3], F.walls_at(walls[0.002], two.t[i]), 0.002)
        near = where(two.x[i], 0.002) == 0
        tree = F.cKDTree(two.a[i][:, :3])
        n = np.array([len(v) for v in tree.query_ball_point(two.a[i][near, :3], 0.006)]) - 1
        j = link[i][near]
        later = np.where(j >= 0, where(two.x[i + 1], 0.002)[j], 9)
        got.append(np.stack([two.a[i][near, 6], rel[near], n, later], 1))
    q = np.concatenate(got)
    off, stay = q[q[:, 3] >= 4], q[q[:, 3] <= 1]
    off = off[off[:, 3] < 9]
    ranks = np.searchsorted(np.sort(stay[:, 0]), off[:, 0]) / len(stay)
    pct = lambda v: [num(z) for z in np.percentile(v, (10, 50, 90))]
    return dict(particles=len(q), pressure_pa_p10_50_90=pct(q[:, 0]), lowest_pa=num(q[:, 0].min()), share_below_0=num((q[:, 0] < 0).mean()), at_the_floor=int((q[:, 0] <= -1e5).sum()), density_over_rest_p10_50_90=[num(1 + p / (F.C0**2 * F.RHO0), 5) for p in np.percentile(q[:, 0], (10, 50, 90))],
                kernel_sum_p10_50_90=pct(q[:, 1]), oil_neighbours_p10_50_90=pct(q[:, 2]), median_pressure_of_oil_that_leaves=num(np.median(off[:, 0])), of_oil_that_stays=num(np.median(stay[:, 0])), chance_that_oil_that_leaves_has_the_higher_pressure=num(ranks.mean()))


# ---- where the oil of the entry side goes
def moved(t0, t1):
    i, e = round(t0 / 0.005), round(t1 / 0.005)
    j = np.arange(len(two.a[i]))
    for k in range(i, e):
        j = np.where(j >= 0, link[k][j], -1)
    x, y = two.x[i], two.x[e]
    start = (x[:, 0] < 0) & (x[:, 1] < -DEEP)
    mL = lambda m: num(m.sum() * 0.002**3 * 1e6)
    z = y[np.maximum(j, 0)]
    ok, low = j >= 0, z[:, 1] < -DEEP
    back = np.isin(np.arange(len(y)), j[ok & ~start]) & (y[:, 0] < 0) & (y[:, 1] < -DEEP)
    swept = start & ok & ~((z[:, 0] < 0) & low)
    s, _, w = polar(x)
    return dict(from_s=t0, to_s=t1, there_at_the_start_mL=mL(start), still_there_mL=mL(start & ok & low & (z[:, 0] < 0)), now_below_the_level_on_the_other_side_mL=mL(start & ok & low & (z[:, 0] >= 0)), now_above_the_level_mL=mL(start & ok & ~low), out_of_the_run_mL=mL(start & ~ok),
                came_in_mL=mL(back), gone_net_mL=num((swept | (start & ~ok)).sum() * 8e-3 - back.sum() * 8e-3), of_the_oil_that_left_within_the_width_of_the_disk=num((swept & (np.abs(x[:, 2]) <= HALF)).sum() / max(swept.sum(), 1)))


# ---- one word per candidate
def word(v):
    return "the reason" if v >= 0.5 else "a part" if v >= 0.15 else "not the reason"


L = dict(before_0_10=losses(two, T2, BEFORE), before_0_12=losses(two, T2, SHORT))
words = {k: [word(L[b][k]) for b in L] for k in L["before_0_10"] if k not in ("loss", "by_third_of_the_arc")}
words = {k: v[0] if v[0] == v[1] else "cannot be told" for k, v in words.items()}
B = {n: {q: books(w, *arc) for q, w in (("before", BEFORE), ("after", AFTER))} for n, arc in dict(dipped_arc=(-REST, REST), first_part=(-REST, -14), rise=(REST, 120), fall=(-120, -REST)).items()}
P = dict(before=forces(BEFORE), after=forces(AFTER))

off = {q: B["dipped_arc"][q]["left_to"]["further_off_below_the_level"] / B["dipped_arc"][q]["in_the_layer"] for q in B["dipped_arc"]}
came = {q: B["dipped_arc"][q]["came_from"]["further_off_below_the_level"] for q in B["dipped_arc"]}
words["pushed_off_under_the_level"] = dict(share_of_the_layer_pushed_off_per_5_ms={q: num(v) for q, v in off.items()}, pushed_off_more=bool(off["after"] > off["before"]), came_in_from_the_bath_percent_per_5_ms=came, less_comes_in=bool(came["after"] < came["before"]))
words["suction_or_floor"] = "no sign" if P["after"]["at_the_floor"] <= 0.01 * P["after"]["particles"] and abs(P["after"]["chance_that_oil_that_leaves_has_the_higher_pressure"] - 0.5) < 0.1 else "a sign"
record2 = json.loads((raw81 / "both_2mm/record.json").read_text())

# ---- 4 mm
stored = sorted((raw81 / "both_4mm").glob("state_*.bin"))
same = sum((own / "both_4mm" / f.name).read_bytes() == f.read_bytes() for f in stored)
rec = json.loads((own / "both_4mm/record.json").read_text())
b4, a4 = means["4mm"]["before"]["fixed"], means["4mm"]["after"]["fixed"]
coarse = dict(states_of_m1_081_repeated=[same, len(stored)], stopped=rec["stopped"], excluded=rec["ledger"]["excluded"], cover_before=b4, cover_after=a4, ratio=num(a4 / b4), loss_also_appears=bool(a4 / b4 <= 0.85), losses=losses(four, T4, BEFORE),
              torque_nm={n: num(mean([-q[2] for q in rec["disk"] if w[0] <= q[0] <= w[1]])) for n, w in (("before", BEFORE), ("after", AFTER))}, level_repeats_the_curve=shifted(four, T4))

# ---- later states
turns = []
end = len(two.t) - 1
for k in range(end, 33 + 11, -12):
    s = range(k - 11, k + 1)
    turns.insert(0, dict(from_s=num(two.t[s[0]]), to_s=num(two.t[s[-1]]), cover=num(rim2[s].mean()), trend_per_turn=num(np.polyfit(two.t[s], rim2[s], 1)[0] * 0.06), real_arc=num(mean([T2[i]["real"] for i in s])), level_at_entry_mm=num(mean([T2[i]["down_mm"] for i in s])), left_mean_mm=num(mean([T2[i]["left_mean_mm"] for i in s]))))
settles = abs(turns[-1]["cover"] - turns[-2]["cover"]) < 0.05 and all(abs(q["trend_per_turn"]) <= 0.05 for q in turns[-2:])
falls = all(a["cover"] - b["cover"] > 0.02 for a, b in zip(turns, turns[1:]))
digest = lambda files: hashlib.sha256("".join(hashlib.sha256(f.read_bytes()).hexdigest() + "\n" for f in files).encode()).hexdigest()

edges = np.arange(-180, 181, 15)
profile = lambda r, w: [num(mean([cover(r.x[i], r.dp, a, b) for i in r.at(*w)])) for a, b in zip(edges[:-1], edges[1:])]
out = dict(note="LLM-built. Rules: RULES.md. Heights in mm against the level at rest; cover as a share of a full layer. No flow is compared with the measurement.",
    premises=dict(cover_per_50_ms=fifty, published=PUBLISHED, followed=followed), windows_s=dict(before=BEFORE, before_short=SHORT, after=AFTER), means=means, share_of_the_loss_explained=L, words=words,
    wet_again_per_10_degrees_from_the_real_entry={n: [num(v) for v in rewet(two, T2, w)] for n, w in (("before", BEFORE), ("after", AFTER))}, only_the_level_changes=shifted(two, T2),
    cover_by_angle=dict(from_degrees=edges[:-1].tolist(), before=profile(two, BEFORE), after=profile(two, AFTER), before_4mm=profile(four, BEFORE), after_4mm=profile(four, AFTER)), books_percent_of_a_full_layer_per_5_ms=B, forces=P,
    oil_of_the_entry_side=[moved(*w) for w in ((0.05, 0.10), (0.10, 0.165), (0.165, 0.23), (0.23, 0.295))], torque_2mm_nm={n: num(mean([-q[2] for q in record2["disk"] if w[0] <= q[0] <= w[1]])) for n, w in (("before", BEFORE), ("after", AFTER))}, run_4mm=coarse,
    later=dict(up_to_s=num(two.t[-1]), turns=turns, word="settles" if settles else "falls on" if falls else "cannot be told"),
    series=dict(columns=["t_s", "cover", "cover_real_arc", "level_at_entry_mm", "left_mean_mm"], rows=[[num(q["t"]), num(q["fixed"]), num(q["real"]), num(q["down_mm"]), num(q["left_mean_mm"])] for q in T2[16:]]),
    sha256_of_the_list_of_state_digests=dict(m1_081_2mm=digest(two.files[:61]), m1_085=digest(two.files[61:]), m1_086_4mm=digest(four.files)))
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
if __name__ == "__main__":
    import pictures
    pictures.draw(here, two, four, T2, T4, out)
