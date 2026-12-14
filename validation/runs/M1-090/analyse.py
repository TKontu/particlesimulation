#!/usr/bin/env python3
"""analyse.py RAW_OF_M1_085/long RAW BUDGET_STATES.json BUDGET_PAIRS.json BUDGET_VARIANTS.json -> summary.json, drift.png. LLM-built.
RAW holds noshift_030, noshift_035, noshift_095, nodiff_030, nodiff_095. The words are those of RULES.md."""
import json, pathlib, sys
import numpy as np
import drift as D

here = pathlib.Path(__file__).resolve().parent
long, raw = map(pathlib.Path, sys.argv[1:3])
stored, pairs, variants = (json.loads(pathlib.Path(a).read_text()) for a in sys.argv[3:6])
STRETCH = dict(early=(0.30, 0.40, "030"), late=(0.95, 1.00, "095"), third_run=(0.40, 0.50, "035"))
DECIDING = (("early", "between"), ("late", "deep"))
TERMS = ("shift", "finite", "diffusion", "pressure", "ghost", "form", "rest", "total")
VOL = D.volumes()


def series(d, lo, hi):
    out = []
    for p in sorted(d.glob("state_*.bin")):
        if lo - 1e-4 <= np.frombuffer(p.read_bytes()[8:16], "<f8")[0] <= hi + 1e-4:
            t, a = D.F.state(p)
            out.append((t, D.measure(a, VOL)))
    return out


def slope(t, y):
    """Percent per second and the error of the slope."""
    t, y = np.array(t), 100 * np.array(y)
    s, c = np.polyfit(t, y, 1)
    e = y - s * t - c
    return float(s), float(e.std(ddof=2) / np.sqrt(((t - t.mean()) ** 2).sum()))


def mean(rows, s, k):
    return float(np.mean([r[s][k] for r in rows]))


def cut(rows, lo, hi):
    return [r for r in rows if lo - 1e-4 <= r["t_s"] <= hi + 1e-4]


base_budget = stored["long"]
out = dict(runs={}, slopes={}, budget={}, where={}, words={})
ser = {}
for w, (lo, hi, tag) in STRETCH.items():
    sets = {"stored": long} | {n: raw / f"{n}_{tag}" for n in ("noshift", "nodiff") if (raw / f"{n}_{tag}/record.json").exists()}
    out["slopes"][w] = {}
    for n, d in sets.items():
        q = ser[w, n] = series(d, lo, hi)
        b = cut(base_budget if n == "stored" else variants[f"{n}_{tag}"], lo, hi)
        t = [r[0] for r in q]
        assert len(q) == len(b) and len(q) >= 3, (w, n, len(q), len(b))
        row = out["slopes"][w][n] = dict(states=len(q), from_s=t[0], to_s=t[-1])
        for s in D.SETS:
            v, e = slope(t, [r[1][s]["gap"] for r in q])
            p, pe = slope(t, [1 - r[s]["S_at_points"] for r in b])
            o, oe = slope(t, [r[s]["gap_now"] / 100 for r in b])
            row[s] = dict(gap=v, error=e, by_kernel_sum_at_chance_points=p, its_error=pe, by_kernel_sum_at_particles=o, its_error_2=oe, gap_first_percent=100 * q[0][1][s]["gap"], gap_last_percent=100 * q[-1][1][s]["gap"],
                          clumps_percent_max=max(r[s]["clumps_percent"] for r in b), speed_m_s=mean(b, s, "speed_m_s"))
        if n != "stored":
            r = json.loads((d / "record.json").read_text())
            out["runs"][d.name] = dict(setting=r["resumed_from"]["setting"], steps=r["steps_done"] - r["resumed_from"]["step"], to_s=r["end_time_s"], stopped=r["stopped"], device_h=r["elapsed_s"] / 3600, taken_out=r["ledger"]["excluded"] - r["resumed_from"]["excluded"], ledger_closes=r["ledger_closes_every_step"])
    rows = cut(base_budget, lo, hi)
    out["budget"][w] = {s: {k: mean(rows, s, k) for k in TERMS} | dict(share_of_shifting=mean(rows, s, "shift") / mean(rows, s, "total"), shift_carries_oil_away=mean(rows, s, "shift_carries_away") if s in D.SETS else None,
                            grown_by_exchange_with_other_oil=slope([r["t_s"] for r in rows], [r[s]["gap_now"] / 100 for r in rows])[0] - mean(rows, s, "total")) for s in rows[0] if s != "t_s"}
whole = base_budget
for s in ("by_the_disk", "deep_rim", "deep_floor", "deep_far", "skin_of_the_walls", "all_low"):
    made = np.mean([r[s]["n"] * r[s]["shift"] for r in whole])
    out["where"][s] = dict(share_of_the_oil=mean(whole, s, "n") / mean(whole, "all_low", "n"), shift_percent_per_s=mean(whole, s, "shift"), share_of_all_thinning_by_shift=float(made / np.mean([r["all_low"]["n"] * r["all_low"]["shift"] for r in whole])))
