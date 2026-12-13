#!/usr/bin/env python3
"""The 5 mm jet of M1-064, read with the code and limits of M1-052 and M1-055: jet.py JET_OUT M1_052_OUT M1_047_WALLDENS -> JSON on stdout. LLM-built.
JET_OUT: a run of validation/runs/M1-052/watch on jet_reset.json, with its log and rc. The code is imported, its by-products go to a temporary folder."""
import importlib.util, json, pathlib, shutil, sys, tempfile

here = pathlib.Path(__file__).resolve().parent
runs = here.parent
sys.path.insert(0, str(runs / "M1-055"))
spec = importlib.util.spec_from_file_location("m55", runs / "M1-055/analyse.py")        # not as "analyse": its reading.py imports M1-041/analyse.py by that name
J = importlib.util.module_from_spec(spec)
spec.loader.exec_module(J)                                                           # J.M is the code of M1-052

d, old, m47 = map(pathlib.Path, sys.argv[1:4])
with tempfile.TemporaryDirectory() as t:
    t = pathlib.Path(t)
    for n in ("x/cases", "x/histories"):
        (t / n).mkdir(parents=True)
    (t / "M1-047").symlink_to(runs / "M1-047")
    shutil.copy(runs / "M1-052/cases/jet_on.json", t / "x/cases/jet_reset.json")     # same tank and column; only the geometry is read
    J.M.HERE = t / "x"
    r = J.M.jet(d, "jet_reset", m47 / "p.csv", "walldens")
r["wall"] = J.wall(d)
try:
    r["entry"] = J.entry(d)
except Exception as e:                                                               # no particle beyond the plate
    r["entry"] = str(e)
s52, s55 = (json.loads((runs / f"M1-0{n}/summary.json").read_text()) for n in (52, 55))
brief = lambda q, w: dict(most_at_once=q["count"]["most_at_once"], mean_by_quarter_from_320_ms=q["count"]["mean_by_quarter_from_320_ms"], count_word=q["count"]["word"], words=w.get("words"),
                          wall_gap=w.get("wall_gap"), pressure_layer=w.get("pressure_layer"), wall_force_over_momentum_flux=w.get("wall_force_over_momentum_flux"))
r["beside"] = {"old wall rule (M1-052)": brief(s52["jet"]["jet_off"], s55["jet"]["jet_off"]["wall"]), "M1-047 wall rule (M1-052)": brief(s52["jet"]["jet_on"], s55["jet"]["jet_on"]["wall"])}
r["words"] = {"liquid inside walls": r["count"]["word"], **r["wall"]["words"]}
print(json.dumps(r, default=float))
