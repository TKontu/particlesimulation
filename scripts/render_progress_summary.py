#!/usr/bin/env python3
"""Generate the compact progress summary figure and metrics for review/index.html.

Reads canonical 2 mm splash validation summaries (M1-081, M1-085, M1-097, M1-100,
M1-101, M1-108, M1-109) and numbered backlog items (backlog/items/M*.md + todo.md) to compute:
  1. The North Star of decisions 0032 and 0033: checks passed in the small case set and cost of mixed oil,
     from the newest accepted run of that set (M1-118). The 2 mm splash gates (M1-109), the last
     accepted state of the scheme before it, are still printed and shown as a table on the page.
  2. Backlog scope & burn-down: total added, burned down (done/closed/stopped),
     and remaining open items over project dates.

Zero CI, PR, or commit metrics are included. CPU-only (matplotlib Agg).
"""

from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np


# The runs the summary shows, each of other cases of the set; the planner moves them when a newer one is accepted. The first has the speed on mixed oil.
SMALL_SET_RUNS = ["validation/runs/M1-118/first_run/summary.json", "validation/runs/M1-118/file_cases_first_run/summary.json",
                  "validation/runs/M1-118/film_cases_first_run/summary.json", "validation/runs/M1-118/known_cases_first_run/summary.json",
                  "validation/runs/M1-118/jet_fall_cases_first_run/summary.json"]
MIXED_OIL_COST = "validation/runs/M1-115/cell_order_result/summary.json"  # the measure of decision 0033
SHIFT_F32_COST = "validation/runs/M1-115/shift_f32_result/summary.json"   # milestone 2 (opt-in, 400 steps)
LISTLESS_FLOAT4_COST = "validation/runs/M1-115/listless_float4/result.json"  # tier-1 step 2 (opt-in, 400 steps)
LISTLESS_2000_COST = "validation/runs/M1-115/listless_full_set/result.json"  # official decision 0033 §2 2000-step mixed_2mm (opt-in)
SPRINT_055_COST = "validation/runs/M1-115/sprint_055_closeout/result.json"  # time-step sprint close-out (opt-in, PR #381)
WALL_MAP_FAST_COST = "validation/runs/M1-115/wall_map_fast_f32/result.json"  # CUDA floor sprint Lane 1 (opt-in, PR #383)
LISTLESS_SLIM_COST = "validation/runs/M1-115/listless_slim_f32/result.json"  # CUDA floor sprint Lane 2 (opt-in, PR #385)
CUDA_FLOOR_CLOSEOUT_COST = "validation/runs/M1-115/cuda_floor_closeout/result.json"  # CUDA floor sprint Lane 3 close-out (PR #387)


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def classify_backlog_items(repo_root: Path) -> dict[str, str]:
    """Classify every numbered backlog item in backlog/items/M*.md."""
    todo_text = (repo_root / "todo.md").read_text(encoding="utf-8")
    files = sorted(glob.glob(str(repo_root / "backlog" / "items" / "M*.md")))
    statuses: dict[str, str] = {}

    for filepath in files:
        p = Path(filepath)
        item_id = p.stem
        item_text = p.read_text(encoding="utf-8")

        # 1. Check checkbox in todo.md (e.g. "- [x] **M0-001.**" or "- [x] [M1-104 ...")
        cm = re.search(rf"^- \[([ xX])\].*\b{re.escape(item_id)}\b", todo_text, re.M)
        if cm and cm.group(1).lower() == "x":
            statuses[item_id] = "done"
            continue

        # 2. Check inline parenthetical status after [M1-XXX ...](...) in todo.md
        tm = re.search(
            rf"\[{re.escape(item_id)}[^\]]*\]\([^\)]+\)\s*\(([^)]+)\)",
            todo_text,
        )
        t_str = tm.group(1).strip() if tm else ""
        low_t = t_str.lower()

        if low_t:
            if low_t.startswith("running"):
                statuses[item_id] = "running"
                continue
            if low_t.startswith("done") or (
                "merged" in low_t and not low_t.startswith("partial")
            ):
                statuses[item_id] = "done"
                continue
            if low_t.startswith("closed") or low_t.startswith("stopped"):
                statuses[item_id] = "closed"
                continue
            if low_t.startswith("partial"):
                statuses[item_id] = "partial"
                continue
            if "running" in low_t:
                statuses[item_id] = "running"
                continue
            if "blocked" in low_t:
                statuses[item_id] = "blocked"
                continue
            if "ready" in low_t or "waits" in low_t or "low priority" in low_t:
                statuses[item_id] = "ready"
                continue
            if low_t.startswith("change 1") and "not kept" in low_t:
                statuses[item_id] = "partial"
                continue
            if low_t.startswith("step 1 done"):
                statuses[item_id] = "done"
                continue

        # 3. Fallback: inspect item markdown file's Status / opening lines
        sm = re.search(r"(?im)^##\s*(Status|Outcome)\b.*$", item_text)
        snippet = ""
        if sm:
            snippet = " ".join(
                ln.strip()
                for ln in item_text[sm.end() : sm.end() + 300].splitlines()
                if ln.strip()
            ).lower()
        else:
            snippet = " ".join(item_text.splitlines()[:8]).lower()

        if snippet.startswith("closed") or "closed r" in snippet[:80] or "stopped by" in snippet[:80]:
            statuses[item_id] = "closed"
        elif snippet.startswith("done") or "**done**" in snippet[:80] or "done;" in snippet[:80]:
            statuses[item_id] = "done"
        elif snippet.startswith("partial") or "merged partial" in snippet[:80]:
            statuses[item_id] = "partial"
        elif "blocked" in snippet[:80]:
            statuses[item_id] = "blocked"
        elif "running" in snippet[:80]:
            statuses[item_id] = "running"
        else:
            # Check numbered roadmap items in todo.md (e.g. M1-001..M1-007, M1-010)
            bm = re.search(
                rf"\b{re.escape(item_id)}\b[^\n]{{0,80}}", todo_text
            )
            b_low = bm.group(0).lower() if bm else ""
            if "done" in b_low:
                statuses[item_id] = "done"
            elif "closed" in b_low:
                statuses[item_id] = "closed"
            else:
                statuses[item_id] = "ready"

    return statuses


