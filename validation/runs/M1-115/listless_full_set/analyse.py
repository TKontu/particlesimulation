#!/usr/bin/env python3
"""Official Decision 0033 §2 2000-step mixed_2mm and full small-set analysis for listless_float4 (R26/A91).

LLM-built, not expert-reviewed.

  analyse.py run-mixed2000 OUT --binary BIN   Run 2 repeats of 2000-step mixed_2mm (end_time_s=3.0136, --save-every 1)
  analyse.py judge OUT [--out-dir DIR] [--render-slices]
"""
import argparse
import hashlib
import json
import math
import os
import pathlib
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "validation/metrics/small_set"))
import judges  # noqa: E402
import run  # noqa: E402

NOTE = "LLM-built (R26/A91), not expert-reviewed"
TARGET_GPU_H_PER_S = 1.15
ACCEPTED_TORQUE_NM = 0.11936
TORQUE_TOL_REL = 0.02
MIXED2000_END_TIME_S = 3.0136
MIXED2000_SAVE_EVERY_S = 1
MIXED2000_MIN_STEPS = 1990
MIXED2000_REPEATS = ("R1", "R2")
STACK_OPTIONS = {
    "reorder_every": 1000,
    "wall_map_reach_test": True,
    "wall_map_half": True,
    "shift_single_precision": True,
    "listless_float4": True,
}
# Locked-scheme baseline stop times for film cases (film_cases_first_run / Decision 0033 §1)
KNOWN_FILM_STOP_CASES = {"film_roll", "film_thin"}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def run_mixed2000(out, binary):
    """Run two repeats of official Decision 0033 §2 2000-step mixed_2mm on one dedicated RTX A2000."""
    s = run.load_set()
    card = run.check_card(s)
    m_dir = out / "mixed_2000"
    m_dir.mkdir(parents=True, exist_ok=True)
    bin_copy = m_dir / "program_binary"
    if not bin_copy.exists():
        shutil.copy(binary, bin_copy)
    cases_dir = m_dir / "cases"
    if not cases_dir.exists():
        paths = run.write_cases(s, ["mixed_2mm"], cases_dir)
        taken = run.where_options_go(bin_copy, paths, s, STACK_OPTIONS)
        run.write_options(paths, s, STACK_OPTIONS, taken)
        state_src = pathlib.Path(s["state"]["path"])
        run.check_state(s, state_src)
        state = run.start_state(state_src, taken, s, m_dir)
        run.goes_on(bin_copy, paths, s, state)
        rev = run.identify(bin_copy, paths, s)
        meta = {
            "note": NOTE,
            "card": card,
            "lease": os.environ.get("GQ_LEASE"),
            "revision": rev,
            "binary_sha256": sha256(bin_copy),
            "scheme_sha256": s["scheme"]["sha256"],
            "base_state_sha256": s["state"]["sha256"],
            "resume_state": state.name,
            "resume_state_sha256": sha256(state),
            "end_time_s": MIXED2000_END_TIME_S,
            "save_every_s": MIXED2000_SAVE_EVERY_S,
            "options": {"asked": STACK_OPTIONS, "cases": taken},
        }
        (m_dir / "run.json").write_text(json.dumps(meta, indent=1) + "\n")
    else:
        meta = json.loads((m_dir / "run.json").read_text())
        state = m_dir / meta["resume_state"]

    # Override mixed_2mm end_time_s and time_limit_s in a shallow copy of s for run_leg
    s2000 = json.loads(json.dumps(s))
    s2000["cases"]["mixed_2mm"]["end_time_s"] = MIXED2000_END_TIME_S
    s2000["cases"]["mixed_2mm"]["time_limit_s"] = 600
    case_path = cases_dir / "mixed_2mm.json"

    for rep in MIXED2000_REPEATS:
        d = m_dir / rep
        if (d / "leg.json").exists():
            print(f"mixed_2000/{rep}: already exists, skipping", flush=True)
            continue
        run.run_leg(s2000, "mixed_2mm", bin_copy, case_path, d, card, state=state, save=MIXED2000_SAVE_EVERY_S)
    return 0


