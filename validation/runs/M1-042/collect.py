#!/usr/bin/env python3
"""M1-042: raw output -> tracked compact files (LLM-built). collect.py <out_dir> <M1-021 raw 3090_0 dir>
-> histories/, push.csv, balance.csv, runs.json, premise.json. One raw state in memory at a time."""
import gzip, json, sys
from pathlib import Path
import numpy as np
import corner as K

HERE = Path(__file__).resolve().parent
RAW = {"nom": "dp5_c50_nom_r1", "p1e-6": "dp5_c50_p1e-6", "m2e-5": "dp5_c50_m2e-5"}
F = "{:.6e}".format


def main(out, raw21):
    push, bal, rec, same = [], [], {}, {}
    for c, name in RAW.items():
        o = out / c
        if not (o / "rc").exists(): continue
        text = (o / "p.csv").read_text()
        known = gzip.decompress((HERE.parent / f"M1-021/histories/3090_0__{name}_s1.csv.gz").read_bytes()).decode()
        rows = [r.split(",") for r in text.splitlines()]
        k = [rows[0].index(n) for n in known.splitlines()[0].split(",")]
        t0 = float(known.splitlines()[1].split(",")[0])
        cut = "\n".join(",".join(r[i] for i in k) for r in [rows[0]] + [r for r in rows[1:] if float(r[0]) >= t0]) + "\n"
        same[c] = {"whole_probe_file_equals_raw_M1-021": text == (raw21 / f"{name}.csv").read_text(), "sensor_1_equals_committed_history": cut.splitlines() == known.splitlines()}
        (HERE / "histories" / f"{c}.csv.gz").write_bytes(gzip.compress(cut.encode(), 9, mtime=0))
        worst, size = [0.0, 0.0], 0
        for f in sorted(o.glob("state_t*.bin")):
            size += f.stat().st_size
            x, v, rho, v1, t, dt = K.read_state(f)
            s = K.Corner(x, v, rho)
            ref = (v1 - v) / dt
            ref[:, 0] *= -1
            m = (s.x[: s.nf, 0] < K.RD - 2 * K.H) & (s.x[: s.nf, 1] < K.RY - 2 * K.H)
            if m.any(): worst = np.maximum(worst, [np.abs(s.acceleration() - ref[s.ids])[m].max(), np.abs(ref[s.ids][m]).max()])
            for h in K.HEIGHTS:
                b, w = s.box(h), s.patch(h)
                push.append([c, f"{t:.8f}", h, b["n"]] + [F(b[q]) for q in ("reading", "push", "push_yy", "dissipation", "density", "empty")] + [F(q) for q in w])
            for q in K.CONTROL: bal.append([c, f"{t:.8f}", *q] + [F(v) for v in s.control(*q).values()])
        r = {"rc": int((o / "rc").read_text()), "last_time_s": float(rows[-1][0]), "states": len(list(o.glob("state_t*.bin"))), "raw_state_bytes": size,
             "max_acceleration_error_m_s2": float(f"{worst[0]:.1e}"), "max_acceleration_m_s2": float(f"{worst[1]:.4g}")}
        if (o / "r.json").exists():
            q = json.loads((o / "r.json").read_text())
            r |= {k: q[k] for k in ("fluid", "wall", "steps", "dt_s", "max_speed_m_s", "wall_time_s", "peak_device_bytes", "device")}
        rec[c] = r
    def put(name, head, rs): (HERE / name).write_text(head + "\n" + "".join(",".join(map(str, r)) + "\n" for r in rs))
    put("push.csv", "case,t_s,height_m,n,reading_pa,push_pa,push_yy_pa,dissipation_pa,density,empty,wall_push_pa,wall_dissipation_pa,wall_viscous_pa", push)
    put("balance.csv", "case,t_s,length_m,height_m,momentum,wall,far,floor,top,flux_far,flux_top,sum_ma", bal)
    (HERE / "runs.json").write_text(json.dumps(rec, indent=1) + "\n")
    (HERE / "premise.json").write_text(json.dumps(same, indent=1) + "\n")
    print(json.dumps([same, rec], indent=1))


if __name__ == "__main__": main(Path(sys.argv[1]), Path(sys.argv[2]))