def compute_backlog_timeline(
    repo_root: Path, statuses: dict[str, str]
) -> dict[str, Any]:
    """Derive backlog item added & burned-down counts by date from git history."""
    out = subprocess.check_output(
        [
            "git",
            "-C",
            str(repo_root),
            "log",
            "--first-parent",
            "--reverse",
            "--name-status",
            "--format=COMMIT %cs",
            "--",
            "backlog/items/",
        ],
        text=True,
    )
    added_date: dict[str, str] = {}
    last_mod_date: dict[str, str] = {}
    cur_date: str | None = None

    for line in out.splitlines():
        if line.startswith("COMMIT "):
            cur_date = line.split()[1]
        elif line and "\t" in line and cur_date is not None:
            parts = line.split("\t")
            code = parts[0]
            path = parts[-1]
            m = re.match(r"backlog/items/(M\d+-\d+)\.md$", path)
            if m:
                item = m.group(1)
                if code.startswith("A") and item not in added_date:
                    added_date[item] = cur_date
                last_mod_date[item] = cur_date

    # Include any uncommitted local item files under today's date if present
    today = max(added_date.values()) if added_date else dt.date.today().isoformat()
    for item in statuses:
        if item not in added_date:
            added_date[item] = today
            last_mod_date[item] = today

    all_dates = sorted(set(added_date.values()) | set(last_mod_date.values()))
    series = []
    cum_added = 0
    cum_burned = 0
    for d in all_dates:
        a = sum(1 for k, v in added_date.items() if v == d and k in statuses)
        b = sum(
            1
            for k, v in last_mod_date.items()
            if v == d and statuses.get(k) in ("done", "closed")
        )
        cum_added += a
        cum_burned += b
        series.append(
            {
                "date": d,
                "added": a,
                "burned_down": b,
                "cum_added": cum_added,
                "cum_burned_down": cum_burned,
                "remaining_open": cum_added - cum_burned,
            }
        )

    counts = Counter(statuses.values())
    total = len(statuses)
    burned = counts["done"] + counts["closed"]
    remaining = total - burned
    open_by_status = {
        k: sorted(item for item, st in statuses.items() if st == k)
        for k in ("running", "blocked", "ready", "partial")
    }

    return {
        "total": total,
        "burned_down": burned,
        "done": counts["done"],
        "closed_stopped": counts["closed"],
        "remaining_open": remaining,
        "open_counts": {k: len(v) for k, v in open_by_status.items()},
        "open_items": open_by_status,
        "latest_date": all_dates[-1] if all_dates else today,
        "latest_day_added": series[-1]["added"] if series else 0,
        "latest_day_burned_down": series[-1]["burned_down"] if series else 0,
        "timeline": series,
    }


