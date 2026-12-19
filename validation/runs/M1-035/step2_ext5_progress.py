#!/usr/bin/env python3
"""Progress picture and verdict.py word for the 3 mm run of the M1-035 Step 2 extension (R26/A50), after it reached 5.0 s.

LLM-built (R26 planner, supervised round 1 after the Claude switch), not expert-reviewed. A progress note for the review
page: the records of the extension (both spacings, analysis, notes) are the deliverable of R26/A50, not this script.

Usage:
  python3 validation/runs/M1-035/step2_ext5_progress.py [/work/particlesimulation/.agent-runs/R26/M1-035-out]

Reads a fixed list of raw files (below) and writes step2_ext5_progress.json and step2_ext5_progress_3mm_slices.png beside
this file. Two runs give byte-identical outputs.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import step2_3mm_2mm_analyse as S2  # noqa: E402  (csv_frame_to_state, colours, the slice renderer loader)

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

RUN = "base_3mm"
FRAMES = (  # (file below RAW, what it is)
    ("step2_base_3mm/frame_4.csv", "end of the first leg"),
    ("ext5/frames_base_3mm/frame_3.csv", "extension"),
    ("ext5/frames_base_3mm/frame_4.csv", "end of the extension"),
)
RECORD = "ext5/base_3mm.json"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("raw_dir", nargs="?", default=S2.DEFAULT_RAW, type=pathlib.Path)
    raw = ap.parse_args().raw_dir.resolve()
    record = S2.need(raw, RECORD)
    case = S2.load_json(record)["case"]

    with tempfile.TemporaryDirectory() as tmp:
        out = pathlib.Path(tmp) / "verdict.json"
        r = subprocess.run([sys.executable, "-I", str(HERE / "verdict.py"), str(record), "--out", str(out)],
                           capture_output=True, text=True)
        if not out.exists():
            sys.exit(f"verdict.py wrote nothing (exit {r.returncode}): {r.stderr[-400:]}")
        verdict = json.loads(out.read_text())

        rs = S2.load_module("render_2d_slices", S2.ROOT / "scripts" / "render_2d_slices.py")
        blues = LinearSegmentedColormap.from_list("blues_from_0", plt.get_cmap("Blues")(np.linspace(0.15, 1.0, 256)))
        fig, axes = plt.subplots(1, len(FRAMES), figsize=(6.0 * len(FRAMES), 4.9), constrained_layout=True, squeeze=False,
                                 sharex=True, sharey=True)
        frames, sc = [], None
        for ax, (rel, what) in zip(axes[0], FRAMES):
            state = pathlib.Path(tmp) / (rel.replace("/", "_") + ".bin")
            t_s, rows = S2.csv_frame_to_state(S2.need(raw, rel), state)
            sc, _, shown = rs.render_slice_panel(ax, state, case, plane="xy", color_by="speed", vmin=0.0, vmax=S2.SPEED_VMAX)
            sc.set_cmap(blues)
            ax.set_title(f"{RUN}, t = {t_s:.2f} s ({what}): {shown:,} of {rows:,} oil particles in the slab", fontsize=9.2, pad=5)
            ax.set_xlabel("x [mm]")
            frames.append({"file": rel, "sha256": S2.sha256_file(raw / rel), "time_s": round(t_s, 6), "particles": rows, "shown_in_slab": shown})
        axes[0, 0].set_ylabel("y [mm]")
        cbar = fig.colorbar(sc, ax=list(axes[0]), label="oil speed [m/s]", shrink=0.82, pad=0.01, extend="max")
        cbar.set_ticks([0, 2, 4, 6, 8])
        dp_mm = float(case["spacing_m"]) * 1e3
        fig.suptitle(f"M1-035 Step 2 extension, {RUN}: oil within {dp_mm:g} mm of the mid-depth plane at 3.0, 3.75 and 5.0 s, "
                     "coloured by speed (a picture, not a verdict)", fontsize=10.4, fontweight="bold")
        fig.savefig(HERE / "step2_ext5_progress_3mm_slices.png", dpi=140, metadata={"CreationDate": None})
        plt.close(fig)

    summary = {
        "what": "Progress note for the review page: the 3 mm run of the M1-035 Step 2 extension at 5.0 s. Not the record of R26/A50.",
        "basis": "LLM-built (R26 planner), not expert-reviewed. One run, base_3mm, program built at 601d43c, zero solver changes. "
                 "The word and every figure under verdict_py come from validation/runs/M1-035/verdict.py run on the one record.",
        "record": {"file": RECORD, "sha256": S2.sha256_file(record)},
        "frames": frames,
        "verdict_py": {"verdict": verdict["verdict"], "reasons": verdict["reasons"], "always_said": verdict["always_said"],
                       "measured_mL_s": verdict["measured_mL_s"], "U_exp_mL_s": verdict["U_exp_mL_s"], "run": verdict["runs"][0]},
    }
    (HERE / "step2_ext5_progress.json").write_text(json.dumps(summary, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    print(json.dumps(summary["verdict_py"], indent=1, sort_keys=True)[:6000])


if __name__ == "__main__":
    main()
