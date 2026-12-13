#!/usr/bin/env python3
"""Analysis of M1-053 by the rules in RULES.md. Cd fit, integrity checks and histories come from M1-033/analyse.py, the split into jet width and
speed from M1-044/analyse.py; both are used as they are.

  analyse.py --self-test     verdict on made-up inputs with a known answer
  analyse.py --premise NEW_RAW OLD_RAW    10 across at the default factor against the M1-033 record -> premise.json
  analyse.py RAW_DIR         RAW_DIR/<case>.json, RAW_DIR/frames_<case>/ -> summary.json, histories/<case>.csv, factor.png
"""
import importlib.util, json, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
OLD = HERE.parent / "M1-033"
sys.path.insert(0, str(OLD))
import analyse as m33
_spec = importlib.util.spec_from_file_location("m44", HERE.parent / "M1-044" / "analyse.py")
m44 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m44)

NOISE = 0.005                                        # M1-044
SPAN_LOW, SPAN_HIGH = 0.008, 0.018                   # Cd(6) - Cd(1.5) at 20 across: half of 0.026, minus and plus NOISE
GAP_LOW, GAP_HIGH = 0.010, 0.020                     # Cd(10 across, 1.5) - Cd(20 across, 6): half of 0.029, minus and plus NOISE
C0 = 28.0


def verdict(low, mid, high, gap=None):
    """Cd at 20 across with 1.5, 3, 6; gap: Cd(10, 1.5) - Cd(20, 6), None when not run. None for a run without Cd."""
    if low is None or high is None:
        return "cannot be told (a run gave no Cd)"
    span, up, down = high - low, high - mid, mid - low
    if span >= SPAN_HIGH and up >= NOISE and down >= NOISE:
        return "cannot be told (the second reading disagrees)" if gap is not None and gap >= GAP_HIGH else "main cause"
    if span <= SPAN_LOW and up <= SPAN_LOW and down <= SPAN_LOW:
        return "cannot be told (the second reading disagrees)" if gap is not None and gap <= GAP_LOW else "ruled out as the main cause"
    return "cannot be told"


def self_test():
    v, c = verdict, 0.690
    assert v(c - .012, c, c + .014, .003) == v(c - .012, c, c + .014) == "main cause"
    assert v(c - .012, c, c + .014, .029) == v(c, c, c, .002) == "cannot be told (the second reading disagrees)"
    assert v(c, c, c, .029) == v(c + .03, c, c - .03, .05) == "ruled out as the main cause"     # no effect, or the opposite one
    assert v(c - .006, c, c + .007) == "cannot be told"                                         # half the cause
    assert v(c + .02, c, c + .02) == v(c - .001, c, c + .03) == "cannot be told"                # not a trend
    assert v(None, c, c + .03).startswith("cannot be told (a run") and v(c, c, None).startswith("cannot be told (a run")
    print("self-test ok")


