#!/usr/bin/env python3
"""Analysis of M1-088 by RULES.md: analyse.py RAW RAW_OF_M1_081 M1_073_RAW M1_065_RAW M1_064_RAW M1_062_RAW M1_056_RAW WALLS_2MM -> summary.json, level.png, bath.png. LLM-built.
Every measure is a function of validation/runs/M1-086/analyse.py or M1-081/analyse.py, read from there and not copied. Both runs are read the same way, and the numbers of M1-081 have to be the published ones."""
import hashlib, json, pathlib, sys
import numpy as np

raw, raw81, r73, *old, walls = (pathlib.Path(a).resolve() for a in sys.argv[1:9])
here = pathlib.Path(__file__).resolve().parent
KEY, TABLE, MEANT = "both_2mm", (0.50, 0.43), (-6.0, -2.0)                              # cover; mm against 78 mm


def cut(code, start, end):
    """The part of a script from one line to another, each of which must be there once."""
    assert code.count(end) == 1 and (start is None or code.count(start) == 1), (start, end)
    code = code.split(end)[0]
    return code if start is None else start + code.split(start)[1]


# ---- the limits of M1-081
code = (here.parent / "M1-081/analyse.py").read_text()
L = {"__file__": str(here.parent / "M1-081/x.py")}
keep, sys.argv = sys.argv, ["x", str(raw81), str(r73), *map(str, old), str(walls)]
exec(cut(code, None, "\ncheck = same_run("), L)
judged = cut(code, "\n# ---- limits\n", "\n# ---- the excluded oil\n")


def limits(where, level):
    L["A"]["A"]["LEVEL"]["2mm"] = level                                                 # only for the hydrostatic pressure of the bath
    run, rec = L["read"](where, KEY)
    L["centre"]("2mm")
    L.update(new=where, run=run, rec=rec, n0=rec["initial_particles"], l=rec["ledger"])
    exec(judged, L)
    b, n, at = run["bath"], rec["ledger"], [q[0] * rec["dt_s"] for q in rec["excluded"]]
    return rec, run, dict(stopped=rec["stopped"], end_time_s=rec["end_time_s"], met=L["met"], filled_mean_last=[run["filled"]["all"], run["filled_last"]["all"]], dipped_rim_from_0_10_s_mean_last=[run["parts"][q]["rim_dipped"] for q in ("mean", "last")],
        torque_nm=run["torque_nm"], oil_at_the_window_mL=run["at_window_mL"], deepest_in_a_wall_spacings={k: v["deepest_spacings"] for k, v in run["in_walls"].items()}, clumps_near_the_disk=L["near"], spread_worst=b["spread_worst"], false_pressure_pa=dict(mean=b["false_mean_pa"], scatter=b["false_scatter_pa"]),
        excluded=dict(particles=n["excluded"], of=rec["initial_particles"], share=L["num"](n["excluded"] / rec["initial_particles"], 3), first_at_s=L["num"](min(at)) if at else None, last_at_s=L["num"](max(at)) if at else None, by_50_ms=[sum(a < t <= a + 0.05 for t in at) for a in (0.1, 0.15, 0.2, 0.25)]),
        balance_exact=rec["initial_particles"] + n["emitted"] == n["active"] + n["captured"] + n["drained"] + n["excluded"] and rec["ledger_closes_every_step"], device_time_h=L["num"](rec["elapsed_s"] / 3600, 3))


rec_new, run_new, lim_new = limits(raw, 0.084)
rec_old, run_old, lim_old = limits(raw81, 0.078)
known = json.loads((here.parent / "M1-081/summary.json").read_text())
assert json.loads(json.dumps(run_old)) == known["run_2mm"] and lim_old["met"] == known["verdict"]["met"]

# ---- cover, level and books of M1-086
code = (here.parent / "M1-086/analyse.py").read_text()
sys.path.insert(0, str(here.parent / "M1-086"))
M = {"__file__": str(here.parent / "M1-086/x.py")}
sys.argv = ["x", str(raw81), "unused", "0", str(raw), str(walls), str(walls)]
exec(cut(code, None, "\ntwo = Run("), M)
M.update(BEFORE=(0.10, 0.145), SHORT=(0.12, 0.145), AFTER=(0.165, 0.30))
exec(cut(code, "# ---- measure, level, entry, inside", "\nT2, T4 = rows(two)"), M)
exec(cut(code, "# ---- how the rim gets wet again", "\ndef shifted("), M)
exec(cut(code, "# ---- oil that comes and goes", "\ndef forces("), M)
sys.argv = keep
num, mean = M["num"], M["mean"]
WINDOWS = dict(before=M["BEFORE"], after=M["AFTER"])


