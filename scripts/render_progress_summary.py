#!/usr/bin/env python3
"""Generate the compact progress summary figure and metrics for review/index.html.

Reads canonical 2 mm splash validation summaries (M1-081, M1-085, M1-097, M1-100,
M1-101, M1-108, M1-109) and numbered backlog items (backlog/items/M*.md + todo.md) to compute:
  1. 2 mm splash gate clearance (M1-109), kept as the last accepted state of the scheme. It was the
     North Star until the operator rulings small-cases-first and performance-first (2026-12-19); the new
     measure (small cases passing, speed against the accepted revision) replaces it once M1-118 has a run.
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
    north_star: dict[str, Any], backlog: dict[str, Any], out_path: Path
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

    fig, (ax1, ax2) = plt.subplots(
        1,
        2,
        figsize=(9.2, 4.35),
        dpi=150,
        gridspec_kw={"width_ratios": [1.18, 1.0], "wspace": 0.24},
    )
    fig.patch.set_facecolor("#fbfbfc")
    for ax in (ax1, ax2):
        ax.set_facecolor("#ffffff")

    # --- Panel (a): 2 mm Splash Gate Ratios (Value / Limit), last accepted state ---
    by_key = {g["key"]: g for g in north_star["gates"]}
    plot_keys = [
        "bath_spread_pct",
        "guard_growth_x",
        "ever_put_back_pct",
        "solid_wall_dp",
        "runaways_pct",
    ]
    labels = [
        "Bath spread\n(≤ 2.0%)",
        "Guard growth\n(≤ 1.20×)",
        "Ever put back\n(≤ 1.0%)",
        "Solid-wall depth\n(≤ 0.50 dp)",
        "Runaways\n(≤ 1.0%)",
    ]

    y = np.arange(len(plot_keys))
    h = 0.24

    r101 = [by_key[k]["m1_101_1s"] / by_key[k]["limit"] for k in plot_keys]
    r108 = [by_key[k]["m1_108_1s"] / by_key[k]["limit"] for k in plot_keys]
    r109 = [by_key[k]["m1_109_1s"] / by_key[k]["limit"] for k in plot_keys]

    # Subtle pass/miss background bands
    ax1.axvspan(0.0, 1.0, color="#ecfdf5", alpha=0.55, zorder=0)
    ax1.axvspan(1.0, 2.55, color="#fef2f2", alpha=0.55, zorder=0)
    ax1.axvline(1.0, color="#c62828", linestyle="--", linewidth=1.6, zorder=2)

    # Bars (top-to-bottom within each metric: M1-101 1.0s, M1-108 1.0s, M1-109 1.0s)
    ax1.barh(
        y - h,
        r101,
        height=h,
        color="#94a3b8",
        edgecolor="none",
        label="M1-101 (1.0 s, 6/8)",
        zorder=3,
    )
    ax1.barh(
        y,
        r108,
        height=h,
        color="#3b82f6",
        edgecolor="none",
        label="M1-108 (1.0 s, 7/8)",
        zorder=3,
    )

    m109_colors = [
        "#c62828" if not by_key[k]["m1_109_pass"] else "#15803d"
        for k in plot_keys
    ]
    ax1.barh(
        y + h,
        r109,
        height=h,
        color=m109_colors,
        edgecolor="#1f2937",
        linewidth=0.5,
        zorder=4,
    )

    # Context marker for M1-085 1.0 s bath spread (4.20% = 2.10x limit)
    m85_ratio = by_key["bath_spread_pct"]["m1_085_1s"] / by_key["bath_spread_pct"]["limit"]
    ax1.scatter(
        [m85_ratio],
        [0],
        marker="D",
        s=34,
        color="#6b7280",
        edgecolor="#111827",
        linewidth=0.6,
        zorder=5,
    )
    ax1.annotate(
        "M1-085 1s\n(4.20%)",
        xy=(m85_ratio, 0),
        xytext=(m85_ratio - 0.14, 0.72),
        fontsize=7.2,
        color="#4b5563",
        ha="center",
        va="top",
        arrowprops={"arrowstyle": "->", "color": "#6b7280", "lw": 0.8},
    )

    # Exact raw value annotations for M1-109 (1.00 s)
    raw_labels = [
        f"{by_key['bath_spread_pct']['m1_109_1s']:.2f}% PASS",
        f"{by_key['guard_growth_x']['m1_109_1s']:.2f}× PASS",
        f"{by_key['ever_put_back_pct']['m1_109_1s']:.3f}% PASS",
        f"{by_key['solid_wall_dp']['m1_109_1s']:.2f} dp PASS",
        f"{by_key['runaways_pct']['m1_109_count']} PASS",
    ]
    for idx, (val, txt) in enumerate(zip(r109, raw_labels)):
        color = "#991b1b" if not by_key[plot_keys[idx]]["m1_109_pass"] else "#166534"
        x_pos = max(val, 0.02) + 0.04
        ax1.text(
            x_pos,
            idx + h,
            txt,
            va="center",
            ha="left",
            fontsize=7.6,
            fontweight="bold",
            color=color,
            zorder=6,
        )

    ax1.set_yticks(y)
    ax1.set_yticklabels(labels, fontsize=8.2, color="#1f2328")
    ax1.invert_yaxis()
    ax1.set_xlim(0.0, 2.52)
    ax1.set_xlabel("Ratio to acceptance limit (value / limit; ≤ 1.0 passes)", fontsize=8.2, color="#1f2328")
    ax1.set_title(
        f"(a) Last accepted: 2 mm Splash Gates ({north_star['m1_109_1s_passed']}/{north_star['total_gates']} pass at 1.0 s)",
        fontsize=9.1,
        fontweight="bold",
        color="#111827",
        pad=8,
    )
    ax1.text(
        1.03,
        4.48,
        "1.0× limit",
        color="#c62828",
        fontsize=7.6,
        fontweight="bold",
        va="bottom",
        ha="left",
    )
    ax1.grid(axis="x", linestyle=":", alpha=0.45, color="#94a3b8", zorder=1)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    # Compact legend for panel (a)
    handles_a = [
        mpatches.Patch(color="#94a3b8", label="M1-101 (1.0s, 6/8)"),
        mpatches.Patch(color="#3b82f6", label="M1-108 (1.0s, 7/8)"),
        mpatches.Patch(facecolor="#15803d", edgecolor="#1f2937", lw=0.5, label="M1-109 (1.0s, 8/8 PASS)"),
    ]
    ax1.legend(
        handles=handles_a,
        loc="lower right",
        fontsize=7.1,
        frameon=True,
        facecolor="#ffffff",
        edgecolor="#e2e8f0",
        ncol=1,
        borderpad=0.35,
        handlelength=1.1,
    )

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
        "2 mm Leprince splash runs (LLM-built, not expert-reviewed) · Dashed line = acceptance limit · Backlog = numbered M0/M1 items",
        ha="center",
        va="bottom",
        fontsize=7.6,
        color="#4b5563",
    )

    fig.subplots_adjust(left=0.145, right=0.965, top=0.89, bottom=0.17, wspace=0.25)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=150, facecolor=fig.get_facecolor())
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Compute the last accepted 2 mm splash gate clearance and backlog burn-down "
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
    render_figure(north_star, backlog, out_path)

    payload = {
        "north_star": north_star,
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
