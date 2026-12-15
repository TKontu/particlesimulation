#!/usr/bin/env python3
"""Analysis for M1-098 by RULES.md:
  python3 analyse.py RAW_DIR M1_097_RAW_DIR M1_087_RAW_DIR M1_094_RAW_DIR
  -> summary.json, diagnosis.png, raw_sha256.txt

LLM-built (R26/A28 executor), not expert-reviewed.
Reuses exact M1-068/M1-064 splash metric definitions and M1-097 guard backstop definitions."""
import csv, hashlib, json, math, os, pathlib, struct, subprocess, sys, tempfile
import numpy as np

if len(sys.argv) != 5:
    sys.exit("usage: analyse.py RAW_DIR M1_097_RAW_DIR M1_087_RAW_DIR M1_094_RAW_DIR")

raw = pathlib.Path(sys.argv[1]).resolve()
r97 = pathlib.Path(sys.argv[2]).resolve()
r87 = pathlib.Path(sys.argv[3]).resolve()
r94 = pathlib.Path(sys.argv[4]).resolve()
here = pathlib.Path(__file__).resolve().parent
root = here.parents[2]

# Load exact M1-068 / M1-064 splash metric definitions from git (read-only).
sys.path.insert(0, str(here.parent / "M1-068"))
code68 = subprocess.run(
    ["git", "show", "2d893c0:validation/runs/M1-068/analyse.py"],
    cwd=here, check=True, capture_output=True, text=True,
).stdout
A = {"__file__": str(here.parent / "M1-068/x.py")}
with tempfile.NamedTemporaryFile(suffix=".bin") as dummy_walls:
    keep, sys.argv = sys.argv, ["x", str(raw), str(r97), str(r97), str(r97), str(r97), dummy_walls.name]
    exec(code68.split("\nKEYS = dict(")[0], A)
    sys.argv = keep

read, judge, centre, g, F, num, state, files = (
    A[k] for k in "read judge centre g F num state files".split()
)
tree = g["cKDTree"]


def clumps_near_disk(a, dp):
    s, out, _ = g["regions"](a[:, :3], dp)
    near = out & (s < 2 * dp)
    if not near.any():
        return 0.0
    d = tree(a[:, :3]).query(a[:, :3], 2)[0][:, 1] < 0.5 * dp
    return float(d[near].mean())


def solid_tank_depth(pos, rec, dp):
    """Deepest oil inside collector_tank box EXCLUDING the open window mouth."""
    box = rec["case"]["bodies"][1]["shape"]["box"]
    c = np.array(box["centre_m"], float)
    hs = 0.5 * np.array(box["size_m"], float)
    lo, hi = c - hs, c + hs
    win = rec["case"]["circulation"]["window"]
    wc = np.array(win["centre_m"], float)
    wh = np.array(win["half_extents_m"], float)
    # Inside collector tank box:
    d_box = np.minimum(pos - lo, hi - pos)
    inside = np.all(d_box > 0.0, axis=1)
    if not inside.any():
        return 0, 0.0
    p_in = pos[inside]
    # Exclude window opening: y in [wc[1]-wh[0], wc[1]+wh[0]], z in [wc[2]-wh[1], wc[2]+wh[1]]
    in_win = (
        (p_in[:, 1] >= wc[1] - wh[0]) & (p_in[:, 1] <= wc[1] + wh[0]) &
        (p_in[:, 2] >= wc[2] - wh[1]) & (p_in[:, 2] <= wc[2] + wh[1])
    )
    solid = p_in[~in_win]
    if len(solid) == 0:
        return 0, 0.0
    depth = np.min(np.minimum(solid - lo, hi - solid), axis=1) / dp
    return int(len(solid)), float(depth.max())


