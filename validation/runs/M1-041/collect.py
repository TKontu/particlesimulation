#!/usr/bin/env python3
"""M1-041: raw output -> tracked compact files (LLM-built).
collect.py slices <M1-039 raw full dir> <M1-030 raw free_dp25_c50 dir>   -> slices.csv, premise.json (the raw frames give the committed profile.csv)
collect.py runs <out_dir> <M1-039 raw base dir>   -> histories/, incoming.csv, profile.csv, push.csv, runs.json, baseline.json
Histories and profiles are made by the M1-039 code; incoming.csv is its format with only the fluid within 60 mm of the jet axis."""
import gzip, json, sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "M1-039")]
import compact as C39
import state as S
F = C39.FMT.format


def put(name, head, rows): (HERE / name).write_text(head + "\n" + "".join(",".join(map(str, r)) + "\n" for r in rows))


def setting(case): return case["spacing_m"], case["wcsph"]["h_ratio"] * case["spacing_m"], case["wcsph"]["wall_layers"]


def frames(d): return [(f.stem[7:], C39.read_frame(f)) for f in sorted((d / "frames").glob("frame_t*.csv"))]


def slices(full, ref):
    M39 = HERE.parent / "M1-039"
    known = {tuple(l.split(",")[:3]): l for l in (M39 / "profile.csv").read_text().splitlines()[1:]}
    same, rows = {}, []
    for c in json.loads((M39 / "runs.json").read_text()):
        d = ref if c == "ref_dp25" else full / c
        case = json.loads((HERE.parent / "M1-030/cases/free_dp25_c50.json" if c == "ref_dp25" else M39 / f"cases/{c}.json").read_text())["dam_break"]
        fr = frames(d)
        got = [",".join([c, t, n, str(k), F(p), F(u)]) for t, a in fr for n, k, p, u in C39.profile(a, case["spacing_m"])[0]]
        same[c] = got == [l for k, l in known.items() if k[0] == c]
        rows += [[c, t, n, F(v)] for t, a in fr if 0.15 - 1e-6 < float(t) < 0.3 - 1e-6 for n, v in S.slice_density(a, *setting(case)).items()]
    put("slices.csv", "case,t_s,bin,density", rows)
    (HERE / "premise.json").write_text(json.dumps({"frames_give_committed_profile": same}, indent=1) + "\n")
    print(same)


def runs(out, base39):
    inc, prof, push, rec = [], [], [], {}
    for j in sorted((HERE / "cases").glob("*.json")):
        c, o, case = j.stem, out / j.stem, json.loads(j.read_text())["dam_break"]
        if not (o / "rc").exists(): continue
        dp, h, layers = setting(case)
        new = C39.history(o / "p.csv")[1]
        (HERE / "histories" / f"{c}.csv.gz").write_bytes(gzip.compress(new.encode(), 9, mtime=0))
        for t, a in frames(o):
            jet = np.abs(a[:, 1] - C39.AXIS) < 0.06
            s = a[jet & (C39.LX - a[:, 0] > C39.NEAR) & (C39.LX - a[:, 0] < C39.FAR)]
            v = [len(s) * dp ** 2 / (C39.FAR - C39.NEAR), np.median(s[:, 2]), np.mean(s[:, 2] ** 2), s[:, 3].mean()] if len(s) else [0.0] + [np.nan] * 3
            inc.append([c, t] + [F(x) for x in v] + [f"{a[jet, 0].min():.5f}"])
            prof += [[c, t, n, k, F(p), F(u)] for n, k, p, u in C39.profile(a, dp)[0]]
        for f in sorted(o.glob("state_t*.bin")):
            x, v, rho, v1, _, dt = S.read_state(f)
            s = S.State(x, v, rho, dp, h, layers, case["slab_layers"], case["wcsph"].get("wall_velocity") == "shepard")
            err = np.abs(s.acceleration() - ((v1 - v) / dt)[s.ids])[(C39.LX - s.x[: s.nf, 0] < 0.06) & (np.abs(s.x[: s.nf, 1] - C39.AXIS) < 0.03)].max()
            m, w = s.measure()
            for n, q in m.items(): push.append([c, f.stem[7:], n, q["n"]] + [F(q[k]) for k in ("p", "u2", "push", "dissipation", "density")] + [""])
            push.append([c, f.stem[7:], "wall", "", "", "", F(w["wall_push"]), F(w["wall_dissipation"]), "", f"{err:.1e}"])
        r = {"rc": int((o / "rc").read_text()), "last_time_s": float(new.rstrip().rsplit("\n", 1)[1].split(",")[0])}
        if (o / "r.json").exists():
            q = json.loads((o / "r.json").read_text())
            r |= {k: q[k] for k in ("fluid", "wall", "steps", "dt_s", "max_speed_m_s", "wall_time_s", "peak_device_bytes", "device")}
        rec[c] = r
    put("incoming.csv", "case,t_s,thickness_m,speed_median_m_s,speed2_mean_m2_s2,p_mean_pa,tail_x_m", inc)
    put("profile.csv", "case,t_s,bin,n,p_mean_pa,speed2_mean_m2_s2", prof)
    put("push.csv", "case,t_s,bin,n,p_mean_pa,speed2_mean_m2_s2,push_pa,dissipation_pa,density,max_acceleration_error_m_s2", push)
    (HERE / "runs.json").write_text(json.dumps(rec, indent=1) + "\n")
    same = {"p.csv": (out / "base/p.csv").read_bytes() == (base39 / "p.csv").read_bytes()}
    same["frames"] = all((out / "base/frames" / f.name).read_bytes() == f.read_bytes() for f in (base39 / "frames").glob("*.csv"))
    (HERE / "baseline.json").write_text(json.dumps({"base_identical_to_M1-039_raw": same}, indent=1) + "\n")
    print(same, rec)


if __name__ == "__main__":
    {"slices": slices, "runs": runs}[sys.argv[1]](Path(sys.argv[2]), Path(sys.argv[3]))
