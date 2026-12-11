"""Two-body figure: initial state (mid-z slice) with the body walls at the end pose, and the run history."""
import json, math, os, subprocess, sys
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
here = os.path.dirname(os.path.abspath(__file__))
rec = json.load(open(f"{here}/two_body_run_record.json"))
pass
s = rec["scene"]; case = rec["case"]
fig, (a, b) = plt.subplots(1, 2, figsize=(12, 4.2))
H = case["housing"]["size_m"]
a.add_patch(plt.Rectangle((0, 0), H[0], H[1], fill=False, color="k"))
a.add_patch(plt.Rectangle((0, 0), H[0], case["fill_height_m"], color="#9ecae1", alpha=.6, label="liquid at t = 0"))
for body, pose in zip(case["bodies"], s["body_poses"]):
    sh = body["shape"]; th = pose["angle_rad"]
    if "gear" in sh:
        g = sh["gear"]; c = g["centre_m"]; n = g["teeth"]; pts = []
        for k in range(720):
            t = 2 * math.pi * k / 720; pitch = 2 * math.pi / n; phi = abs(t - round(t / pitch) * pitch)
            r = min(max(0.5 * g["tooth_width_m"] / math.sin(phi) if phi else 1e9, g["root_radius_m"]), g["tip_radius_m"])
            pts.append((c[0] + r * math.cos(t + th), c[1] + r * math.sin(t + th)))
        a.add_patch(plt.Polygon(pts, color="#636363", label=f"{body['label']} at end ({pose['revolutions']:+.2f} rev)"))
    else:
        cy = sh["cylinder"]; c = cy["centre_m"]
        a.add_patch(plt.Circle(c[:2], cy["radius_m"], color="#bdbdbd", label=f"{body['label']} at end ({pose['revolutions']:+.2f} rev)"))
        a.plot([c[0], c[0] + cy["radius_m"] * math.cos(th)], [c[1], c[1] + cy["radius_m"] * math.sin(th)], "k-")
a.set_xlim(-.005, H[0] + .005); a.set_ylim(-.005, H[1] + .005); a.set_aspect("equal"); a.legend(fontsize=7, loc="upper center"); a.set_title("two_gears.json: bodies at end pose (marker on cylinder)")
hist = s["history"]; t = [h[0] for h in hist]
b.plot(t, [h[1] for h in hist], label="max |u| [m/s]")
b.plot(t, [h[2][1] for h in hist], label="moving bodies F_y [N]")
b.set_xlabel("t [s]"); b.legend(); b.set_title(f"revision {rec['code_revision'][:7]}, pass = {s['acceptance']['pass']}")
fig.tight_layout(); fig.savefig(f"{here}/two_body.png", dpi=110)