def guard_summary(rec):
    wmg = rec.get("wall_map_guard")
    if not wmg:
        return None
    n0 = rec["initial_particles"]
    steps_done = max(int(rec["steps_done"]), 1)
    groups = rec.get("wall_groups", ["housing", "disk", "collector_tank"])
    ng = len(groups)
    uses_total = int(wmg["uses"])
    ever = int(wmg["liquid_particles_ever_put_back"])
    most_one = int(wmg.get("most_uses_of_one_particle") or 0)
    totals = wmg["totals"]
    guard_imp_mags = [float(np.linalg.norm(t["impulse_n_s"])) for t in totals]
    guard_imp_sum = float(sum(guard_imp_mags))
    lbg = rec.get("loads_by_group", [])
    t_l = np.array([row[0] for row in lbg], float)
    f_l = np.array([row[1] for row in lbg], float)
    wall_imp_mags = [
        float(np.linalg.norm(np.trapezoid(f_l[:, gi, :], t_l, axis=0))) if len(t_l) >= 2 else 0.0
        for gi in range(ng)
    ]
    wall_imp_sum = float(sum(wall_imp_mags))
    imp_share = guard_imp_sum / wall_imp_sum if wall_imp_sum > 0 else float("nan")
    disk_imp_share = guard_imp_mags[1] / wall_imp_mags[1] if ng > 1 and wall_imp_mags[1] > 0 else None
    dp = rec["case"]["spacing_m"]
    disk_u = int(totals[1]["uses"]) if ng > 1 else 0
    hous_u = int(totals[0]["uses"]) if ng > 0 else 0
    tank_u = int(totals[2]["uses"]) if ng > 2 else 0
    moved_total = float(sum(t["moved_m"] for t in totals))
    return dict(
        uses=uses_total,
        uses_per_step=num(uses_total / steps_done, 4),
        uses_per_step_percent=num(100.0 * uses_total / (steps_done * n0), 4),
        ever_put_back=ever,
        ever_put_back_percent=num(100.0 * ever / n0, 4),
        most_uses_of_one_particle=most_one,
        disk_uses=disk_u,
        housing_uses=hous_u,
        tank_uses=tank_u,
        impulse_percent=num(100.0 * imp_share, 4),
        disk_only_impulse_percent=num(100.0 * disk_imp_share, 4) if disk_imp_share is not None else None,
        mean_moved_spacings=num((moved_total / uses_total) / dp, 4) if uses_total > 0 else 0.0,
    )


def summarise_splash_4mm(where, key):
    # Read record directly so we can handle any key name cleanly.
    rec = json.loads((where / key / "record.json").read_text())
    dp = rec["case"]["spacing_m"]
    centre("4mm")
    st_files = sorted((where / key).glob("state_*.bin"))
    tr = []
    solid_tank_max_n, solid_tank_max_d = 0, 0.0
    for p in st_files:
        t, a = state(p)
        deep = g["deepest"](a[:, :3], dp)
        sn, sd = solid_tank_depth(a[:, :3], rec, dp)
        solid_tank_max_n = max(solid_tank_max_n, sn)
        solid_tank_max_d = max(solid_tank_max_d, sd)
        tr.append(dict(
            t=t,
            rim=g["dipped"](a, dp)["rim_dipped"],
            clumps=clumps_near_disk(a, dp),
            deep={k: v[1] for k, v in deep.items()},
            deep_n={k: v[0] for k, v in deep.items()},
        ))
    late = [m for m in tr if m["t"] >= 0.1 - 1e-6] or tr[-1:]
    disk_rows = np.array([[q[0], -q[2]] for q in rec["disk"]], float)
    late_disk = disk_rows[disk_rows[:, 0] >= 0.1 - 1e-6] if len(disk_rows) else disk_rows
    torque_nm = float(late_disk[:, 1].mean()) if len(late_disk) else 0.0
    legacy_deep = {
        k: dict(
            most_particles=max(m["deep_n"][k] for m in tr),
            deepest_spacings=num(max(m["deep"][k] for m in tr), 4),
        )
        for k in ("disk", "tank", "housing")
    }
    solid_deep = dict(
        disk=legacy_deep["disk"],
        housing=legacy_deep["housing"],
        tank_solid=dict(most_particles=solid_tank_max_n, deepest_spacings=num(solid_tank_max_d, 4)),
    )
    grd = guard_summary(rec)
    return dict(
        end_time_s=num(rec["end_time_s"], 4),
        stopped=rec["stopped"],
        steps_done=int(rec["steps_done"]),
        elapsed_s=num(rec["elapsed_s"], 4),
        ms_per_step=num(1e3 * rec["elapsed_s"] / max(int(rec["steps_done"]), 1), 4),
        device_memory_mib=num(rec.get("device_memory_mib", 0.0), 4),
        excluded_particles=int(rec["ledger"]["excluded"]),
        ledger_closes_every_step=bool(rec["ledger_closes_every_step"]),
        guard=grd,
        clumps_near_disk=dict(
            mean=num(float(np.mean([m["clumps"] for m in late])), 4),
            last=num(float(tr[-1]["clumps"]), 4),
        ),
        torque_nm=num(torque_nm, 4),
        rim_dipped=dict(
            mean=num(float(np.mean([m["rim"] for m in late])), 4),
            last=num(float(tr[-1]["rim"]), 4),
        ),
        in_walls_legacy=legacy_deep,
        in_walls_solid=solid_deep,
    )


