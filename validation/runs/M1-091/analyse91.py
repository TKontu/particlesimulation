#!/usr/bin/env python3
"""Analysis of M1-091 by RULES.md: analyse91.py NEW_RAW RAW_OF_M1_058 RAW_OF_M1_081 RAW_OF_M1_086 [4mm] -> summary.json, cover.png, cut.png. LLM-built.
All measures, words and windows are those of validation/runs/M1-089/analyse.py, called from there; new are the comparison with and without the option and the checks of RULES.md, "Clean enough".
With "4mm" only the decision on the 2 mm run is printed."""
import json, pathlib, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np

here = pathlib.Path(__file__).resolve().parent
new, old, raw81, raw86 = (pathlib.Path(a).resolve() for a in sys.argv[1:5])
only4 = "4mm" in sys.argv[5:]
sys.path.insert(0, str(here.parent / "M1-089"))
sys.argv = ["x", str(new), str(raw81), str(raw86), "."]
import analyse as A                                                                     # that of M1-089

RIM = A.W.RIM
EARLY, LAST, LATE, WHOLE = A.EARLY, A.LAST, A.LATE, (0.10, 0.30)
TWICE, HALF_DONE = 2 * RIM, 0.235
LIMITS = dict(excluded_share=0.01, deep_in_disk_and_walls_mL=1.0, clumps_near_the_disk=0.10, over_twice_rim_speed_mL=0.1)


def extra(job):
    """The measures of M1-089 for one state, the two further ones of RULES.md, and the split of the bath."""
    f, t, f0, dp = job
    r = A.look(job)
    p, v = A.load_state(f)
    _, disk, wall, house, _ = A.W.shape(p[:, [0, 2, 1]], A.W.geometry(dp))
    mL = dp**3 * 1e6
    for k, d in (("disk", disk), ("tank_wall", wall), ("housing", house)):
        r[f"deep_in_{k}_mL"] = float((d > 0.5 * dp).sum() * mL)
    r["deep_in_disk_and_walls_mL"] = sum(r[f"deep_in_{k}_mL"] for k in ("disk", "tank_wall", "housing"))
    r["over_twice_rim_speed_mL"] = float((np.linalg.norm(v, axis=1) > TWICE).sum() * mL)
    return r | {f"split_{k}": v for k, v in A.apart(job).items() if k != "t"}


def over(rows, w):
    return {q: A.num(A.mean([r[q] for r in A.at(rows, w)])) for q in rows[0] if q != "t"}


def clean(rows, w, mL_at_start, returns):
    """RULES.md, "Clean enough". In ours the oil that came through the window is on its way back and not excluded."""
    m = over(rows, w)
    out = {k: m[k] for k in LIMITS if k != "excluded_share"}
    out["excluded_share"] = None if returns else A.num(A.at(rows, w)[-1]["out_of_the_run_mL"] / mL_at_start)
    ok = {k: out[k] <= LIMITS[k] for k in LIMITS if out[k] is not None}
    return dict(values=out, passed=ok, clean_enough=all(ok.values()))


def effect(off, on):
    return "about the same" if 0.5 * off < on < 2 * off or off == on else "less" if on < off else "more"


def states(root, dp):
    A.dsph = root
    return A.theirs(dp)


