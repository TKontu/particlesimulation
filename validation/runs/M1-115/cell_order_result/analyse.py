#!/usr/bin/env python3
"""Figures of the check of the cell order that looks first (M1-115, PR #300 at 1b818df). LLM-built, not expert-reviewed.

usage: python3 analyse.py RUN OUT      (as ../cell_order_first_result/analyse.py, whose functions it uses; no GPU)
RUN: the raw output of the check (NOTES.md). Caller: none, run by hand for the notes."""
import hashlib, json, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "cell_order_first_result"), str(HERE.parent / "speed_target")]
import analyse as first
import speed_target


def main(run, out):
    run, out = pathlib.Path(run), pathlib.Path(out)
    result = json.loads((run / "result.json").read_text())
    sha = {str(p.relative_to(run)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted([*run.glob("speed/*/??/record.json"), *run.glob("off/*/record.json"), *run.glob("long/*/record.json")])}
    hours = lambda rate: round(speed_target.hours_per_s(rate), 2)
    d = {"note": "LLM-built, not expert-reviewed", "run": "M1-115 cell order, lane m1-115-order-trigger (R26/A68), lease 5cdc867b74", "date": "2026-12-20",
         "program_old_A": "95b726eec5e95a50a57ddbf64487affd2e6b4c84", "program_new_B": "1b818df3ab3ee9c422f1b21d2cdb5fb821afa2d8", "card": "NVIDIA RTX A2000 12GB, GPU 4, alone",
         "gpu_hours_per_simulated_second_of_mixed_oil": {"basis": "calculated from the measured rate by speed_target.py (decision 0033)", "without_the_option": hours(result["speed"]["mixed_2mm"]["psps"]["A"]),
                                                        "with_it_2000_steps": hours(result["long"]["1000"]["psps"]), "target": 1.15},
         "check": result, "stages": {c: first.stages(run, c) for c in ("fresh_2mm", "splash_4mm", "mixed_2mm")}, "sha256_raw_records": sha}
    (out / "summary.json").write_text(json.dumps(d, indent=1) + "\n")
    first.picture(run, result, out / "slices_place_in_memory.png")
    print(json.dumps(d["gpu_hours_per_simulated_second_of_mixed_oil"]))
    for c, s in d["stages"].items():
        print(c, s["gpu_stage_sum_s"], {n: v["seconds"] for n, v in list(s["stages"].items())[:4]})


if __name__ == "__main__":
    main(*sys.argv[1:])