def reading(where, rec):
    r = M["Run"](sorted(where.glob(f"{KEY}/state_*.bin"))[:61], 0.002, 0.1384)
    t = M["rows"](r)
    M["two"], M["link"] = r, [M["partner"](r.a[i], r.a[i + 1], r.t[i + 1] - r.t[i]) for i in range(len(r.t) - 1)]
    return r, t, dict(
        means={n: M["over"](r, t, w) for n, w in WINDOWS.items()},
        cover_per_turn=[dict(from_s=num(a), to_s=num(a + 0.055), cover=num(mean([t[i]["fixed"] for i in r.at(a, a + 0.055)]))) for a in (0.125, 0.185, 0.245)],
        wet_again_per_10_degrees_from_the_real_entry={n: [num(v) for v in M["rewet"](r, t, w)] for n, w in WINDOWS.items()},
        books_percent_of_a_full_layer_per_5_ms={n: {q: M["books"](w, *arc) for q, w in WINDOWS.items()} for n, arc in dict(dipped_arc=(-M["REST"], M["REST"]), first_part=(-M["REST"], -14)).items()},
        torque_nm={n: num(mean([-q[2] for q in rec["disk"] if w[0] <= q[0] <= w[1]])) for n, w in WINDOWS.items()})


r_old, t_old, was = reading(raw81, rec_old)
pub = json.loads((here.parent / "M1-086/summary.json").read_text())
assert all(was["means"][n] == pub["means"]["2mm"][n] and was["wet_again_per_10_degrees_from_the_real_entry"][n] == pub["wet_again_per_10_degrees_from_the_real_entry"][n] and was["torque_nm"][n] == pub["torque_2mm_nm"][n] for n in WINDOWS)
assert all(was["books_percent_of_a_full_layer_per_5_ms"][n] == pub["books_percent_of_a_full_layer_per_5_ms"][n] for n in ("dipped_arc", "first_part"))
r_new, t_new, now = reading(raw, rec_new)

# ---- answer
cover, down = now["means"]["after"]["fixed"], now["means"]["after"]["down_mm"]
whole = not rec_new["stopped"]
exact = mean([t_new[i]["fixed"] for i in r_new.at(*M["AFTER"])])
word = "cannot be told, the run stopped" if not whole else "the level decides" if exact >= TABLE[0] else "the level does not decide" if exact <= TABLE[1] else "both"
height = mean([t_new[i]["down_mm"] for i in r_new.at(*M["AFTER"])])
answer = dict(cover=cover, word=word, close_to_a_border=bool(min(abs(exact - b) for b in TABLE) < 0.03), surface_at_the_entry_mm_against_78_mm=down, meant=MEANT, the_rim_entered_at_about_the_old_height=bool(MEANT[0] <= height <= MEANT[1]))

# ---- added after the result, no role in the word
meant = [i for i in r_new.at(*M["AFTER"]) if MEANT[0] <= t_new[i]["down_mm"] <= MEANT[1]]
loss = mean([t_old[i]["fixed"] for i in r_old.at(*M["BEFORE"])]) - mean([t_old[i]["fixed"] for i in r_old.at(*M["AFTER"])])
gain = exact - mean([t_old[i]["fixed"] for i in r_old.at(*M["AFTER"])])
late = r_new.at(0.22, 0.30)
added = dict(states_with_the_surface_in_the_meant_band=dict(states=len(meant), cover=num(mean([t_new[i]["fixed"] for i in meant]))), from_0_22_s=dict(cover=num(mean([t_new[i]["fixed"] for i in late])), surface_mm=num(mean([t_new[i]["down_mm"] for i in late]))),
             cover_gained=num(gain), share_of_the_old_loss=num(gain / loss), surface_higher_than_in_m1_081_mm=num(height - mean([t_old[i]["down_mm"] for i in r_old.at(*M["AFTER"])])))

