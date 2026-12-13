#!/usr/bin/env python3
"""Runs of RULES.md, one at a time, in the folder format of scheme_change/run_set.py. LLM-built (M1-060).
Usage, under a gq lease (RAW is a folder outside the repository):
  run.py checks NEW_BIN RAW           L and LDSNF, new and old order -> RAW/sets/
  run.py dam_break NEW_BIN RAW        LD with the new order, 3 draws -> RAW/sets/LD_new/
  run.py identity OLD_BIN NEW_BIN RAW  option off, short runs with the binary from before the change and with the new one -> RAW/identity/
  run.py cost NEW_BIN RAW             still water and 160 mL/s tank, short, old and new order in turns -> RAW/cost/"""
import datetime, hashlib, json, os, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent / "M1-054"), str(HERE.parents[1] / "metrics/scheme_change")]
import run_set as R
from sets import SETS

OPTION = "density_rate_from_new_velocity"
# The eight options of M1-054. Later options are left out (their default is off): the binary of these runs does not know them.
EIGHT = {k: v for k, v in R.OPTIONS.items() if k in json.loads((HERE.parent / "M1-054/sets/L/setting.json").read_text())["options"]}


def cases_of(options, new, dam=False, smoke=False):
    cases = {n: c for n, c in R.make_cases({**EIGHT, **options}, "dp5_c80", 3, 1.2 if dam else None, smoke).items() if n.startswith("dam_break") == dam}
    for c in cases.values():
        if new is not None:
            R.inner(c)[1]["wcsph"][OPTION] = new
    return cases


def run_folder(binary, d, cases, **setting):
    if d.exists():
        raise SystemExit(f"refused: {d} exists; old and new records must not mix")
    d.mkdir(parents=True)
    for n, c in cases.items():
        (d / f"{n}.case.json").write_text(json.dumps(c, indent=1) + "\n")
    runs = [{"run": n, "record": f"{n}.json", **({"history": f"{n}.csv"} if "dam_break" in c else {})} for n, c in cases.items()]
    (d / "setting.json").write_text(json.dumps({"name": d.name, **setting, "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(), "runs": runs}, indent=1) + "\n")
    for n, c in cases.items():
        print(datetime.datetime.now(datetime.timezone.utc).strftime("%FT%TZ"), d.name, n, R.run_one(binary, d, n, c), flush=True)


def short(path, block, precision, end):
    c = json.loads((ROOT / path).read_text())
    c[block]["wcsph"].update(end_time_s=end, precision=precision)
    return c


def main(what, *args):
    device = os.environ.get("CUDA_VISIBLE_DEVICES", "")
    if not device.strip() or "," in device or device.strip() == "-1":
        raise SystemExit("refused: CUDA_VISIBLE_DEVICES must name one leased device; start this with gq run")
    *binaries, raw = [Path(x).resolve() for x in args]
    if what == "checks":
        for order in ("new", "old"):
            for s in ("L", "LDSNF"):
                run_folder(binaries[0], raw / "sets" / f"{s}_{order}", cases_of(SETS[s], order == "new"), options={**EIGHT, **SETS[s]}, new_order=order == "new", smoke=False)
    elif what == "dam_break":
        run_folder(binaries[0], raw / "sets/LD_new", cases_of(SETS["LD"], True, dam=True), options={**EIGHT, **SETS["LD"]}, new_order=True, smoke=False)
    elif what == "identity":
        for which, b in zip(("before", "after"), binaries, strict=True):
            # The full runs of "checks" cover FP64; here FP32, and moving walls in both precisions.
            for n in ("L", "LDSNF"):
                cases = cases_of(SETS[n], None, smoke=True)
                for c in cases.values():
                    R.inner(c)[1]["wcsph"]["precision"] = "f32"
                run_folder(b, raw / "identity" / which / f"{n}_f32", cases)
            for precision in ("f64", "f32"):
                run_folder(b, raw / "identity" / which / f"gears_{precision}", {"two_gears": short("cases/two_body/two_gears.json", "scene", precision, 0.002), "gear_sump": short("cases/gear_sump/gear_sump.json", "gear_sump", precision, 0.002)})
    elif what == "cost":
        for k in range(3):
            for order in ("old", "new"):
                cases = {n: c for n, c in cases_of(SETS["LDSNF"], order == "new").items() if n in ("hydrostatic", "tank_flood")}
                R.inner(cases["hydrostatic"])[1]["wcsph"]["end_time_s"] = 0.1
                R.inner(cases["tank_flood"])[1]["wcsph"]["end_time_s"] = 0.08
                R.inner(cases["tank_flood"])[1]["steady"]["window_s"] = 0.02
                run_folder(binaries[0], raw / "cost" / f"{order}_{k}", cases, new_order=order == "new")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(*sys.argv[1:])
