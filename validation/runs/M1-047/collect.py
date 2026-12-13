#!/usr/bin/env python3
"""M1-047: raw output -> tracked compact files (LLM-built). The code of M1-043 (gap, budget), M1-041 (head, wall force) and M1-042 (dam break) is imported, not copied.
collect.py jet <out_dir> <raw M1-043 base dir> <raw M1-041 base dir> <raw M1-039 base dir>  -> jet/, head/, walls.csv
collect.py dam <out_dir>                                                                    -> dam/
`base` is read again from the raw M1-043 and M1-041 runs, so its rows must equal the committed ones (baseline.json). The raw directories are only read."""
import csv, gzip, importlib.util, json, sys, tempfile
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent


def load(item, name):
    """A script of another run record as a module of its own name; its folder goes first on the path for its own imports."""
    sys.path.insert(0, str(RUNS / item))
    spec = importlib.util.spec_from_file_location(f"{item}_{name}".replace("-", "_"), RUNS / item / f"{name}.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def beyond(x, lx, ly):
    """Fluid beyond a wall plane: how many, and the largest distance beyond (negative: the nearest particle is that far inside)."""
    d = np.maximum.reduce([-x[:, 0], x[:, 0] - lx, -x[:, 1], x[:, 1] - ly])
    return int((d > 0).sum()), float(d.max())


def committed(new, old):
    """Rows of `base` in a new table against the committed ones."""
    f = lambda p: [l for l in p.read_text().splitlines() if l.startswith("base,")]
    return f(new) == f(old)


def jet(out, b43, b41, b39):
    A, C = load("M1-043", "analyse"), load("M1-041", "collect")
    A.HERE, C.HERE = HERE / "jet", HERE / "head"
    rows = []
    for c, d in (("base", b43), ("walldens", out / "walldens")):
        for f in sorted(d.glob("track_t*.bin")):
            n, deep = beyond(np.fromfile(f, "<f4")[1:].reshape(-1, 15)[:, :2].astype(float), 1.61, 4.8)
            rows.append([c, f.stem[7:], n, f"{1e3 * deep:.4f}"])
    with open(HERE / "walls.csv", "w") as o: csv.writer(o, lineterminator="\n").writerows([["case", "t_s", "fluid_beyond_a_wall", "farthest_mm"]] + rows)
    for mod, base in ((A, b43), (C, b41)):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "base").symlink_to(base.resolve()); (t / "walldens").symlink_to((out / "walldens").resolve())
            mod.collect(t) if mod is A else mod.runs(t, b39)
    r = json.loads((HERE / "head/baseline.json").read_text())
    (HERE / "head/baseline.json").unlink()
    r["rows_of_base_equal_the_committed_ones"] = {f"{i}/{n}": committed(HERE / d / n, RUNS / i / n) for d, i, n in
        (("jet", "M1-043", "budget.csv"), ("jet", "M1-043", "rates.csv"), ("jet", "M1-043", "box.csv"), ("head", "M1-041", "profile.csv"), ("head", "M1-041", "incoming.csv"), ("head", "M1-041", "push.csv"))}
    (HERE / "baseline.json").write_text(json.dumps(r, indent=1) + "\n")
    print(json.dumps(r, indent=1))


def dam(out):
    """As M1-042 collect.py, without its comparison with M1-021 (a changed solver cannot equal it), and with the count beyond the walls."""
    K = load("M1-042", "corner")
    F, push, bal, rec, wall = "{:.6e}".format, [], [], {}, []
    cols = gzip.decompress((RUNS / "M1-042/histories/nom.csv.gz").read_bytes()).decode().splitlines()
    for c in ("nom", "p1e-6", "m2e-5"):
        o = out / c
        if not (o / "rc").exists(): continue
        rows = [r.split(",") for r in (o / "p.csv").read_text().splitlines()]
        k, t0 = [rows[0].index(n) for n in cols[0].split(",")], float(cols[1].split(",")[0])
        cut = "\n".join(",".join(r[i] for i in k) for r in [rows[0]] + [r for r in rows[1:] if float(r[0]) >= t0]) + "\n"
        (HERE / "dam/histories" / f"{c}.csv.gz").write_bytes(gzip.compress(cut.encode(), 9, mtime=0))
        worst, n_states = [0.0, 0.0], 0
        for f in sorted(o.glob("state_t*.bin")):
            n_states += 1
            x, v, rho, v1, t, dt = K.read_state(f)
            wall.append([c, f.stem[7:], *beyond(x, 1.61, 0.6)])
            s = K.Corner(x, v, rho)
            ref = (v1 - v) / dt
            ref[:, 0] *= -1
            m = (s.x[: s.nf, 0] < K.RD - 2 * K.H) & (s.x[: s.nf, 1] < K.RY - 2 * K.H)
            if m.any(): worst = np.maximum(worst, [np.abs(s.acceleration() - ref[s.ids])[m].max(), np.abs(ref[s.ids][m]).max()])
            for h in K.HEIGHTS:
                b, w = s.box(h), s.patch(h)
                push.append([c, f"{t:.8f}", h, b["n"]] + [F(b[q]) for q in ("reading", "push", "push_yy", "dissipation", "density", "empty")] + [F(q) for q in w])
            for q in K.CONTROL: bal.append([c, f"{t:.8f}", *q] + [F(v) for v in s.control(*q).values()])
        w = [q for q in wall if q[0] == c]
        rec[c] = {"rc": int((o / "rc").read_text()), "last_time_s": float(rows[-1][0]), "states": n_states, "max_acceleration_error_m_s2": float(f"{worst[0]:.1e}"), "max_acceleration_m_s2": float(f"{worst[1]:.4g}"),
                  "fluid_beyond_a_wall_most": max((q[2] for q in w), default=None), "farthest_beyond_a_wall_mm": round(1e3 * max((q[3] for q in w), default=float("nan")), 4)}
        if (o / "r.json").exists():
            q = json.loads((o / "r.json").read_text())
            rec[c] |= {k: q[k] for k in ("fluid", "wall", "steps", "dt_s", "max_speed_m_s", "wall_time_s", "peak_device_bytes", "device")}
    def put(name, head, rs): (HERE / "dam" / name).write_text(head + "\n" + "".join(",".join(map(str, r)) + "\n" for r in rs))
    put("push.csv", "case,t_s,height_m,n,reading_pa,push_pa,push_yy_pa,dissipation_pa,density,empty,wall_push_pa,wall_dissipation_pa,wall_viscous_pa", push)
    put("balance.csv", "case,t_s,length_m,height_m,momentum,wall,far,floor,top,flux_far,flux_top,sum_ma", bal)
    (HERE / "dam/runs.json").write_text(json.dumps(rec, indent=1) + "\n")
    print(json.dumps(rec, indent=1))


if __name__ == "__main__": {"jet": jet, "dam": dam}[sys.argv[1]](*map(Path, sys.argv[2:]))