# ---- 1. 4 mm Splash Ablations vs M1-097 baseline
base4 = summarise_splash_4mm(r97, "both_4mm")
base_disk_u = base4["guard"]["disk_uses"]

ABLATION_KEYS = [
    "A1_tangent_shift",
    "A2_no_wall_suction",
    "A3_tangent_plus_no_suction",
    "A4_no_shifting",
    "A5_unlimited_riemann",
]
ablations = {"M1_097_baseline": base4}
for k in ABLATION_KEYS:
    res = summarise_splash_4mm(raw, k)
    du = res["guard"]["disk_uses"]
    res["disk_uses_change_percent"] = num(100.0 * (du - base_disk_u) / base_disk_u, 4)
    res["disk_uses_reduction_percent"] = num(100.0 * (base_disk_u - du) / base_disk_u, 4)
    ablations[k] = res
base4["disk_uses_change_percent"] = 0.0
base4["disk_uses_reduction_percent"] = 0.0


# ---- 2. 2 mm Replay Spatial, State & Displacement Budget Diagnosis
def stats_arr(x):
    if len(x) == 0:
        return dict(n=0)
    return dict(
        n=int(len(x)),
        mean=num(float(np.mean(x)), 4),
        median=num(float(np.median(x)), 4),
        p10=num(float(np.percentile(x, 10)), 4),
        p90=num(float(np.percentile(x, 90)), 4),
        pos_percent=num(float(100.0 * np.mean(x > 0.0)), 4),
    )


def load_csv_cols(path):
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    return rows


replay_rec = json.loads((raw / "replay2mm/replay_record.json").read_text())
all_rows = load_csv_cols(raw / "replay2mm/crossings_all.csv")
det_rows = load_csv_cols(raw / "replay2mm/crossings_detail.csv")

regions_all = [r["region"] for r in all_rows]
p0_all = np.array([float(r["p0_pa"]) for r in all_rows], float)
vn0_all = np.array([float(r["vn0_m_s"]) for r in all_rows], float)
dex_all = np.array([float(r["d_exact0_dp"]) for r in all_rows], float)
dmap_all = np.array([float(r["d_map0_dp"]) for r in all_rows], float)
theta_all = np.array([float(r["theta_rad"]) for r in all_rows], float)
idx_all = np.array([int(r["idx"]) for r in all_rows], int)
n_all = len(all_rows)

REGIONS = ("face", "rim", "edge", "hub_other")
by_region = {}
for reg in REGIONS:
    m = np.array([x == reg for x in regions_all], bool)
    cnt = int(m.sum())
    by_region[reg] = dict(
        events=cnt,
        share_percent=num(100.0 * cnt / max(n_all, 1), 4),
        distinct_particles=int(len(np.unique(idx_all[m]))) if cnt else 0,
        p0_pa=stats_arr(p0_all[m]),
        p_lt_0_percent=num(100.0 * float(np.mean(p0_all[m] < 0.0)), 4) if cnt else 0.0,
        p_lt_m500_percent=num(100.0 * float(np.mean(p0_all[m] < -500.0)), 4) if cnt else 0.0,
        p_abs_lt_500_percent=num(100.0 * float(np.mean(np.abs(p0_all[m]) < 500.0)), 4) if cnt else 0.0,
        p_gt_500_percent=num(100.0 * float(np.mean(p0_all[m] > 500.0)), 4) if cnt else 0.0,
        vn0_m_s=stats_arr(vn0_all[m]),
        map_minus_exact_dp=stats_arr(dmap_all[m] - dex_all[m]),
    )

