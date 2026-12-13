"""M1-024 figure: largest pool demand per case on the default layout, as entries per particle. usage: plot.py"""
import json, os
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
here = os.path.dirname(os.path.abspath(__file__))
d = json.load(open(f"{here}/comparison.json"))["default_runs"]
rows = [("Couette, full", "couette_default"), ("dam break, pair walls, full", "dam_default"), ("dam break, Adami walls, to 0.4 s", "dam_adami_default"),
        ("hydrostatic tank, full", "hydrostatic_default"), ("gear sump 0.5 mm, 27 mm fill, to 0.1 s", "cover_gear_sump_collector_dp05_27"), ("tank drain 55 mL/s, to flooding", "tank_default"),
        ("two gears, full", "two_gears_default"), ("gear sump 1 mm f32, 19 mm fill, full", "gear19_f32_default")]
rows = [(n, d[k]["neighbour_pool"]) for n, k in rows if d.get(k, {}).get("neighbour_pool")]
rows.sort(key=lambda r: r[1]["max_demand_per_particle"])
fig, ax = plt.subplots(figsize=(8, 3.6))
v = [p["max_demand_per_particle"] for _, p in rows]
ax.barh([n for n, _ in rows], v, color="#2a78d6", height=0.6)
for i, x in enumerate(v): ax.text(x + 1.5, i, f"{x:.1f}", va="center", fontsize=9, color="#333333")
ax.axvline(128, color="#333333", lw=1.5); ax.text(126.5, -0.75, "default pool, 128", ha="right", va="center", fontsize=9, color="#333333")
ax.set_xlim(0, 135); ax.set_ylim(-1.1, len(rows) - 0.5); ax.set_xlabel("largest demand, entries per particle (incl. walls, empty slots)")
ax.spines[["top", "right"]].set_visible(False); ax.grid(axis="x", color="#dddddd", lw=0.6); ax.set_axisbelow(True)
fig.tight_layout(); fig.savefig(f"{here}/pool_demand.png", dpi=110)