def main():
    sizes = (0.004,) if only4 else (0.004, 0.002)
    name = {0.002: "2mm", 0.004: "4mm"}
    run = {(c, dp): q for dp in sizes for c, q in (("with", states(new, dp)), ("without", states(old, dp)), ("ours", A.mine(sorted(raw81.glob("both_2mm/state_*.bin"))[:61] if dp < 0.003 else sorted(raw86.glob("both_4mm/state_*.bin")))))}
    for dp in sizes:
        a, b = (A.load_state(run[c, dp][0][0])[0] for c in ("with", "without"))
        assert np.array_equal(a, b)                                                     # the same start particles in the same order
    start_mL = {dp: len(A.load_state(run["with", dp][0][0])[0]) * dp**3 * 1e6 for dp in sizes}
    with ProcessPoolExecutor(4) as pool:
        R = {k: list(pool.map(extra, [(f, t, q[0][0], k[1]) for f, t in q if t > 0.04])) for k, q in run.items()}
    info = {name[dp]: json.loads((new / f"splash_mdbc_{name[dp]}/exit.json").read_text()) | dict(reached_s=A.num(run["with", dp][-1][1], 4), frames=len(run["with", dp])) for dp in sizes}
    if only4:
        a, b = (over(R[c, 0.004], WHOLE)["in_the_disk_mL"] for c in ("with", "without"))
        go = info["4mm"]["exit_code"] == 0 and info["4mm"]["reached_s"] > 0.299 and a <= b
        print(json.dumps(dict(run=info["4mm"], in_the_disk_mean_mL_0_10_to_0_30_s=dict(with_option=a, without=b), two_mm_run_goes_ahead=bool(go)), indent=1))
        return
    known = json.loads((here.parent / "M1-089/summary.json").read_text())["side_by_side"]
    for q in known:                                                                     # ours and the runs without the option: the published numbers again
        dp, w = float(q["spacing"][0]) / 1e3, (q["from_s"], q["to_s"])
        for c, who in (("ours", "ours"), ("dualsphysics", "without")):
            got = over(R[who, dp], w)
            assert all(got[k] == v for k, v in q[c].items() if k in got), (q["spacing"], w, c)
        assert json.loads(json.dumps(A.words(R["ours", dp], R["without", dp], w))) == q["words"]
    side = []
    for dp, w in ((0.002, EARLY), (0.002, LAST), (0.002, LATE), (0.004, EARLY), (0.004, LATE)):
        end = min(w[1], run["with", dp][-1][1])
        row = dict(spacing=name[dp], from_s=w[0], to_s=A.num(end, 4))
        if end < w[1] - 2e-3:
            if w != LATE or end < HALF_DONE:
                side.append(row | dict(words=None, why="the run ended before"))
                continue
            w = (w[0], end)
        row["words"] = A.words(R["ours", dp], R["with", dp], w)
        for c in ("ours", "with", "without"):
            if run[c, dp][-1][1] > w[1] - 2e-3:
                rows = A.at(R[c, dp], w)
                row[c] = dict(states=len(rows), **over(R[c, dp], w), cover_lowest_highest=[A.num(f([r["fixed"] for r in rows])) for f in (min, max)], clean=clean(R[c, dp], w, start_mL[dp], c == "ours"))
        if "without" in row:
            row["option_did"] = {k: effect(row["without"][k], row["with"][k]) for k in ("in_the_disk_mL", "deep_in_disk_mL", "deep_in_tank_wall_mL", "deep_in_housing_mL", "clumps_near_the_disk", "out_of_the_run_mL", "fastest_m_s", "over_twice_rim_speed_mL")}
        side.append(row)
    keys = ("t", "fixed", "with_inside", "patches_covered", "gap", "sinking_mm", "sinking_without_missing_oil_mm", "deep_in_disk_and_walls_mL", "in_the_disk_mL", "clumps_near_the_disk", "fastest_m_s", "out_of_the_run_mL", "split_loss", "split_spread")
    out = dict(note="LLM-built, not expert-reviewed. Rules: RULES.md. DualSPHysics is a comparison, not the truth. No flow is compared with the measurement. with / without: DualSPHysics with and without NoPenetration.",
               published_numbers_of_m1_089_repeated=True, limits=LIMITS, runs=info, side_by_side=side,
               series={f"{c}_{name[dp]}": dict(columns=list(keys), rows=[[A.num(r[k]) for k in keys] for r in q[::2 if c != "ours" else 1]]) for (c, dp), q in R.items()},
               sha256_of_the_list_of_digests={f"{c}_{name[dp]}": dict(files=len(q), sha256=A.digest([f for f, _ in q])) for (c, dp), q in run.items()})
    (here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
    import pictures91
    pictures91.draw(here, run, R, A.load_state, A.CENTRE)


if __name__ == "__main__":
    main()