# Azimuth breakdown: bottom/dipped [-3pi/4, -pi/4], rising (left, x<cx: |theta|>3pi/4), top [pi/4, 3pi/4], falling (right: |theta|<pi/4)
az_dipped = (theta_all >= -0.75 * math.pi) & (theta_all < -0.25 * math.pi)
az_top = (theta_all >= 0.25 * math.pi) & (theta_all < 0.75 * math.pi)
az_falling = (theta_all >= -0.25 * math.pi) & (theta_all < 0.25 * math.pi)
az_rising = ~(az_dipped | az_top | az_falling)
by_azimuth = {
    k: dict(events=int(m.sum()), share_percent=num(100.0 * float(m.mean()), 4))
    for k, m in [("dipped_bottom", az_dipped), ("rising_left", az_rising), ("top", az_top), ("falling_right", az_falling)]
}

# Detailed step-to-step displacement budget (first 150 steps)
dv_in = np.array([float(r["dv_in_dp"]) for r in det_rows], float)
ds_in = np.array([float(r["ds_in_dp"]) for r in det_rows], float)
drot_in = np.array([float(r["drot_in_dp"]) for r in det_rows], float)
vn_kick = np.array([float(r["vn_kick_m_s"]) for r in det_rows], float)
p0_det = np.array([float(r["p0_pa"]) for r in det_rows], float)
dmap0_det = np.array([float(r["d_map0_dp"]) for r in det_rows], float)
dex0_det = np.array([float(r["d_exact0_dp"]) for r in det_rows], float)
reg_det = np.array([r["region"] for r in det_rows])

pos_dv = np.maximum(dv_in, 0.0)
pos_ds = np.maximum(ds_in, 0.0)
pos_dr = np.maximum(drot_in, 0.0)
tot_pos = float(pos_dv.sum() + pos_ds.sum() + pos_dr.sum())

dom_vel = (pos_dv >= pos_ds) & (pos_dv >= pos_dr) & (pos_dv > 0)
dom_shf = (pos_ds > pos_dv) & (pos_ds >= pos_dr) & (pos_ds > 0)
dom_rot = (pos_dr > pos_dv) & (pos_dr > pos_ds) & (pos_dr > 0)

# Counterfactual single-term crossings (starting from d_map0_det):
cross_vel_alone = (dmap0_det - dv_in) < 0.0
cross_shf_alone = (dmap0_det - ds_in) < 0.0
cross_rot_alone = (dmap0_det - drot_in) < 0.0

budget_2mm = dict(
    detail_events=len(det_rows),
    dv_in_dp=stats_arr(dv_in),
    ds_in_dp=stats_arr(ds_in),
    drot_in_dp=stats_arr(drot_in),
    vn_kick_m_s=stats_arr(vn_kick),
    map_minus_exact_dp=stats_arr(dmap0_det - dex0_det),
    positive_inward_share_percent=dict(
        velocity=num(100.0 * float(pos_dv.sum()) / max(tot_pos, 1e-30), 4),
        shifting=num(100.0 * float(pos_ds.sum()) / max(tot_pos, 1e-30), 4),
        rotation_grid=num(100.0 * float(pos_dr.sum()) / max(tot_pos, 1e-30), 4),
    ),
    dominant_term_percent=dict(
        velocity=num(100.0 * float(dom_vel.mean()), 4),
        shifting=num(100.0 * float(dom_shf.mean()), 4),
        rotation_grid=num(100.0 * float(dom_rot.mean()), 4),
    ),
    would_cross_alone_percent=dict(
        velocity=num(100.0 * float(cross_vel_alone.mean()), 4),
        shifting=num(100.0 * float(cross_shf_alone.mean()), 4),
        rotation_grid=num(100.0 * float(cross_rot_alone.mean()), 4),
    ),
    by_region_positive_share_percent={},
)
for reg in ("face", "rim", "edge"):
    m = reg_det == reg
    if m.any():
        s = float(pos_dv[m].sum() + pos_ds[m].sum() + pos_dr[m].sum())
        budget_2mm["by_region_positive_share_percent"][reg] = dict(
            n=int(m.sum()),
            velocity=num(100.0 * float(pos_dv[m].sum()) / max(s, 1e-30), 4),
            shifting=num(100.0 * float(pos_ds[m].sum()) / max(s, 1e-30), 4),
            rotation_grid=num(100.0 * float(pos_dr[m].sum()) / max(s, 1e-30), 4),
        )