changed = json.loads(json.dumps(rec_new["case"]))
assert changed.pop("fill_height_m") == 0.084
same = json.loads(json.dumps(rec_old["case"]))
same.pop("fill_height_m")
assert changed == same and rec_new["dt_s"] == rec_old["dt_s"] and rec_new["code_revision"] == rec_old["code_revision"]
out = dict(note="LLM-built. Rules: RULES.md. One run. Heights in mm against 78 mm, the old level at rest, in both runs, but left_mean_mm and right_mean_mm against the start of the same run; raised_mL is oil above 78 mm, in the new run also the extra 6 mm; angles are those of that level; cover as a share of a full layer. No flow is compared with the measurement. Diagnosis: 84 mm is not the published fill.",
    answer=answer, added_after_the_result=added, only_the_fill_height_differs=True, published_numbers_of_m1_081_and_m1_086_repeated=True, windows_s=WINDOWS, fill_84_mm=now, fill_78_mm_m1_081=was, limits_for_information=dict(fill_84_mm=lim_new, fill_78_mm_m1_081=lim_old),
    series=dict(columns=["t_s", "cover_84", "cover_78", "surface_at_the_entry_84_mm", "surface_at_the_entry_78_mm"], rows=[[num(a["t"]), num(a["fixed"]), num(b["fixed"]), num(a["down_mm"]), num(b["down_mm"])] for a, b in zip(t_new, t_old)]),
    raw_sha256_record=hashlib.sha256((raw / KEY / "record.json").read_bytes()).hexdigest())
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(dict(answer=answer, added=added, new=now["means"]["after"], old=was["means"]["after"], turns=[now["cover_per_turn"], was["cover_per_turn"]], torque=[now["torque_nm"], was["torque_nm"]], limits=out["limits_for_information"]), indent=1))

# ---- pictures
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

INK, MUTED, BLUE, RED = "#52514e", "#8b8a84", "#257de0", "#c0392b"
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})
fig, ax = plt.subplots(3, 1, figsize=(9, 9), constrained_layout=True, sharex=True)
smooth = lambda q: np.convolve(q, np.ones(15) / 15, "valid")
for rows, rec, style in ((t_old, rec_old, dict(color=MUTED, ls="--", label="78 mm of oil (M1-081)")), (t_new, rec_new, dict(color=BLUE, label="84 mm of oil (this run)"))):
    late = [q for q in rows if q["t"] > 0.04]
    t = [1e3 * q["t"] for q in late]
    ax[0].plot(t, [100 * q["fixed"] for q in late], lw=2, **style)
    ax[1].plot(t, [q["down_mm"] for q in late], lw=2, **style)
    d = np.array([[q[0], -q[2]] for q in rec["disk"]])
    ax[2].plot(1e3 * smooth(d[:, 0]), smooth(d[:, 1]), lw=2, **style)
ax[0].axhline(50, color=RED, lw=1, ls=":")
ax[0].axhline(43, color=RED, lw=1, ls=":")
ax[1].axhspan(*MEANT, color=MUTED, alpha=0.2, lw=0)
for a in ax:
    a.axvspan(165, 300, color=MUTED, alpha=0.08, lw=0)
ax[0].set(ylabel="rim covered, same arc\nin both runs [%]", ylim=(0, None), title="light grey: time that is read; red: 50 and 43 %", xlim=(40, 302))
ax[1].set(ylabel="oil surface beside the rim where\nit enters, against 78 mm [mm]", title="grey band: where the surface was meant to be")
ax[2].set(ylabel="torque on the disk [N m]", ylim=(0, None), xlabel="time [ms] (full speed from 100)")
ax[0].legend(frameon=False, loc="lower right", fontsize=9)
for a in ax:
    a.title.set_fontsize(9)
fig.savefig(here / "level.png", dpi=100)

fig, ax = plt.subplots(2, 1, figsize=(9, 8), constrained_layout=True, sharex=True)
for k, r, name, rest in ((ax[0], r_old, "78 mm of oil (M1-081)", -60.4), (ax[1], r_new, "84 mm of oil (this run)", -54.4)):
    i = int(np.argmin(np.abs(r.t - 0.28)))
    q, v = 1e3 * r.x[i], r.a[i][:, 3:6]
    c = np.abs(q[:, 2]) < 2
    k.add_patch(Circle((0, 0), 80.5, fc="#d9d8d1", ec=INK, lw=1.2, zorder=0))
    dots = k.scatter(q[c, 0], q[c, 1], c=np.linalg.norm(v[c], axis=1), s=7, cmap="Blues", vmin=-2, vmax=9, linewidths=0.15, edgecolors=MUTED)
    k.axhline(rest, color=RED, lw=1, ls=":")
    k.set(aspect="equal", xlim=(-134, 130), ylim=(-140, -20), ylabel="above the axis [mm]", title=f"{name}, {1e3 * r.t[i]:.0f} ms")
ax[1].set(xlabel="from the axis [mm]; the rim enters the oil on the left; red: level at rest")
fig.colorbar(dots, ax=ax, label="speed [m/s]", shrink=0.5)
fig.savefig(here / "bath.png", dpi=80)
