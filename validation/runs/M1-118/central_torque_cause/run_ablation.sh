#!/usr/bin/env bash
set -euo pipefail

# Controlled 2-run film dt ablation (R26/A83, M1-118 central_torque_cause):
# Runs film_thin and film_roll with locked viscosity_form (morris) at viscous_cfl = 0.05
# using the exact archived central_set program (revision 2ca19a5) to separate
# time-step size (dt) from viscosity form (monaghan_central).

OUT_DIR="${1:-/work/particlesimulation-data/validation/runs/M1-118/central_torque_cause/run1}"
SRC_DIR="/work/particlesimulation-data/validation/runs/M1-118/central_set/run1"
PROGRAM="${SRC_DIR}/program"

if [[ ! -x "${PROGRAM}" ]]; then
  echo "error: archived program not found or not executable: ${PROGRAM}" >&2
  exit 2
fi

mkdir -p "${OUT_DIR}/cases"

python3 - "${SRC_DIR}/cases" "${OUT_DIR}/cases" <<'PY'
import json, pathlib, sys

src = pathlib.Path(sys.argv[1])
dst = pathlib.Path(sys.argv[2])

for base_name in ("film_thin", "film_roll"):
    case = json.loads((src / f"{base_name}_without.json").read_text())
    case["couette"]["wcsph"]["viscous_cfl"] = 0.05
    out_path = dst / f"{base_name}_morris_cfl005.json"
    out_path.write_text(json.dumps(case, indent=1) + "\n")
    print(f"wrote {out_path}")
PY

run_one() {
  local name="$1"
  local case_json="${OUT_DIR}/cases/${name}.json"
  local run_dir="${OUT_DIR}/${name}"
  mkdir -p "${run_dir}"
  echo "=== running ${name} ==="
  local rc=0
  "${PROGRAM}" run "${case_json}" --out "${run_dir}/record.json" > "${run_dir}/run.log" 2>&1 || rc=$?
  echo "exit_code=${rc}" >> "${run_dir}/run.log"
  if [[ ! -s "${run_dir}/record.json" ]]; then
    echo "error: ${name} did not produce record.json (rc=${rc})" >&2
    cat "${run_dir}/run.log" >&2
    exit 1
  fi
  python3 - "${run_dir}/record.json" "${name}" "${rc}" <<'PY'
import hashlib, json, pathlib, sys
p = pathlib.Path(sys.argv[1])
name, rc = sys.argv[2], int(sys.argv[3])
rec = json.loads(p.read_text())
c = rec["couette"]
h = hashlib.sha256(p.read_bytes()).hexdigest()
print(
    f"done {name}: rc={rc}, dt={c['derived']['dt_s']:.6e}s, steps={c['steps']}, "
    f"t_end={c['simulated_time_s']:.4f}s, first_off={c['film']['thrown_off']['first_time_s']}, "
    f"thrown_off={c['film']['thrown_off']['at_the_end']}, lost={c['film']['lost']['at_the_end']}, "
    f"stopped={c['film']['stopped']!r}, sha256={h}"
)
PY
}

run_one "film_thin_morris_cfl005"
run_one "film_roll_morris_cfl005"

python3 - "${OUT_DIR}" "${PROGRAM}" <<'PY'
import hashlib, json, pathlib, sys
out = pathlib.Path(sys.argv[1])
prog = pathlib.Path(sys.argv[2])
manifest = {
    "program": str(prog),
    "program_sha256": hashlib.sha256(prog.read_bytes()).hexdigest(),
    "files": {},
}
for rel in (
    "cases/film_thin_morris_cfl005.json",
    "cases/film_roll_morris_cfl005.json",
    "film_thin_morris_cfl005/record.json",
    "film_thin_morris_cfl005/run.log",
    "film_roll_morris_cfl005/record.json",
    "film_roll_morris_cfl005/run.log",
):
    p = out / rel
    manifest["files"][rel] = {
        "bytes": p.stat().st_size,
        "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
    }
(out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
print(f"wrote {out / 'manifest.json'}")
PY