replay_2mm_summary = dict(
    record=replay_rec,
    total_disk_events=n_all,
    distinct_disk_particles=int(len(np.unique(idx_all))),
    pressure_buckets_percent=dict(
        p_lt_0=num(100.0 * float(np.mean(p0_all < 0.0)), 4),
        p_lt_m500=num(100.0 * float(np.mean(p0_all < -500.0)), 4),
        p_m500_to_0=num(100.0 * float(np.mean((p0_all >= -500.0) & (p0_all < 0.0))), 4),
        p_0_to_500=num(100.0 * float(np.mean((p0_all >= 0.0) & (p0_all <= 500.0))), 4),
        p_abs_lt_500=num(100.0 * float(np.mean(np.abs(p0_all) < 500.0)), 4),
        p_gt_500=num(100.0 * float(np.mean(p0_all > 500.0)), 4),
    ),
    p0_pa=stats_arr(p0_all),
    vn0_m_s=stats_arr(vn0_all),
    by_region=by_region,
    by_azimuth=by_azimuth,
    displacement_budget=budget_2mm,
)

# ---- 3. Flat-Plate Jet Diagnostic (live 90 ms + stored M1-087 & M1-094 states)
jet_rec = json.loads((raw / "jet_diag/jet_diag_record.json").read_text())
jet_rows = load_csv_cols(raw / "jet_diag/jet_crossings_detail.csv")
j_dv = np.array([float(r["dv_in_dp"]) for r in jet_rows], float)
j_ds = np.array([float(r["ds_in_dp"]) for r in jet_rows], float)
j_p0 = np.array([float(r["p0_pa"]) for r in jet_rows], float)
j_vx0 = np.array([float(r["vx0_m_s"]) for r in jet_rows], float)
j_vxk = np.array([float(r["vx_kick_m_s"]) for r in jet_rows], float)
j_y = np.array([float(r["y_rel_m"]) for r in jet_rows], float)
j_d0 = np.array([float(r["d0_dp"]) for r in jet_rows], float)

j_pdv, j_pds = np.maximum(j_dv, 0.0), np.maximum(j_ds, 0.0)
j_tot = float(j_pdv.sum() + j_pds.sum())

jet_stored = {}
for label, p in [
    ("M1_087_map_t0.50", r87 / "raw/watch_jet_on_map/state_t0.500.bin"),
    ("M1_087_map_t0.96", r87 / "raw/watch_jet_on_map/state_t0.960.bin"),
    ("M1_094_tangent_t0.50", r94 / "jet_map_tangent/state_t0.500.bin"),
    ("M1_094_tangent_t0.96", r94 / "jet_map_tangent/state_t0.960.bin"),
]:
    b = np.fromfile(p, dtype=np.float32)
    n_j = int(b[0])
    a = b[2:].reshape(n_j, 7)
    beyond = a[:, 0] > 3.31
    q = a[beyond]
    pp = 50.0 ** 2 * (q[:, 6] - 997.0)
    yr = np.abs(q[:, 1] - 6.0)
    jet_stored[label] = dict(
        n_beyond=int(beyond.sum()),
        median_y_rel_m=num(float(np.median(yr)), 4),
        p_lt_0_percent=num(100.0 * float(np.mean(pp < 0.0)), 4),
        p_abs_lt_500_percent=num(100.0 * float(np.mean(np.abs(pp) < 500.0)), 4),
        p_gt_500_percent=num(100.0 * float(np.mean(pp > 500.0)), 4),
        vx_gt_0_percent=num(100.0 * float(np.mean(q[:, 3] > 0.0)), 4),
        median_vx_m_s=num(float(np.median(q[:, 3])), 4),
    )

