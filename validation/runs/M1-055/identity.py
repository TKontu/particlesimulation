#!/usr/bin/env python3
"""M1-055: with the new option off, is the output that of the M1-052 runs? (LLM-built) identity.py <out_dir>/identity <raw M1-052-out> -> identity.json
Every file of the pieces byte for byte, but for logs, return codes and r.json; there the fields that are not clock, revision or memory."""
import json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "M1-047"))
src = (HERE.parent / "M1-047/identity.py").read_text().split("old, new = ")[0].replace('NEW = "wall_density_prescribed_velocity"', 'NEW = "wall_density_ghost_within_spacings"').replace("is False and k not in a", "== 0 and k not in a")
src = src.replace('|host|wall_s")', '|[.]host|wall_s|[.]case_path$|[.]csv_path$")')     # "host" would match "ghost"; the two paths name the folder of the run
assert "csv_path" in src
ns = {"__file__": str(HERE.parent / "M1-047/identity.py")}
exec(compile(src, "identity", "exec"), ns)
new, old, res = Path(sys.argv[1]), Path(sys.argv[2]), {}
for n, o in (("jet_jet_on_0.03", "smoke"), ("jet_jet_off_0.03", "smoke"), ("gear_gear_base_19_1.5329645", "runs")):
    a, b = old / o / n, new / n
    f = [p.relative_to(a) for p in sorted(a.rglob("*")) if p.is_file() and p.name not in ("log", "rc", "r.json")]
    res[n] = {"files": len(f), "differ": [str(p) for p in f if not (b / p).exists() or (a / p).read_bytes() != (b / p).read_bytes()], "record": ns["records"](a / "r.json", b / "r.json")}
res["identical"] = all(r["files"] > 0 and not r["differ"] and not r["record"]["differ_not_allowed"] for r in res.values())
(HERE / "identity.json").write_text(json.dumps(res, indent=1) + "\n")
print(json.dumps(res, indent=1))