for d, rows in pairs.items():
    out["budget"]["device_steps " + d] = dict(steps=len(rows), largest_rest=max(abs(r[s]["rest"]) for r in rows for s in D.SETS), **{s: {k: mean(rows, s, k) for k in TERMS} for s in ("between", "deep", "by_the_disk", "all_low")})

for n, terms in (("noshift", ("shift",)), ("nodiff", ("diffusion",))):
    got = []
    for w, s in DECIDING:
        a, b = out["slopes"][w]["stored"][s], out["slopes"][w].get(n, {}).get(s)
        bud = sum(out["budget"][w][s][k] for k in terms) / out["budget"][w][s]["total"]
        r = dict(stretch=w, place=s, stored=a["gap"], share_in_the_budget=bud)
        if b:
            err = 2 * float(np.hypot(a["error"], b["error"]))
            r |= dict(variant=b["gap"], change=a["gap"] - b["gap"], smallest_change_that_counts=err, seen=abs(a["gap"] - b["gap"]) > err, share_in_the_run=(a["gap"] - b["gap"]) / a["gap"], range_of_the_share=[(a["gap"] - b["gap"] + q * err) / a["gap"] for q in (-1, 1)],
                      decides=bool(abs(a["gap"] - b["gap"]) > err or 0.25 * a["gap"] > err), clumps_percent=b["clumps_percent_max"])
        got.append(r)
    f = [x for r in got for x in (r.get("share_in_the_run"), r["share_in_the_budget"])]
    ok = None not in f and all(r["decides"] for r in got) and all(r["clumps_percent"] <= 5 for r in got)
    word = "cannot be told" if not ok else "drives the drift" if min(f) >= 0.5 else "contributes" if min(f) >= 0.25 else "holds it back" if max(f) <= -0.25 else "not a cause" if max(map(abs, f)) < 0.25 else "cannot be told"
    out["words"][n] = dict(word=word, numbers=got)

a, b = (out["slopes"]["third_run"][n]["between"] for n in ("stored", "noshift"))
out["third_run"] = dict(place="between", stretch="0.40-0.50 s", stored=a["gap"], shifting_off=b["gap"], left=b["gap"] / a["gap"], by_kernel_sum=dict(stored=a["by_kernel_sum_at_particles"], shifting_off=b["by_kernel_sum_at_particles"], left=b["by_kernel_sum_at_particles"] / a["by_kernel_sum_at_particles"]),
                        repeats_the_first_run=all((raw / "noshift_030" / p.name).read_bytes() == p.read_bytes() for p in sorted((raw / "noshift_035").glob("state_*.bin")) if (raw / "noshift_030" / p.name).exists()))

r4 = lambda v: float(f"{v:.4g}") if isinstance(v, float) else {k: r4(x) for k, x in v.items()} if isinstance(v, dict) else [r4(x) for x in v] if isinstance(v, (list, tuple)) else v
(here / "summary.json").write_text(json.dumps(r4(dict(note="LLM-built, not expert-reviewed. Rates in percent per second; plus = particles further apart than the carried density says.", **out)), indent=1) + "\n")
print(json.dumps(r4(dict(out["words"], third=out["third_run"])), indent=1))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
COL = dict(stored="#444444", noshift="#1f77b4", nodiff="#e07b00")
LAB = dict(stored="stored run", noshift="shifting off", nodiff="density diffusion off")
fig, ax = plt.subplots(1, 3, figsize=(13, 4.2), gridspec_kw=dict(width_ratios=(1, 1, 1.15)))
for a, (w, s), title in zip(ax, DECIDING, ("Between disk and tank, from 0.30 s", "Whole deep bath, from 0.95 s")):
    for n in LAB:
        if (w, n) in ser:
            q = ser[w, n] + (ser.get(("third_run", n), []) if w == "early" else [])
            t, y = [r[0] for r in q], [100 * r[1][s]["gap"] for r in q]
            a.plot(t, y, "o-", ms=3.5, lw=1.8, color=COL[n], label=LAB[n])
    a.set(title=title, xlabel="time [s]", ylabel="oil thinner than the solver thinks [%]")
    a.grid(alpha=0.25)
ax[0].legend(frameon=False)
ax[1].ticklabel_format(useOffset=False)
names = dict(shift="shifting", pressure="pressure part", diffusion="density diffusion", ghost="no-slip walls", finite="time step", form="form of the rate")
for k, (w, c) in enumerate((("early", "#9ecae1"), ("late", "#1f77b4"))):
    v = [out["budget"][w]["all_low"][n] for n in names]
    y = np.arange(len(names)) + (k - 0.5) * 0.36
    ax[2].barh(y, v, 0.34, color=c, label={"early": "0.30-0.40 s", "late": "0.95-1.00 s"}[w])
    for yy, x in zip(y, v):
        ax[2].text(max(x, 0) + 0.04, yy, f"{x:.2f}", va="center", fontsize=8)
ax[2].set_yticks(range(len(names)), names.values())
ax[2].invert_yaxis()
ax[2].axvline(0, color="k", lw=0.8)
ax[2].set(title="What each term does, all oil below 50 mm", xlabel="% per second (plus: thinner)")
ax[2].legend(frameon=False, loc="lower right")
fig.tight_layout()
fig.savefig(here / "drift.png", dpi=110, metadata=dict(Software=None))