jet_summary = dict(
    live_90ms=dict(
        record=jet_rec,
        logged_events=len(jet_rows),
        p0_pa=stats_arr(j_p0),
        p_lt_0_percent=num(100.0 * float(np.mean(j_p0 < 0.0)), 4) if len(j_p0) else 0.0,
        p_abs_lt_500_percent=num(100.0 * float(np.mean(np.abs(j_p0) < 500.0)), 4) if len(j_p0) else 0.0,
        p_gt_500_percent=num(100.0 * float(np.mean(j_p0 > 500.0)), 4) if len(j_p0) else 0.0,
        vx0_m_s=stats_arr(j_vx0),
        vx_kick_m_s=stats_arr(j_vxk),
        y_rel_m=stats_arr(j_y),
        dv_in_dp=stats_arr(j_dv),
        ds_in_dp=stats_arr(j_ds),
        positive_inward_share_percent=dict(
            velocity=num(100.0 * float(j_pdv.sum()) / max(j_tot, 1e-30), 4),
            shifting=num(100.0 * float(j_pds.sum()) / max(j_tot, 1e-30), 4),
        ),
        dominant_term_percent=dict(
            velocity=num(100.0 * float(np.mean((j_pdv >= j_pds) & (j_pdv > 0))), 4) if len(j_dv) else 0.0,
            shifting=num(100.0 * float(np.mean((j_pds > j_pdv) & (j_pds > 0))), 4) if len(j_dv) else 0.0,
        ),
        would_cross_alone_percent=dict(
            velocity=num(100.0 * float(np.mean((j_d0 - j_dv) < 0.0)), 4) if len(j_dv) else 0.0,
            shifting=num(100.0 * float(np.mean((j_d0 - j_ds) < 0.0)), 4) if len(j_dv) else 0.0,
        ),
    ),
    stored_late_film=jet_stored,
)

# ---- 4. Raw SHA-256 manifest (sorted, relative paths only)
raw_hashes = []
for sub in (*ABLATION_KEYS, "replay2mm", "jet_diag"):
    d = raw / sub
    if not d.exists():
        continue
    for p in sorted(d.iterdir()):
        if p.is_file() and p.name != "log":
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            raw_hashes.append((f"{sub}/{p.name}", h, p.stat().st_size))
(here / "raw_sha256.txt").write_text(
    "".join(f"{h}  {name}\n" for name, h, _ in raw_hashes)
)

device_time_s = (
    sum(ablations[k]["elapsed_s"] for k in ABLATION_KEYS)
    + replay_rec["elapsed_s"]
    + jet_rec["elapsed_s"]
)

summary = dict(
    note="LLM-built (R26/A28 executor), not expert-reviewed. Rules: RULES.md. Diagnostic only, zero solver changes.",
    revision=json.loads((raw / "A1_tangent_shift/record.json").read_text()).get("code_revision"),
    device_time_h=num(device_time_s / 3600.0, 3),
    ablations_4mm=ablations,
    replay_2mm=replay_2mm_summary,
    jet_diag=jet_summary,
    raw_file_count=len(raw_hashes),
    raw_total_bytes=sum(sz for _, _, sz in raw_hashes),
)
(here / "summary.json").write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n")

# ---- 5. Deterministic 4-panel figure (diagnosis.png)
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

INK, MUTED, BLUE, RED, GREEN, ORANGE, PURPLE = "#3a3936", "#8b8a84", "#257de0", "#c0392b", "#2e7d32", "#d97706", "#7c3aed"
plt.rcParams.update({
    "font.size": 9.5, "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK,
    "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb",
    "axes.facecolor": "#fcfcfb",
})
META = {"Software": "M1-098 analyse.py"}

fig, axes = plt.subplots(2, 2, figsize=(11.6, 8.6), constrained_layout=True)