def premise(new, old):
    new, old, out = pathlib.Path(new), pathlib.Path(old), {}
    for name in ("drain_n10", "drain_n10_f64"):
        a, b = (json.loads((d / f"{name}.json").read_text()) for d in (old, new))
        da, db = a["tank_drain"], b["tank_drain"]
        frames = {f.stem: f.read_bytes() == (new / f"frames_{name}" / f.name).read_bytes() for f in sorted((old / f"frames_{name}").glob("frame_[0-4]_*.csv"))}
        assert len(frames) == 5
        out[name] = dict(old_revision=a["code_revision"], new_revision=b["code_revision"], device=[r["device"]["name"] for r in (a, b)],
                         all_samples_identical=da["samples"] == db["samples"], samples=len(db["samples"]), frames_byte_identical=frames,
                         fields_that_differ=sorted(k for k in da.keys() | db.keys() if da.get(k) != db.get(k)),
                         params_that_differ={k: [da["params"].get(k, "absent"), db["params"].get(k, "absent")] for k in sorted(da["params"].keys() | db["params"].keys())
                                             if da["params"].get(k, "absent") != db["params"].get(k, "absent")})
    rec = json.loads((OLD / "summary.json").read_text())["drain"]
    u = {k: rec[k]["max_speed_m_s"] for k in ("drain_n10", "drain_n20")}
    # Closing speed of a pair: at most 2 max |u|, for two fluid particles and for a fluid particle and its wall ghost (-u).
    out["beta_upper_bound_over_the_whole_run"] = {k: {f"factor {f:g}": round(f * 2 * v / C0, 4) for f in (1.5, 3.0, 6.0)} for k, v in u.items()}
    (HERE / "premise.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


def checks(raw):
    """Short hydrostatic and Couette runs: did they finish, and what did they give. No pass is claimed."""
    out = {}
    for p in sorted((HERE / "checks" / "cases").glob("*.json")):
        r = raw / p.name
        if not r.exists():
            log = raw / f"{p.stem}.log"
            out[p.stem] = dict(finished=False, reason=log.read_text().strip().splitlines()[-1] if log.exists() else "not run")
            continue
        rec = json.loads(r.read_text())
        out[p.stem] = dict(finished=True, revision=rec["code_revision"], **pick(rec))
    return out


def pick(rec):
    stage = next(k for k in ("couette", "wcsph", "hydrostatic") if isinstance(rec.get(k), dict))
    d = rec[stage]
    return {k: d[k] for k in ("steps", "acceptance") if k in d}


def main(raw):
    raw = pathlib.Path(raw)
    m33.HERE, m33.plot = HERE, lambda *_: None          # its cases/, summary.json and histories/ are the ones here
    m33.main(raw)
    out = json.loads((HERE / "summary.json").read_text())
    out["rules"] = "validation/runs/M1-053/RULES.md"
    del out["emitter"]
    base = json.loads((OLD / "summary.json").read_text())["drain"]
    base_jet = json.loads((OLD / "jet.json").read_text())
    cmp, cd = {}, {}
    for name, res in out["drain"].items():
        case = json.loads((HERE / "cases" / f"{name}.json").read_text())["tank_drain"]
        n, k = round(m33.A / case["spacing_m"]), case["wcsph"]["riemann_dissipation_factor"]
        cd[n, k] = res.get("cd")
        if "max_speed_m_s" in res:
            res["beta_upper_bound"] = k * 2 * res["max_speed_m_s"] / C0
        if res.get("cd") is not None:
            cmp[name] = m44.compare(res, m44.jet(raw, name, n), base[f"drain_n{n}"], base_jet[str(n)])
    for n in (10, 20):
        cd[n, 3.0] = base[f"drain_n{n}"]["cd"]
    diff = lambda a, b: None if cd.get(a) is None or cd.get(b) is None else cd[a] - cd[b]
    gap = diff((10, 1.5), (20, 6.0))
    out["comparison"] = cmp
    out["runs_without_cd"] = [k for k, r in out["drain"].items() if r.get("cd") is None]
    out["cd"] = {f"{n} across": {f"{k:g}": cd.get((n, k)) for k in (1.5, 3.0, 6.0)} for n in (10, 20)}
    out["span_20_across"], out["span_10_across"] = diff((20, 6.0), (20, 1.5)), diff((10, 6.0), (10, 1.5))
    out["gap_10_at_1.5_minus_20_at_6"] = gap
    out["limits"] = dict(span=[SPAN_LOW, SPAN_HIGH], gap=[GAP_LOW, GAP_HIGH], noise=NOISE)
    out["verdict"] = verdict(cd.get((20, 1.5)), cd[20, 3.0], cd.get((20, 6.0)), gap)
    out["checks"] = checks(raw)
    (HERE / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
    plot(out)
    print(json.dumps({k: v for k, v in out.items() if k not in ("drain",)}, indent=1))


def plot(out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (p, q) = plt.subplots(1, 2, figsize=(10, 4.2), layout="constrained")
    blue, light = "#2a6fbb", "#8fbce6"
    p.axhspan(*m33.PASS, color="0.88", zorder=0)
    for n, col in ((10, light), (20, blue)):
        pts = [(i, v) for i, v in enumerate(out["cd"][f"{n} across"].values()) if v is not None]
        p.plot(*zip(*pts), "o-", color=col, label=f"{n} across")
        for x, y in pts:
            p.annotate(f"{y:.3f}", (x, y), textcoords="offset points", xytext=(0, 8 if n == 10 else -16), ha="center", fontsize=9)
    c = out["cd"]["20 across"]["3"]
    p.plot([0, 1, 2], [c - .012, c, c + .014], ":", color="0.35", lw=1.3, label="20 across if damping were the cause")
    p.set_xticks([0, 1, 2], ["1.5", "3 (default, M1-033)", "6"])
    p.set_xlim(-0.35, 2.35)
    lo, hi = p.get_ylim()
    p.set_ylim(min(lo, 0.59), hi + 0.01)
    p.set_xlabel("dissipation factor")
    p.set_ylabel("Cd")
    p.set_title("Cd against the factor (grey: pass range)", fontsize=11)
    p.legend(frameon=False, fontsize=9)
    ks = [k for k in ("1.5", "6") if f"drain_n20_k{k}" in out["comparison"]]
    for i, k in enumerate(ks):
        c = out["comparison"][f"drain_n20_k{k}"]
        for dx, key, col, lab in ((-.25, "rise", blue, "change in Cd"), (0, "contraction_part", light, "from jet width"), (.25, "speed_part", "0.6", "from jet speed")):
            q.bar(i + dx, c[key], 0.23, color=col, label=lab if i == 0 else None)
    q.axhline(0, color="0.3", lw=.8)
    q.axhspan(-NOISE, NOISE, color="0.92", zorder=0)
    q.set_xticks(range(len(ks)), [f"factor {k}" for k in ks])
    q.set_ylabel("change against factor 3")
    q.set_title("20 across: change and its parts (grey: noise)", fontsize=11)
    if ks:
        q.legend(frameon=False, fontsize=9)
    for ax in (p, q):
        ax.grid(alpha=0.25, axis="y")
        ax.spines[["top", "right"]].set_visible(False)
    fig.savefig(HERE / "factor.png", dpi=130, metadata={"Software": None})


if __name__ == "__main__":
    a = sys.argv[1:]
    self_test() if a == ["--self-test"] else premise(*a[1:]) if a[0] == "--premise" else main(a[0])
