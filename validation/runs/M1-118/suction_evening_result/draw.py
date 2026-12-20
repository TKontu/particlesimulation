#!/usr/bin/env python3
"""Release times of the film and the last saved layer, with and without the option (M1-118). LLM-built, not expert-reviewed. draw.py RAW: the raw output of the check;
writes film.png. Run by hand for the notes. The slices.png of the film runs in RAW carry the planned end (1.25 s) as their time; here it is the time of the stop."""
import json, pathlib, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE, RAW = pathlib.Path(__file__).resolve().parent, pathlib.Path(sys.argv[1])
BLUE, GREY, INK = "#2a7de1", "#8a8a84", "#4a4a48"
plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "axes.edgecolor": "#b9b9b0", "figure.facecolor": "#fcfcfa", "axes.facecolor": "#fcfcfa"})
r = json.loads((HERE / "summary.json").read_text())
fig, ax = plt.subplots(1, 3, figsize=(14, 4.6), gridspec_kw={"width_ratios": [1.15, 1, 1]})
a = ax[0]
for x, (name, label) in enumerate((("thin", "4 mm"), ("roll_2mm", "2 mm"), ("roll_1mm", "1 mm"))):
    for k, start in enumerate(("079", "080", "081")):
        at = x + 0.22 * (k - 1)
        a.plot([at, at], [r["recorded_s"][f"{name}_{start}"], r["film_runs"][f"{name}_{start}_with"]["first_thrown_off_s"]], color="#d5d5cc", lw=2, zorder=1)
        a.scatter(at, r["recorded_s"][f"{name}_{start}"], color=GREY, marker="s", s=38, zorder=2, label="without the option" if x == k == 0 else None)
        a.scatter(at, r["film_runs"][f"{name}_{start}_with"]["first_thrown_off_s"], color=BLUE, s=42, zorder=2, label="with the option" if x == k == 0 else None)
a.axhline(1.25, color=INK, lw=1, ls="--")
a.text(2.4, 1.22, "a film that holds: no oil off by 1.25 s", ha="right", va="top")
a.set(xticks=range(3), xticklabels=["4 mm", "2 mm", "1 mm"], xlabel="particle spacing (three starts each)", ylabel="first oil off the film [s]", ylim=(0, 1.35), title="When the film lets go")
a.legend(frameon=False, loc="lower left")
for b, side in zip(ax[1:], ("without", "with")):
    d = RAW / f"roll_1mm_080_{side}"
    p = np.fromfile(next((d / "watch").glob("state_*.bin")), "<f4")[4:].reshape(-1, 7)      # after 16 bytes of header
    q = r["film_runs"][d.name]
    b.scatter(1000 * p[:, 0], 1000 * p[:, 1], s=1.2, color=BLUE, linewidths=0)
    b.set(aspect="equal", xlabel="x [mm]", xlim=(20, 220), ylim=(0, 215), title=f"{side} the option, 1 mm, at {q['end_s']:.2f} s:\n{q['thrown_off']} of {q['particles']} thrown off, first at {q['first_thrown_off_s']:.2f} s")
ax[1].set_ylabel("y [mm]")
for b in ax:
    b.spines[["top", "right"]].set_visible(False)
fig.tight_layout()
fig.savefig(HERE / "film.png", dpi=100)
for n, q in r["film_runs"].items():
    print(n, q["particles"], q["thrown_off"], round(q["first_thrown_off_s"], 4), round(q["end_s"], 4), str(q["stopped_by_the_program"])[:60])