# Panel (a): 4 mm splash ablations - disk guard uses
ax = axes[0, 0]
labels = ["M1-097\nbase", "A1\ntangent\nshift", "A2\nno wall\nsuction", "A3\ntangent +\nno suction", "A4\nno\nshifting", "A5\nunlimited\nRiemann"]
keys = ["M1_097_baseline", *ABLATION_KEYS]
vals = [ablations[k]["guard"]["disk_uses"] / 1e3 for k in keys]
cols = [MUTED, BLUE, GREEN, PURPLE, ORANGE, RED]
bars = ax.bar(range(len(keys)), vals, color=cols, alpha=0.88, width=0.62)
ax.set_xticks(range(len(keys)))
ax.set_xticklabels(labels, fontsize=8.5)
ax.set_ylabel("disk guard uses (thousands, 0.15 s)")
ax.set_title("(a) 4 mm splash ablations: disk guard uses")
ymax = max(vals) * 1.24 if max(vals) > 0 else 10
ax.set_ylim(0, ymax)
for b, k in zip(bars, keys):
    v = ablations[k]["guard"]["disk_uses"]
    ev = ablations[k]["guard"]["ever_put_back_percent"]
    chg = ablations[k]["disk_uses_change_percent"]
    txt = f"{v/1e3:.1f}k\n({chg:+.0f}%)\n{ev:.2f}% ev" if k != "M1_097_baseline" else f"{v/1e3:.1f}k\n(base)\n{ev:.2f}% ev"
    ax.text(b.get_x() + b.get_width() / 2, b.get_height() + ymax * 0.02, txt, ha="center", va="bottom", fontsize=7.5)

