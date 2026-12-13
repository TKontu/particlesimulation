#!/usr/bin/env python3
"""Analysis of M1-044 by the rules in RULES.md. Cd fit, integrity checks and histories come from M1-033/analyse.py, jet width and
speed from M1-033/jet.py; both are used as they are.

  analyse.py --self-test     verdict on made-up inputs with a known answer
  analyse.py RAW_DIR         RAW_DIR/<case>.json, RAW_DIR/frames_<case>/ -> summary.json, histories/<case>.csv, rise.png
"""
import json, math, pathlib, subprocess, sys, tempfile
import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
OLD = HERE.parent / "M1-033"
sys.path.insert(0, str(OLD))
import analyse as m33

LOW = {600: 0.005, 150: 0.015}          # below both: ruled out (RULES.md)
CLEAR = {600: 0.010, 150: 0.025}        # at or above both: stays possible
GAP_OPEN = 0.025                        # Cd(10) - Cd(20) at Re 150 at or above this speaks against numerical viscosity


def verdict(rise, contraction):
    """rise, contraction: {600: .., 150: ..} at 20 across; None where a run gave no Cd."""
    if any(v is None for d in (rise, contraction) for v in d.values()):
        return "cannot be told (a run gave no Cd)"
    if all(rise[r] < LOW[r] and contraction[r] < LOW[r] for r in LOW):
        return "ruled out as the main cause"
    if all(contraction[r] >= CLEAR[r] for r in CLEAR):
        return "stays possible, not proven"
    return "cannot be told"


def jet(raw, case, n):
    """Rows of M1-033/jet.py for one case. The script writes beside itself, so it runs through a link in a scratch directory."""
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        (t / "jet.py").symlink_to(OLD / "jet.py")
        (t / "raw").mkdir()
        (t / "raw" / f"frames_drain_n{n:02d}").symlink_to((raw / f"frames_{case}").resolve())
        subprocess.run([sys.executable, str(t / "jet.py"), str(t / "raw")], check=True, stdout=subprocess.DEVNULL)
        return json.loads((t / "jet.json").read_text())[str(n)]


def compare(res, rows, base, base_rows):
    """Change in Cd and its two parts against M1-033 at the same head. The flow is jet width x mean jet speed, so the change of the
    width follows from Cd and the speed; the width counted in three frames is noisier and only a cross-check (width_part_counted)."""
    h0 = [r["head_over_a"] for r in base_rows]
    ratio = {}
    for key in ("width_over_a", "speed_over_free_fall"):
        line = np.polyfit(h0, [r[key] for r in base_rows], 1)
        ratio[key] = float(np.mean([r[key] / np.polyval(line, r["head_over_a"]) for r in rows]))
    cd0, v = base["cd"], ratio["speed_over_free_fall"]
    return dict(cd=res["cd"], cd_m1_033=cd0, rise=res["cd"] - cd0, contraction_part=res["cd"] / v - cd0, speed_part=cd0 * (v - 1),
                width_part_counted=cd0 * (ratio["width_over_a"] - 1), jet=rows)


def self_test():
    v = verdict
    assert v({600: .001, 150: .004}, {600: .002, 150: .005}).startswith("ruled out")
    assert v({600: .001, 150: .004}, {600: .012, 150: .030}).startswith("stays possible")     # friction hides the wider jet
    assert v({600: .0145, 150: .035}, {600: .015, 150: .036}).startswith("stays possible")
    assert v({600: .006, 150: .018}, {600: .006, 150: .018}) == "cannot be told"
    assert v({600: .001, 150: .020}, {600: .001, 150: .020}) == "cannot be told"
    assert v({600: -.02, 150: -.05}, {600: -.01, 150: -.02}).startswith("ruled out")
    assert v({600: None, 150: .1}, {600: None, 150: .1}).startswith("cannot be told (")
    rows = [dict(head_over_a=h, width_over_a=.6 + .01 * h, speed_over_free_fall=.98) for h in (10, 8, 6)]
    wide = [dict(r, width_over_a=r["width_over_a"] * 1.05, speed_over_free_fall=.98 * .97) for r in rows]
    c = compare(dict(cd=.69 * 1.05 * .97), wide, dict(cd=.69), rows)
    assert abs(c["contraction_part"] - .69 * .05) < 1e-9 and abs(c["width_part_counted"] - .69 * .05) < 1e-9 and abs(c["speed_part"] + .69 * .03) < 1e-9, c
    print("self-test ok")