def load_small_set(repo_root: Path) -> dict[str, Any]:
    """The North Star of decisions 0032 and 0033 from the newest runs: checks of the small set and cost of mixed oil."""
    runs = [load_json(repo_root / p) for p in SMALL_SET_RUNS]
    names = [c for r in runs for c in r["cases"]]
    if len(names) != len(set(names)):
        raise ValueError(f"a case stands in two runs: {names}")
    words: dict[str, int] = {}
    for r in runs:
        for word, n in r["checks"]["by_word"].items():
            words[word] = words.get(word, 0) + n
    checks = {"in_the_set": runs[0]["checks"]["in_the_set"], "run": sum(r["checks"]["run"] for r in runs), "by_word": words}
    cost = dict(load_json(repo_root / MIXED_OIL_COST)["gpu_hours_per_simulated_second_of_mixed_oil"])
    shift_path = repo_root / SHIFT_F32_COST
    if shift_path.exists():
        cost["with_shift_f32_400_steps"] = load_json(shift_path)["gpu_hours_per_simulated_second_of_mixed_oil"]["B_f32_shift"]
    listless_path = repo_root / LISTLESS_FLOAT4_COST
    if listless_path.exists():
        ll_gpu_h = load_json(listless_path)["speed"]["mixed_2mm"]["gpu_h_per_s"]
        cost["with_listless_float4_400_steps"] = round(0.5 * (ll_gpu_h["B1"] + ll_gpu_h["B2"]), 3)
    listless_2000_path = repo_root / LISTLESS_2000_COST
    if listless_2000_path.exists():
        cost["with_listless_float4_2000_steps"] = round(
            load_json(listless_2000_path)["mixed_2000_summary"]["mean_gpu_h_per_sim_s"], 3
        )
    sprint_055_path = repo_root / SPRINT_055_COST
    if sprint_055_path.exists():
        s055 = load_json(sprint_055_path)
        cost["with_sprint_055_plain"] = round(s055["stage2a"]["mixed_2mm"]["mean_gpu_h_per_s"], 3)
        cost["with_sprint_055_cures"] = round(s055["stage2b"]["mixed_2mm"]["mean_gpu_h_per_s"], 3)
    wall_map_fast_path = repo_root / WALL_MAP_FAST_COST
    if wall_map_fast_path.exists():
        wmf = load_json(wall_map_fast_path)
        cost["with_wall_map_fast_f32"] = round(wmf["stage1_primary"]["candidate"]["mean_gpu_h_per_s"], 3)
    listless_slim_path = repo_root / LISTLESS_SLIM_COST
    if listless_slim_path.exists():
        lsf = load_json(listless_slim_path)
        cost["with_listless_slim_f32"] = round(lsf["stage1_primary"]["candidate"]["mean_gpu_h_per_s"], 3)
    closeout_path = repo_root / CUDA_FLOOR_CLOSEOUT_COST
    if closeout_path.exists():
        cfc = load_json(closeout_path)
        cost["with_cuda_floor_closeout"] = round(cfc["stage1_primary"]["B"]["mean_gpu_h_per_s"], 3)
    return {"runs": [{k: r[k] for k in ("run", "date", "program")} for r in runs], "checks": checks, "mixed_oil_million_per_s": runs[0]["mixed_oil_million_per_s"],
            "mixed_oil_gpu_hours_per_s": cost}