def parse_mixed2000_repeat(s, d):
    """Parse one 2000-step mixed_2mm repeat folder."""
    leg_file = d / "leg.json"
    if not leg_file.exists():
        return {"status": "missing", "why": "not run"}
    leg = json.loads(leg_file.read_text())
    if leg.get("timed_out"):
        return {"status": "stopped", "why": "timed out"}
    rec_path = d / "record.json"
    if not rec_path.exists():
        return {"status": "stopped", "why": "record.json missing"}
    rec = json.loads(rec_path.read_text())
    scene = rec["scene"]
    before = judges.order_test().state_head(pathlib.Path(leg["state"]))[1]
    sp = judges.speed(rec, before)
    sim_s = sp["steps"] * scene["dt_s"]
    gpu_h_per_sim_s = (sp["loop_s"] / 3600.0) / sim_s if sim_s > 0 else None

    pids = {x.split(",")[-1].strip() for x in (d / "apps.csv").read_text().splitlines() if "," in x} if (d / "apps.csv").exists() else set()
    alone = None if not pids or not leg.get("loggers_ran") else len(pids) == 1

    clock = None
    end_ts = leg.get("record_written")
    total_s = sp["loop_s"] + sp["saving_s"]
    if end_ts is not None and (d / "smi.csv").exists():
        try:
            k = judges.order_test().clocks(d / "smi.csv", end_ts - total_s, end_ts)
            clock = {
                "mhz": k["clock_mhz"],
                "samples": k["samples"],
                "power_w": k["power_w"],
                "temperature_c": k["temperature_c"],
                "enough": k["samples"] >= s["clock_coverage"] * (total_s - 2),
            }
        except (ValueError, OSError):
            clock = None

    mixed_vals = judges.mixed(rec, s["cases"]["mixed_2mm"])
    prog_ok = scene["acceptance"]["pass"] is True
    nl = scene.get("performance", {}).get("neighbour_lists") or {}
    wm = scene.get("wall_map") or {}
    torque = mixed_vals["torque_nm"]
    torque_rel_diff = (torque - ACCEPTED_TORQUE_NM) / ACCEPTED_TORQUE_NM if torque is not None else None

    problems = []
    if sp["steps"] < MIXED2000_MIN_STEPS:
        problems.append(f"only {sp['steps']} steps (expected >= {MIXED2000_MIN_STEPS})")
    if rec["device"].get("name") != s["device"]:
        problems.append(f"wrong device {rec['device'].get('name')}")
    if alone is not True:
        problems.append("card was shared or unknown")
    if not clock or not clock["enough"]:
        problems.append("clock coverage < 80%")

    acc_problems = []
    if not mixed_vals["ledger_closes"]:
        acc_problems.append("ledger does not close")
    if mixed_vals["runaways"] is None or mixed_vals["runaways"] > 1:
        acc_problems.append(f"runaways={mixed_vals['runaways']} > 1")
    if not prog_ok:
        acc_problems.append("program_checks is false")
    if torque_rel_diff is None or abs(torque_rel_diff) > TORQUE_TOL_REL:
        acc_problems.append(f"torque {torque} outside +-2% of {ACCEPTED_TORQUE_NM}")
    if nl.get("layout") != "listless_float4" or nl.get("entries") != 0:
        acc_problems.append(f"neighbour_lists={nl} not listless_float4 with 0 entries")

    return {
        "status": "done",
        "revision": rec["code_revision"],
        "device": rec["device"].get("name"),
        "pci": rec["device"].get("pci_bus_id"),
        "alone": alone,
        "clock": clock,
        "steps": sp["steps"],
        "particles": sp["particles"],
        "simulated_s": sim_s,
        "loop_s": sp["loop_s"],
        "saving_s": sp["saving_s"],
        "psps": sp["psps"],
        "m_psps": sp["psps"] / 1e6,
        "gpu_h_per_sim_s": gpu_h_per_sim_s,
        "peak_memory_mib": sp["peak_memory_mib"],
        "torque_nm": torque,
        "torque_rel_diff_pct": 100.0 * torque_rel_diff if torque_rel_diff is not None else None,
        "runaways": mixed_vals["runaways"],
        "ledger_closes": mixed_vals["ledger_closes"],
        "program_checks": prog_ok,
        "neighbour_lists": nl,
        "wall_map_stored_as": wm.get("stored_as"),
        "stages": sp["stages"],
        "validity_problems": problems,
        "accuracy_problems": acc_problems,
    }


