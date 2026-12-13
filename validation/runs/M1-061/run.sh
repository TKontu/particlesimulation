#!/usr/bin/env bash
# The runs of RULES.md, one at a time, under a gq lease. LLM-built (M1-061).
# Usage: run.sh RAW_DIR TORQUE_BIN SOLVER_BIN STEP...   STEP: a case name of cases.py (couette_*, steptime_*: torque tool; tank_*: solver)
set -uo pipefail
dev=${CUDA_VISIBLE_DEVICES:-}
[[ "$dev" =~ ^[0-9]+$ ]] || { echo "refused: no single leased device"; exit 2; }
export CUDA_DEVICE_ORDER=PCI_BUS_ID
raw=$1 torque=$2 solver=$3; shift 3
for n in "$@"; do
  [ -e "$raw/$n.case.json" ] && [ ! -e "$raw/$n.log" ] || { echo "refused: $n has no case or was run"; exit 2; }
  case $n in
    tank_*) "$solver" run "$raw/$n.case.json" --out "$raw/$n.json" > "$raw/$n.log" 2>&1;;
    *) "$torque" "$raw/$n.case.json" "$raw/$n.json" > "$raw/$n.log" 2>&1;;
  esac
  rc=$?; echo "$(date -u +%FT%TZ) $n device $dev exit $rc" | tee -a "$raw/runs.log"
done