# Panel (b): 2 mm replay spatial regions & pressure buckets
ax = axes[0, 1]
reg_names = ["rim", "face", "edge", "hub_other"]
reg_labels = ["outer rim", "flat faces", "rim-face\nedges", "hub / other"]
p_lt_m500 = [by_region[r]["share_percent"] * by_region[r]["p_lt_m500_percent"] / 100.0 for r in reg_names]
p_m500_0 = [by_region[r]["share_percent"] * (by_region[r]["p_lt_0_percent"] - by_region[r]["p_lt_m500_percent"]) / 100.0 for r in reg_names]
p_0_500 = [by_region[r]["share_percent"] * (100.0 - by_region[r]["p_lt_0_percent"] - by_region[r]["p_gt_500_percent"]) / 100.0 for r in reg_names]
p_gt_500 = [by_region[r]["share_percent"] * by_region[r]["p_gt_500_percent"] / 100.0 for r in reg_names]
x = np.arange(len(reg_names))
ax.bar(x, p_lt_m500, color=RED, alpha=0.88, width=0.55, label="p < -500 Pa (suction)")
ax.bar(x, p_m500_0, bottom=p_lt_m500, color=ORANGE, alpha=0.88, width=0.55, label="-500 <= p < 0 Pa")
b2 = np.array(p_lt_m500) + np.array(p_m500_0)
ax.bar(x, p_0_500, bottom=b2, color=BLUE, alpha=0.85, width=0.55, label="0 <= p <= 500 Pa")
b3 = b2 + np.array(p_0_500)
ax.bar(x, p_gt_500, bottom=b3, color=GREEN, alpha=0.85, width=0.55, label="p > 500 Pa")
for xi, r in enumerate(reg_names):
    tot = by_region[r]["share_percent"]
    ax.text(xi, tot + 1.5, f"{tot:.1f}%", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
ax.set_xticks(x)
ax.set_xticklabels(reg_labels)
ax.set_ylabel("share of 2 mm disk guard events [%]")
ax.set_ylim(0, max(by_region[r]["share_percent"] for r in reg_names) + 14)
ax.set_title(f"(b) 2 mm disk replay (5 ms, {n_all:,} events): region & pressure")
ax.legend(frameon=False, fontsize=8, loc="upper right")

# Panel (c): Inward displacement budget (2 mm disk vs flat-plate jet)
ax = axes[1, 0]
cats = ["2 mm disk\n(all)", "2 mm\nrim", "2 mm\nface", "2 mm\nedge", "flat-plate\njet (0.11-0.16 s)"]
b_vel = [
    budget_2mm["positive_inward_share_percent"]["velocity"],
    budget_2mm["by_region_positive_share_percent"].get("rim", {}).get("velocity", 0.0),
    budget_2mm["by_region_positive_share_percent"].get("face", {}).get("velocity", 0.0),
    budget_2mm["by_region_positive_share_percent"].get("edge", {}).get("velocity", 0.0),
    jet_summary["live_90ms"]["positive_inward_share_percent"]["velocity"],
]
b_shf = [
    budget_2mm["positive_inward_share_percent"]["shifting"],
    budget_2mm["by_region_positive_share_percent"].get("rim", {}).get("shifting", 0.0),
    budget_2mm["by_region_positive_share_percent"].get("face", {}).get("shifting", 0.0),
    budget_2mm["by_region_positive_share_percent"].get("edge", {}).get("shifting", 0.0),
    jet_summary["live_90ms"]["positive_inward_share_percent"]["shifting"],
]
b_rot = [
    budget_2mm["positive_inward_share_percent"]["rotation_grid"],
    budget_2mm["by_region_positive_share_percent"].get("rim", {}).get("rotation_grid", 0.0),
    budget_2mm["by_region_positive_share_percent"].get("face", {}).get("rotation_grid", 0.0),
    budget_2mm["by_region_positive_share_percent"].get("edge", {}).get("rotation_grid", 0.0),
    0.0,
]
xc = np.arange(len(cats))
ax.bar(xc, b_vel, width=0.55, color=RED, alpha=0.88, label="velocity integration (v_n dt)")
ax.bar(xc, b_shf, bottom=b_vel, width=0.55, color=BLUE, alpha=0.85, label="particle shifting (dr_shift . n_in)")
ax.bar(xc, b_rot, bottom=np.array(b_vel) + np.array(b_shf), width=0.55, color=ORANGE, alpha=0.85, label="disk rotation / map grid")
for xi in range(len(cats)):
    if b_vel[xi] >= 8:
        ax.text(xi, b_vel[xi] / 2, f"{b_vel[xi]:.0f}%", ha="center", va="center", color="white", fontsize=8, fontweight="bold")
    if b_shf[xi] >= 8:
        ax.text(xi, b_vel[xi] + b_shf[xi] / 2, f"{b_shf[xi]:.0f}%", ha="center", va="center", color="white", fontsize=8, fontweight="bold")
ax.set_xticks(xc)
ax.set_xticklabels(cats, fontsize=8.5)
ax.set_ylabel("positive inward displacement share [%]")
ax.set_ylim(0, 118)
ax.set_title("(c) Step-to-step inward crossing budget")
ax.legend(frameon=False, fontsize=8, loc="upper center", ncol=2)

# Panel (d): 2 mm disk crossing state (p_0 vs v_n_kick), deterministic subsample
ax = axes[1, 1]
stride = max(1, len(det_rows) // 4000)
sub = slice(0, len(det_rows), stride)
for reg, col, lbl in [("rim", BLUE, "rim"), ("face", GREEN, "face"), ("edge", ORANGE, "edge")]:
    m = reg_det[sub] == reg
    if m.any():
        ax.scatter(p0_det[sub][m] / 1e3, vn_kick[sub][m], s=7, alpha=0.45, color=col, label=lbl, linewidths=0)
ax.axvline(0.0, color=INK, lw=0.9, ls="--")
ax.axhline(0.0, color=INK, lw=0.9, ls="--")
p_lo, p_hi = np.percentile(p0_det / 1e3, [1, 99]) if len(p0_det) else (-5, 5)
v_lo, v_hi = np.percentile(vn_kick, [1, 99]) if len(vn_kick) else (-0.5, 1.0)
ax.set_xlim(min(-2.0, p_lo * 1.1), max(2.0, p_hi * 1.1))
ax.set_ylim(min(-0.2, v_lo * 1.1), max(0.3, v_hi * 1.1))
ax.set(xlabel="pre-step pressure p_0 [kPa]", ylabel="post-kick inward normal velocity v_n [m/s]", title="(d) 2 mm disk crossing state (p_0 vs v_n)")
ax.legend(frameon=False, fontsize=8.5, markerscale=2.2, loc="upper right")

fig.savefig(here / "diagnosis.png", dpi=105, metadata=META)
plt.close(fig)

print(json.dumps({
    "ablations_disk_uses": {k: ablations[k]["guard"]["disk_uses"] for k in keys},
    "ablations_reduction_pct": {k: ablations[k]["disk_uses_reduction_percent"] for k in ABLATION_KEYS},
    "replay_2mm_regions_pct": {r: by_region[r]["share_percent"] for r in REGIONS},
    "replay_2mm_budget_pct": budget_2mm["positive_inward_share_percent"],
    "jet_90ms_budget_pct": jet_summary["live_90ms"]["positive_inward_share_percent"],
}, indent=2))