def evaluate(mixed_reps, full_result):
    """Apply pre-committed RULES.md verdict logic (pure function for unit testing)."""
    open_reasons = []
    acc_failures = []
    speed_failures = []

    # 1. Evaluate mixed_2000 repeats
    for name in MIXED2000_REPEATS:
        r = mixed_reps.get(name)
        if not r or r.get("status") != "done":
            open_reasons.append(f"mixed_2000/{name}: missing or not done")
            continue
        for p in r.get("validity_problems", []):
            open_reasons.append(f"mixed_2000/{name}: {p}")
        for p in r.get("accuracy_problems", []):
            acc_failures.append(f"mixed_2000/{name}: {p}")

    mean_gpu_h = None
    mean_m_psps = None
    repeat_diff_pct = None
    r1, r2 = mixed_reps.get("R1"), mixed_reps.get("R2")
    if r1 and r2 and r1.get("status") == "done" and r2.get("status") == "done":
        repeat_diff = abs(r2["psps"] / r1["psps"] - 1.0)
        repeat_diff_pct = 100.0 * repeat_diff
        if repeat_diff > 0.02:
            open_reasons.append(f"mixed_2000 repeat diff {repeat_diff_pct:.2f}% > 2.0%")
        mean_gpu_h = 0.5 * (r1["gpu_h_per_sim_s"] + r2["gpu_h_per_sim_s"])
        mean_m_psps = 0.5 * (r1["m_psps"] + r2["m_psps"])
        if mean_gpu_h > TARGET_GPU_H_PER_S:
            speed_failures.append(f"mixed_2000 mean {mean_gpu_h:.4f} GPU-h/s > {TARGET_GPU_H_PER_S} GPU-h/s")

    # 2. Evaluate full small set
    full_summary = {
        "total_cases": 0,
        "passes_checks": 0,
        "passes_was_failing_checks": 0,
        "fails_known_checks": 0,
        "fails_new_checks": 0,
        "fails_known_worse_checks": 0,
        "cannot_be_told_checks": 0,
        "cannot_be_told_single_draw_dam": 0,
        "stopped_cases": [],
        "known_film_stopped_cases": [],
        "refused_or_missing_cases": [],
    }
    if not full_result or "cases" not in full_result:
        open_reasons.append("full_set: result.json missing")
    else:
        full_summary["total_cases"] = len(full_result["cases"])
        for c in full_result["cases"]:
            cname = c["case"]
            st = c["status"]
            if st in ("refused", "missing"):
                full_summary["refused_or_missing_cases"].append(cname)
                open_reasons.append(f"full_set/{cname}: {st} ({c.get('why', '')})")
                continue
            if st == "stopped":
                if cname in KNOWN_FILM_STOP_CASES:
                    full_summary["known_film_stopped_cases"].append({"case": cname, "why": c.get("why", "")})
                else:
                    full_summary["stopped_cases"].append({"case": cname, "why": c.get("why", "")})
                    acc_failures.append(f"full_set/{cname}: stopped ({c.get('why', '')})")
                continue
            for chk_name, chk in c.get("checks", {}).items():
                w = chk["word"]
                if w == "passes":
                    full_summary["passes_checks"] += 1
                elif w == "passes, was failing":
                    full_summary["passes_was_failing_checks"] += 1
                elif w == "fails, known":
                    full_summary["fails_known_checks"] += 1
                elif w == "fails, new":
                    full_summary["fails_new_checks"] += 1
                    acc_failures.append(f"full_set/{cname}.{chk_name}: fails, new ({chk.get('value')})")
                elif w == "fails, known and worse":
                    full_summary["fails_known_worse_checks"] += 1
                    acc_failures.append(f"full_set/{cname}.{chk_name}: fails, known and worse ({chk.get('value')})")
                elif w == "cannot be told":
                    if cname == "dam_5mm" and "one draw never passes" in chk.get("why", ""):
                        full_summary["cannot_be_told_single_draw_dam"] += 1
                    else:
                        full_summary["cannot_be_told_checks"] += 1
                        open_reasons.append(f"full_set/{cname}.{chk_name}: cannot be told ({chk.get('why', '')})")

    if acc_failures:
        verdict, exit_code = "fail_accuracy", 1
    elif open_reasons:
        verdict, exit_code = "cannot_be_told", 3
    elif speed_failures:
        verdict, exit_code = "fail_speed", 1
    else:
        verdict, exit_code = "pass_decision_0033", 0

    return {
        "verdict": verdict,
        "exit_code": exit_code,
        "mean_gpu_h_per_sim_s": mean_gpu_h,
        "mean_m_psps": mean_m_psps,
        "repeat_diff_pct": repeat_diff_pct,
        "accuracy_failures": acc_failures,
        "speed_failures": speed_failures,
        "open_reasons": open_reasons,
        "full_set_summary": full_summary,
    }