def main(raw):
    raw = pathlib.Path(raw)
    m33.HERE, m33.plot = HERE, lambda *_: None          # its cases/, summary.json and histories/ are the ones here
    m33.main(raw)
    out = json.loads((HERE / "summary.json").read_text())
    out["rules"] = "validation/runs/M1-044/RULES.md"
    del out["emitter"]
    base = json.loads((OLD / "summary.json").read_text())["drain"]
    base_jet = json.loads((OLD / "jet.json").read_text())
    cmp = {}
    for name, res in out["drain"].items():
        case = json.loads((HERE / "cases" / f"{name}.json").read_text())["tank_drain"]
        n, mu = round(m33.A / case["spacing_m"]), case["wcsph"]["viscosity_pa_s"]
        res["reynolds_10a_8a_6a"] = [round(math.sqrt(2 * 9.81 * k * m33.A) * m33.A * 997.0 / mu, 1) for k in (10, 8, 6)]
        if res.get("cd") is not None:
            cmp[name] = compare(res, jet(raw, name, n), base[f"drain_n{n}"], base_jet[str(n)])
    get = lambda key: {r: cmp.get(f"drain_n20_re{r}", {}).get(key) for r in (600, 150)}
    out["comparison"] = cmp
    out["runs_without_cd"] = [k for k, r in out["drain"].items() if r.get("cd") is None]
    gap = None
    if {"drain_n10_re150", "drain_n20_re150"} <= set(cmp):
        gap = cmp["drain_n10_re150"]["cd"] - cmp["drain_n20_re150"]["cd"]
    out["gap"] = dict(m1_033=base["drain_n10"]["cd"] - base["drain_n20"]["cd"], re150=gap,
                      reading=None if gap is None else "against numerical viscosity" if gap >= GAP_OPEN else "fits numerical viscosity, not proof")
    out["limits"] = dict(low=LOW, clear=CLEAR, gap_open=GAP_OPEN)
    out["verdict"] = verdict(get("rise"), get("contraction_part"))
    (HERE / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
    plot(out, base)
    print(json.dumps({k: out[k] for k in ("comparison", "gap", "verdict")}, indent=1))


def plot(out, base):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (p, q) = plt.subplots(1, 2, figsize=(10, 4.2), layout="constrained")
    cmp, blue, light = out["comparison"], "#2a6fbb", "#8fbce6"
    xs = {"water": 0, 600: 1, 150: 2}
    for n, col in ((10, light), (20, blue)):
        pts = [(0, base[f"drain_n{n}"]["cd"])] + [(xs[r], cmp[f"drain_n{n}_re{r}"]["cd"]) for r in (600, 150) if f"drain_n{n}_re{r}" in cmp]
        p.plot(*zip(*pts), "o-", color=col, label=f"{n} across")
        for x, y in pts:
            p.annotate(f"{y:.3f}", (x, y), textcoords="offset points", xytext=(0, 8), ha="center", fontsize=9)
    p.axhspan(*m33.PASS, color="0.88", zorder=0)
    p.set_xticks([0, 1, 2], ["water (M1-033)\nRe 4e4", "Re 600", "Re 150"])
    p.set_xlim(-0.4, 2.4)
    p.set_ylabel("Cd")
    p.set_title("Cd with added viscosity (grey: pass range)", fontsize=11)
    lo, hi = p.get_ylim()
    p.set_ylim(min(lo, 0.59), hi + 0.01)
    p.legend(frameon=False, fontsize=9)
    for i, r in enumerate((600, 150)):
        c = cmp.get(f"drain_n20_re{r}")
        if c:
            for dx, key, col in ((-.25, "rise", blue), (0, "contraction_part", light), (.25, "speed_part", "0.6")):
                q.bar(i + dx, c[key], 0.23, color=col, label={"rise": "change in Cd", "contraction_part": "from jet width", "speed_part": "from jet speed"}[key] if i == 0 else None)
        q.hlines(LOW[r], i - .42, i + .42, color="0.2", ls=":", lw=1.2, label="ruled out below" if i == 0 else None)
        q.hlines(CLEAR[r], i - .42, i + .42, color="0.2", ls="--", lw=1.2, label="possible from" if i == 0 else None)
    q.axhline(0, color="0.3", lw=.8)
    q.set_xticks([0, 1], ["Re 600", "Re 150"])
    q.set_ylabel("change against M1-033")
    q.set_title("20 across: change and its parts", fontsize=11)
    q.legend(frameon=False, fontsize=9)
    for ax in (p, q):
        ax.grid(alpha=0.25, axis="y")
        ax.spines[["top", "right"]].set_visible(False)
    fig.savefig(HERE / "rise.png", dpi=130, metadata={"Software": None})


if __name__ == "__main__":
    self_test() if sys.argv[1:] == ["--self-test"] else main(sys.argv[1])