def load_north_star(repo_root: Path) -> dict[str, Any]:
    """Read canonical 2 mm splash validation metrics from summary.json files."""
    runs = repo_root / "validation" / "runs"
    m81 = load_json(runs / "M1-081" / "summary.json")
    m85 = load_json(runs / "M1-085" / "summary.json")
    m97 = load_json(runs / "M1-097" / "summary.json")
    m100 = load_json(runs / "M1-100" / "summary.json")
    m101 = load_json(runs / "M1-101" / "summary.json")
    m108 = load_json(runs / "M1-108" / "summary.json")
    m109 = load_json(runs / "M1-109" / "summary.json")

    s97 = m97["run_2mm"]
    s100 = m100["stage3"]["splash_2mm_sym"]
    s101 = m101["track_a"]["splash_2mm_sym_1s"]
    s108 = m108["stage2"]["splash_2mm_cure_1s"]
    g109 = m109["m1_035_1s_gates"]
    s109 = m109["stage2"]["splash_2mm_1s_cand1"]

    gates = [
        {
            "key": "bath_spread_pct",
            "label": "Bath spread",
            "unit": "%",
            "limit": 2.0,
            "m1_085_1s": round(m85["run_from_0_30_s"]["bath"]["spread_worst"] * 100.0, 3),
            "m1_097_03s": round(s97["bath"]["spread_worst"] * 100.0, 3),
            "m1_100_03s": round(s100["bath"]["spread_worst"] * 100.0, 3),
            "m1_101_1s": round(s101["bath"]["spread_worst"] * 100.0, 3),
            "m1_108_1s": round(s108["bath"]["spread_worst"] * 100.0, 3),
            "m1_109_1s": round(g109["bath_spread_worst_pct"]["value"], 3),
        },
        {
            "key": "guard_growth_x",
            "label": "Guard growth",
            "unit": "x",
            "limit": 1.20,
            "m1_097_03s": round(s97["guard"]["growth_ratio"], 3),
            "m1_100_03s": round(s100["guard"]["growth_vs_015_020"], 3),
            "m1_101_1s": round(s101["guard"]["growth_080_100_vs_040_060"], 3),
            "m1_108_1s": round(m108["m1_035_1s_gates"]["guard_growth_ratio"]["value"], 3),
            "m1_109_1s": round(g109["guard_growth_ratio"]["value"], 4),
        },
        {
            "key": "ever_put_back_pct",
            "label": "Ever put back",
            "unit": "%",
            "limit": 1.0,
            "m1_097_03s": round(s97["guard"]["ever_put_back_percent"], 3),
            "m1_100_03s": round(s100["guard"]["ever_put_back_pct"], 3),
            "m1_101_1s": round(s101["guard"]["ever_put_back_pct"], 3),
            "m1_108_1s": round(s108["guard"]["ever_put_back_pct"], 3),
            "m1_109_1s": round(g109["guard_ever_put_back_pct"]["value"], 4),
        },
        {
            "key": "uses_per_step_pct",
            "label": "Guard uses/step",
            "unit": "%",
            "limit": 0.10,
            "m1_097_03s": round(s97["guard"]["uses_per_step_percent"], 5),
            "m1_100_03s": round(s100["guard"]["uses_per_step_pct"], 5),
            "m1_101_1s": round(s101["guard"]["uses_per_step_pct"], 5),
            "m1_108_1s": round(s108["guard"]["uses_per_step_pct"], 5),
            "m1_109_1s": round(g109["guard_uses_per_step_pct"]["value"], 6),
        },
        {
            "key": "guard_impulse_pct",
            "label": "Guard impulse",
            "unit": "%",
            "limit": 1.0,
            "m1_097_03s": round(s97["guard"]["impulse_percent"], 4),
            "m1_100_03s": round(s100["guard"]["impulse_pct"], 4),
            "m1_101_1s": round(s101["guard"]["impulse_pct"], 4),
            "m1_108_1s": round(s108["guard"]["impulse_pct"], 4),
            "m1_109_1s": round(g109["guard_impulse_pct"]["value"], 5),
        },
        {
            "key": "solid_wall_dp",
            "label": "Solid-wall depth",
            "unit": "dp",
            "limit": 0.50,
            "m1_097_03s": round(m100["baselines"]["m1097_2mm"]["solid_wall_max_dp"], 3),
            "m1_100_03s": round(s100["solid_wall_max_dp"], 3),
            "m1_101_1s": round(s101["solid_wall_max_dp"], 3),
            "m1_108_1s": round(s108["solid_wall_max_dp"], 4),
            "m1_109_1s": round(g109["solid_wall_max_dp"]["value"], 4),
        },
        {
            "key": "clumps_pct",
            "label": "Clumps near disk",
            "unit": "%",
            "limit": 5.0,
            "m1_097_03s": round(
                max(
                    s97["clumps_near_the_disk"]["mean"],
                    s97["clumps_near_the_disk"]["last"],
                )
                * 100.0,
                3,
            ),
            "m1_100_03s": round(max(s100["clumps_mean_pct"], s100["clumps_last_pct"]), 3),
            "m1_101_1s": round(max(s101["clumps_mean_pct"], s101["clumps_last_pct"]), 3),
            "m1_108_1s": round(max(s108["clumps_mean_pct"], s108["clumps_last_pct"]), 3),
            "m1_109_1s": round(g109["clumps_near_disk_max_pct"]["value"], 3),
        },
        {
            "key": "runaways_pct",
            "label": "Runaways",
            "unit": "%",
            "limit": 1.0,
            "m1_081_03s": round(m81["excluded"]["share"] * 100.0, 5),
            "m1_085_1s": round(m85["excluded"]["share_percent"], 4),
            "m1_097_03s": round(s97["removed_and_collected"]["removed_percent"], 5),
            "m1_100_03s": round(s100["excluded_pct"], 4),
            "m1_101_1s": round(s101["excluded_pct"], 4),
            "m1_108_1s": round(s108["excluded_pct"], 4),
            "m1_109_1s": round(g109["excluded_runaways_pct"]["value"], 4),
            "m1_097_count": s97["removed_and_collected"]["removed_particles"],
            "m1_100_count": s100["excluded_particles"],
            "m1_101_count": s101["excluded_particles"],
            "m1_108_count": s108["excluded_particles"],
            "m1_109_count": s109["excluded_particles"],
        },
    ]

    for g in gates:
        g["m1_100_pass"] = g["m1_100_03s"] <= g["limit"]
        g["m1_101_pass"] = g["m1_101_1s"] <= g["limit"]
        g["m1_108_pass"] = g["m1_108_1s"] <= g["limit"]
        g["m1_109_pass"] = g["m1_109_1s"] <= g["limit"]

    return {
        "metric": "Valid 2 mm splash gate clearance toward M1-035 (Leprince 2012 collector target)",
        "m1_100_03s_passed": sum(1 for g in gates if g["m1_100_pass"]),
        "m1_101_1s_passed": sum(1 for g in gates if g["m1_101_pass"]),
        "m1_108_1s_passed": sum(1 for g in gates if g["m1_108_pass"]),
        "m1_109_1s_passed": sum(1 for g in gates if g["m1_109_pass"]),
        "total_gates": len(gates),
        "gates": gates,
        "context": {
            "m1_100_torque_nm": s100["torque_nm"],
            "m1_100_window_mL": s100["at_window_mL"],
            "m1_101_torque_nm": s101["torque_nm"],
            "m1_101_window_mL": s101["at_window_mL"],
            "m1_108_torque_nm": s108["torque_nm"],
            "m1_108_window_mL": s108["at_window_mL"],
            "m1_108_bath_false_mean_pa": s108["bath"]["false_mean_pa"],
            "m1_108_bath_false_scatter_pa": s108["bath"]["false_scatter_pa"],
            "m1_109_torque_nm": s109["torque_nm"],
            "m1_109_window_mL": s109["at_window_mL"],
        },
    }