def render_slices(out, png_path):
    """Build a 2x2 composite 2D spatial particle slice PNG from mixed_2mm (2000-step) and full_set cases."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.image as mpimg
    import matplotlib.pyplot as plt

    # First ensure mixed_2000/R1 has a watch dir + slices.png via render_2d_slices.py
    r1 = out / "mixed_2000/R1"
    r1_png = r1 / "slices.png"
    if not r1_png.exists() and (r1 / "record.json").exists():
        rec = json.loads((r1 / "record.json").read_text())
        states = sorted((r1 / "states").glob("*.bin"))
        watch = r1 / "watch"
        if states and not watch.exists():
            judges.bridge(rec, states, watch)
        r1_slices = run.slices(r1)
        if not r1_slices or not pathlib.Path(r1_slices).exists():
            r1_png = None

    panels = [
        ("mixed_2mm (2000 steps, t = 3.0136 s, listless_float4)", r1 / "slices.png"),
        ("splash_4mm (full small set, listless_float4)", out / "full_set/splash_4mm/slices.png"),
        ("dam_5mm (full small set, listless_float4)", out / "full_set/dam_5mm/slices.png"),
        ("two_rollers (full small set, listless_float4)", out / "full_set/two_rollers/slices.png"),
    ]
    available = [(title, p) for title, p in panels if p.exists()]
    if not available:
        return None
    fig, axes = plt.subplots(2, 2, figsize=(14, 10), dpi=130)
    for ax, (title, p) in zip(axes.flat, available):
        ax.imshow(mpimg.imread(p))
        ax.set_title(title, fontsize=10, fontweight="bold")
        ax.axis("off")
    for ax in list(axes.flat)[len(available):]:
        ax.axis("off")
    fig.suptitle("M1-115 listless_float4 full-set & 2000-step mixed_2mm 2D particle slices (RTX A2000)", fontsize=12)
    fig.tight_layout()
    fig.savefig(png_path, bbox_inches="tight")
    plt.close(fig)
    return str(png_path)


def format_table(mixed_reps, eval_res, full_result):
    lines = [
        "# Official Decision 0033 §2 2000-Step `mixed_2mm` & Full Small-Set Verification (`listless_float4`)",
        "",
        f"{NOTE}. Pre-committed rules: [RULES.md](RULES.md). Verdict: **`{eval_res['verdict']}`**.",
        "",
        "## 1. Official Decision 0033 §2 Speed Measure (`mixed_2mm`, 2000 steps from `base_2mm_3s.bin`)",
        "",
        "| repeat | steps | sim time [ms] | loop [s] | M ps/s | GPU-h/s | VRAM [MiB] | clock [MHz] | torque [N m] | diff vs 0.11936 | runaways | listless |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for name in MIXED2000_REPEATS:
        r = mixed_reps.get(name, {})
        if r.get("status") != "done":
            lines.append(f"| `{name}` | - | - | - | - | - | - | - | - | - | - | {r.get('status', 'missing')} |")
            continue
        clk = f"{r['clock']['mhz']:.1f}" if r.get("clock") else "-"
        ll_ok = f"{r['neighbour_lists'].get('layout')} ({r['neighbour_lists'].get('entries')})"
        lines.append(
            f"| `{name}` | {r['steps']} | {1e3 * r['simulated_s']:.3f} | {r['loop_s']:.2f} | "
            f"{r['m_psps']:.3f} | **{r['gpu_h_per_sim_s']:.4f}** | {r['peak_memory_mib']:.1f} | {clk} | "
            f"{r['torque_nm']:.5f} | {r['torque_rel_diff_pct']:+.2f}% | {r['runaways']} | `{ll_ok}` |"
        )
    if eval_res["mean_gpu_h_per_sim_s"] is not None:
        lines.append(
            f"\n- **Mean:** **{eval_res['mean_gpu_h_per_sim_s']:.4f} GPU-h/s** "
            f"(target `<= 1.15 GPU-h/s`), **{eval_res['mean_m_psps']:.3f} M ps/s**, "
            f"repeat difference **{eval_res['repeat_diff_pct']:.2f}%** (limit `<= 2.0%`)."
        )
    lines += [
        "",
        "## 2. Full Small Set (`run.py full --with ...`)",
        "",
        "| case | status | check | value | limit | accepted | word | M ps/s | speed vs accepted |",
        "| --- | --- | --- | ---: | --- | ---: | --- | ---: | ---: |",
    ]
    if full_result:
        for c in full_result.get("cases", []):
            sp = f"{c['speed']['psps'] / 1e6:.3f}" if c.get("speed") and not c.get("speed_unusable") else "-"
            ratio = f"{c['speed_against_accepted']:.2f}x" if c.get("speed_against_accepted") else "-"
            if not c.get("checks"):
                lines.append(f"| `{c['case']}` | {c['status']} | - | - | - | - | **{c['word']}**: {c.get('why', '')} | {sp} | {ratio} |")
                continue
            for idx, (chk, q) in enumerate(c["checks"].items()):
                cname = f"`{c['case']}`" if idx == 0 else ""
                st = c["status"] if idx == 0 else ""
                val = f"{run.show(q['value'])} {q['unit']}".strip()
                acc = run.show(q["accepted"])
                w = q["word"] + (f": {q['why']}" if q.get("why") else "")
                lines.append(f"| {cname} | {st} | `{chk}` | {val} | {run.limit_text(q['limit'])} | {acc} | {w} | {sp if idx == 0 else ''} | {ratio if idx == 0 else ''} |")
    return "\n".join(lines) + "\n"


def judge_cmd(out, out_dir, do_slices):
    s = run.load_set()
    mixed_meta = json.loads((out / "mixed_2000/run.json").read_text()) if (out / "mixed_2000/run.json").exists() else {}
    mixed_reps = {name: parse_mixed2000_repeat(s, out / "mixed_2000" / name) for name in MIXED2000_REPEATS}
    full_path = out / "full_set/result.json"
    full_result = json.loads(full_path.read_text()) if full_path.exists() else None
    eval_res = evaluate(mixed_reps, full_result)

    raw_files = {}
    for rel in (
        "wall_read.log",
        "check_full.log",
        "mixed_2000/run.json",
        "mixed_2000/R1/record.json",
        "mixed_2000/R2/record.json",
        "full_set/run.json",
        "full_set/result.json",
        "full_set/table.md",
    ):
        p = out / rel
        if p.is_file():
            raw_files[rel] = {"bytes": p.stat().st_size, "sha256": sha256(p)}

    result = {
        "note": NOTE,
        "rules": "validation/runs/M1-115/listless_full_set/RULES.md",
        "raw_dir": str(out),
        "verdict": eval_res["verdict"],
        "exit_code": eval_res["exit_code"],
        "mixed_2000_meta": mixed_meta,
        "mixed_2000_repeats": mixed_reps,
        "mixed_2000_summary": {
            "mean_gpu_h_per_sim_s": eval_res["mean_gpu_h_per_sim_s"],
            "target_gpu_h_per_sim_s": TARGET_GPU_H_PER_S,
            "mean_m_psps": eval_res["mean_m_psps"],
            "repeat_diff_pct": eval_res["repeat_diff_pct"],
        },
        "full_set_summary": eval_res["full_set_summary"],
        "full_set_options": (full_result or {}).get("options"),
        "full_set_words": (full_result or {}).get("words"),
        "accuracy_failures": eval_res["accuracy_failures"],
        "speed_failures": eval_res["speed_failures"],
        "open_reasons": eval_res["open_reasons"],
        "raw_sha256": raw_files,
    }
    table_md = format_table(mixed_reps, eval_res, full_result)

    target_dir = pathlib.Path(out_dir) if out_dir else out
    target_dir.mkdir(parents=True, exist_ok=True)
    if do_slices:
        png = render_slices(out, target_dir / "slices_listless_full_set.png")
        result["slices_png"] = "slices_listless_full_set.png" if png else None
    (target_dir / "result.json").write_text(json.dumps(result, indent=1) + "\n")
    (target_dir / "table.md").write_text(table_md)
    if target_dir != out:
        (out / "result.json").write_text(json.dumps(result, indent=1) + "\n")
        (out / "table.md").write_text(table_md)
    print(f"Verdict: {eval_res['verdict']} (exit {eval_res['exit_code']})")
    return eval_res["exit_code"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("run-mixed2000")
    p1.add_argument("out", type=pathlib.Path)
    p1.add_argument("--binary", type=pathlib.Path, required=True)
    p2 = sub.add_parser("judge")
    p2.add_argument("out", type=pathlib.Path)
    p2.add_argument("--out-dir", type=pathlib.Path)
    p2.add_argument("--render-slices", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "run-mixed2000":
        return run_mixed2000(args.out.absolute(), args.binary.absolute())
    return judge_cmd(args.out.absolute(), args.out_dir.absolute() if args.out_dir else None, args.render_slices)


if __name__ == "__main__":
    sys.exit(main())
