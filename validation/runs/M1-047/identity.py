#!/usr/bin/env python3
"""M1-047: is the output with the option off that of the start revision? (LLM-built) identity.py <out_dir of run_identity.sh> <raw M1-043 base dir> <option-off smoke dir of m1047-budget> -> identity.json
Records: every field must be equal but for the ones listed as allowed. CSV files: byte for byte. Jet tracks: byte for byte, as far as the smoke run goes."""
import json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ALLOWED = re.compile(r"revision|wall_time|elapsed|performance|memory|_bytes|started|finished|timestamp|unix|per_second|host|wall_s")
NEW = "wall_density_prescribed_velocity"


def flat(x, at=""):
    if isinstance(x, dict): return {k: v for n, y in x.items() for k, v in flat(y, f"{at}.{n}").items()}
    if isinstance(x, list): return {k: v for n, y in enumerate(x) for k, v in flat(y, f"{at}[{n}]").items()}
    return {at: x}


def records(a, b):
    a, b = flat(json.loads(a.read_text())), flat(json.loads(b.read_text()))
    d = [k for k in a.keys() | b.keys() if a.get(k, "absent") != b.get(k, "absent")]
    new = [k for k in d if k.endswith(NEW) and b[k] is False and k not in a]
    allowed = [k for k in d if ALLOWED.search(k)]
    return {"fields": len(a), "equal": len(a) - len([k for k in d if k in a]), "differ_allowed": sorted({re.sub(r"\[\d+\]", "[]", k) for k in allowed}),
            "new_option_field_false": len(new), "differ_not_allowed": sorted(set(d) - set(new) - set(allowed))}


old, new = Path(sys.argv[1]) / "old", Path(sys.argv[1]) / "new"
res = {"records": {}, "csv_identical": {}, "jet_tracks": {}}
for f in sorted(old.rglob("*.json")): res["records"][str(f.relative_to(old))] = records(f, new / f.relative_to(old))
for f in sorted(old.rglob("*.csv")): res["csv_identical"][str(f.relative_to(old))] = f.read_bytes() == (new / f.relative_to(old)).read_bytes()
t = sorted(Path(sys.argv[3]).glob("track_t*.bin"))
same = [f.read_bytes() == (Path(sys.argv[2]) / f.name).read_bytes() for f in t]
p = [f for f in sorted(Path(sys.argv[3]).glob("pair_t*.bin"))]
res["jet_tracks"] = {"files": len(t), "identical": sum(same), "last": t[-1].stem if t else None, "pair_files": len(p), "pair_identical": sum(f.read_bytes() == (Path(sys.argv[2]) / f.name).read_bytes() for f in p)}
res["identical"] = all(not r["differ_not_allowed"] for r in res["records"].values()) and all(res["csv_identical"].values()) and len(t) > 0 and all(same) and len(res["records"]) > 0
(HERE / "identity.json").write_text(json.dumps(res, indent=1) + "\n")
print(json.dumps(res, indent=1))