def render_figure(
    small: dict[str, Any], backlog: dict[str, Any], out_path: Path
) -> None:
    """Render compact 2-panel horizontal progress summary PNG."""
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 9.0,
            "axes.edgecolor": "#cbd5e1",
            "axes.linewidth": 0.9,
        }
    )

    fig = plt.figure(figsize=(9.2, 4.35), dpi=150)
    grid = fig.add_gridspec(1, 2, width_ratios=[1.0, 1.1], wspace=0.24)
    cells = grid[0, 0].subgridspec(2, 1, height_ratios=[1.0, 0.8], hspace=0.75)
    ax1, ax3, ax2 = fig.add_subplot(cells[0]), fig.add_subplot(cells[1]), fig.add_subplot(grid[0, 1])
    fig.patch.set_facecolor("#fbfbfc")
    for ax in (ax1, ax2, ax3):
        ax.set_facecolor("#ffffff")

    # --- Panel (a): the North Star of decisions 0032 and 0033: checks of the small set, and cost of mixed oil ---
    ink, muted = "#1f2328", "#4b5563"
    words = small["checks"]["by_word"]
    total = small["checks"]["in_the_set"]
    parts = [
        ("pass", words.get("passes", 0), "#0aac23", "#ffffff"),
        ("fail, known", words.get("fails, known", 0), "#fbb315", "#0b0b0b"),
        ("fail, new", words.get("fails, new", 0), "#dc3c3d", "#ffffff"),
        ("stopped early", words.get("stopped", 0), "#8a3ffc", "#ffffff"),
        ("no answer", words.get("cannot be told", 0), "#6b7280", "#ffffff"),
        ("not run yet", total - small["checks"]["run"], "#e5e7eb", "#0b0b0b"),
    ]
    left, gap = 0.0, total * 0.006
    handles = []
    for name, n, fill, text in parts:
        if not n:
            continue
        ax1.barh([0], [n - gap], left=left, height=0.5, color=fill, zorder=3)
        if n > total * 0.03:  # a narrower part has its number in the legend alone
            ax1.text(left + (n - gap) / 2, 0, str(n), ha="center", va="center", fontsize=8.2, fontweight="bold", color=text, zorder=4)
        handles.append(mpatches.Patch(color=fill, label=f"{name} ({n})"))
        left += n
    ax1.set_xlim(0, total)
    ax1.set_ylim(-0.45, 0.45)
    ax1.axis("off")
    ax1.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.0, 0.1), ncol=2, fontsize=7.4, frameon=False, borderpad=0, handlelength=1.1, columnspacing=1.2)
    ax1.set_title(f"(a) Small set: {words.get('passes', 0)} of {total} checks pass", fontsize=9.1, fontweight="bold", color="#111827", pad=6)

    cost = small["mixed_oil_gpu_hours_per_s"]
    bars = [
        ("today, by default", cost["without_the_option"], "#257de0"),
        ("with sorting (opt-in)", cost["with_it_2000_steps"], "#0e7490"),
    ]
    if "with_shift_f32_400_steps" in cost:
        bars.append(("sort+reach+shift-f32 (opt-in)", cost["with_shift_f32_400_steps"], "#0aac23"))
    if "with_listless_float4_2000_steps" in cost:
        bars.append(("listless-float4 (opt-in)", cost["with_listless_float4_2000_steps"], "#15803d"))
    elif "with_listless_float4_400_steps" in cost:
        bars.append(("listless-float4 (opt-in)", cost["with_listless_float4_400_steps"], "#15803d"))
    if "with_sprint_055_cures" in cost:
        bars.append(("cfl=0.41, M=3 + cures (opt-in)", cost["with_sprint_055_cures"], "#065f46"))
    if "with_wall_map_fast_f32" in cost:
        bars.append(("+wall-map-fast-f32 (opt-in)", cost["with_wall_map_fast_f32"], "#047857"))
    if "with_listless_slim_f32" in cost:
        bars.append(("+listless-slim-f32 (opt-in)", cost["with_listless_slim_f32"], "#059669"))
    if "with_cuda_floor_closeout" in cost:
        bars.append(("+P3 fusions close-out (opt-in)", cost["with_cuda_floor_closeout"], "#047857"))
    ys = np.linspace(0.88, -0.12, len(bars)) if len(bars) >= 8 else (np.linspace(0.86, -0.10, len(bars)) if len(bars) >= 7 else np.linspace(0.82, -0.06, len(bars)))
    bar_h = 0.095 if len(bars) >= 8 else (0.11 if len(bars) >= 7 else (0.13 if len(bars) >= 6 else (0.16 if len(bars) >= 5 else (0.20 if len(bars) >= 4 else 0.24))))
    for y, (name, hours, fill) in zip(ys, bars):
        ax3.barh([y], [hours], height=bar_h, color=fill, zorder=3)
        tx = max(hours + 0.18, cost["target"] + 0.22) if hours < cost["target"] else hours + 0.18
        ax3.text(tx, y, f"{hours:.3f} {name}" if hours < 0.30 else (f"{hours:.2f} {name}" if hours < 3.0 else f"{hours:.1f} {name}"), va="center", ha="left", fontsize=5.8 if len(bars) >= 8 else (6.2 if len(bars) >= 7 else (6.7 if len(bars) >= 6 else (7.0 if len(bars) >= 5 else 7.3))), fontweight="bold", color=ink)
    ax3.axvline(cost["target"], color=ink, linestyle="--", linewidth=1.3, zorder=4)
    ax3.text(cost["target"] + 0.15, 0.96, f"target {cost['target']:g}", va="center", ha="left", fontsize=7.5, color=ink)
    ax3.set_xlim(0, 22)
    ax3.set_ylim(-0.20, 1.12)
    ax3.set_yticks([])
    ax3.set_xlabel("GPU-hours on one RTX A2000", fontsize=8.0, color=ink)
    ax3.tick_params(axis="x", labelsize=7.4, colors=muted)
    ax3.set_title("Cost of one simulated second of mixed oil", fontsize=8.8, fontweight="bold", color="#111827", pad=5)
    ax3.grid(axis="x", linewidth=0.6, color="#e7e7e7", zorder=0)
    for side in ("top", "right", "left"):
        ax3.spines[side].set_visible(False)

    # --- Panel (b): Backlog Scope & Burn-Down ---
    tl = backlog["timeline"]
    dates = [dt.date.fromisoformat(row["date"]) for row in tl]
    x_idx = np.arange(len(dates))
    date_labels = [d.strftime("%b %d") for d in dates]

    cum_added = [row["cum_added"] for row in tl]
    cum_burned = [row["cum_burned_down"] for row in tl]
    rem_open = [row["remaining_open"] for row in tl]

    ax2.fill_between(x_idx, 0, rem_open, color="#f59e0b", alpha=0.14, zorder=1)
    ax2.plot(
        x_idx,
        cum_added,
        color="#1d4ed8",
        linewidth=2.0,
        marker="o",
        markersize=5.0,
        label="Total added",
        zorder=4,
    )
    ax2.plot(
        x_idx,
        cum_burned,
        color="#15803d",
        linewidth=2.0,
        marker="s",
        markersize=4.8,
        label="Burned down (done/closed)",
        zorder=4,
    )
    ax2.plot(
        x_idx,
        rem_open,
        color="#d97706",
        linewidth=2.0,
        marker="D",
        markersize=4.8,
        label="Remaining open",
        zorder=5,
    )

    # End-point callouts on the right
    last_x = x_idx[-1]
    ax2.text(
        last_x + 0.14,
        cum_added[-1],
        f"{cum_added[-1]} total",
        va="center",
        ha="left",
        fontsize=8.2,
        fontweight="bold",
        color="#1e40af",
    )
    ax2.text(
        last_x + 0.14,
        cum_burned[-1],
        f"{cum_burned[-1]} closed",
        va="center",
        ha="left",
        fontsize=8.2,
        fontweight="bold",
        color="#166534",
    )
    ax2.text(
        last_x + 0.14,
        rem_open[-1],
        f"{rem_open[-1]} open",
        va="center",
        ha="left",
        fontsize=8.2,
        fontweight="bold",
        color="#b45309",
    )

    ax2.set_xticks(x_idx)
    ax2.set_xticklabels(date_labels, fontsize=8.0, color="#1f2328")
    ax2.set_xlim(-0.2, last_x + 1.6)
    ax2.set_ylim(0, max(cum_added) * 1.14)
    ax2.set_ylabel("Numbered backlog items (M0 / M1)", fontsize=8.3, color="#1f2328")
    ax2.set_xlabel("Date (2026)", fontsize=8.3, color="#1f2328", labelpad=1)
    ax2.tick_params(axis="x", labelsize=7, labelrotation=28, pad=1)
    ax2.set_title(
        f"(b) Backlog Burn-Down ({backlog['burned_down']}/{backlog['total']} closed, {backlog['remaining_open']} open)",
        fontsize=9.1,
        fontweight="bold",
        color="#111827",
        pad=8,
    )
    ax2.grid(axis="y", linestyle=":", alpha=0.5, color="#94a3b8", zorder=0)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(
        loc="upper left",
        fontsize=7.3,
        frameon=True,
        facecolor="#ffffff",
        edgecolor="#e2e8f0",
        borderpad=0.4,
    )

    fig.text(
        0.5,
        0.015,
        "First runs of the small set, 20 Dec 2026 (LLM-built, not expert-reviewed) · Dashed line = target of decision 0033 · Backlog = numbered M0/M1 items",
        ha="center",
        va="bottom",
        fontsize=7.6,
        color="#4b5563",
    )

    fig.subplots_adjust(left=0.03, right=0.965, top=0.89, bottom=0.17, wspace=0.25)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150, facecolor=fig.get_facecolor())
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Compute the small-set checks and speed, the 2 mm splash gates and backlog burn-down "
            "metrics, and render review/progress_summary.png."
        )
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Path to the repository root (default: parent of scripts/).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output PNG path (default: <repo-root>/review/progress_summary.png).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print only the machine-readable JSON summary to stdout.",
    )
    args = parser.parse_args()

    repo_root = args.repo_root.resolve()
    out_path = args.out.resolve() if args.out else (repo_root / "review" / "progress_summary.png")

    north_star = load_north_star(repo_root)
    statuses = classify_backlog_items(repo_root)
    backlog = compute_backlog_timeline(repo_root, statuses)
    small = load_small_set(repo_root)
    render_figure(small, backlog, out_path)

    payload = {
        "north_star": small,
        "last_accepted_2mm_splash": north_star,
        "backlog": backlog,
        "output_png": str(out_path),
    }

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"2 mm splash gates: {north_star['m1_109_1s_passed']}/{north_star['total_gates']} "
            f"gates pass at 1.0 s (M1-109, up from {north_star['m1_108_1s_passed']}/{north_star['total_gates']} in M1-108 "
            f"and {north_star['m1_101_1s_passed']}/{north_star['total_gates']} in M1-101)"
        )
        print(
            f"Backlog: total={backlog['total']}, burned_down={backlog['burned_down']} "
            f"(done={backlog['done']}, closed/stopped={backlog['closed_stopped']}), "
            f"remaining_open={backlog['remaining_open']} {backlog['open_counts']}"
        )
        print(f"Wrote: {out_path}")
        print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
