#!/usr/bin/env bash
# Couette torque terms of the sets in sets.py. Usage, under a gq lease: torque.sh TORQUE_BIN RAW_DIR. LLM-built (M1-054).
set -uo pipefail
[ -n "${CUDA_VISIBLE_DEVICES:-}" ] || { echo "refused: no leased device"; exit 2; }
export CUDA_DEVICE_ORDER=PCI_BUS_ID
here=$(cd "$(dirname "$0")" && pwd)
[ ! -e "$2" ] || { echo "refused: $2 exists"; exit 2; }
mkdir -p "$2"
python3 - "$here" "$2" <<'P'
import json, sys
sys.path[:0] = [sys.argv[1], sys.argv[1] + "/../../metrics/scheme_change"]
import run_set as R
from sets import SETS, TORQUE
for n in TORQUE:
    json.dump(R.make_cases({**R.OPTIONS, **SETS.get(n, {})}, "dp5_c80", 1, None, False)["couette"], open(f"{sys.argv[2]}/{n}.case.json", "w"), indent=1)
P
for f in "$2"/*.case.json; do
  n=$(basename "$f" .case.json)
  "$1" "$f" "$2/$n.json" > "$2/$n.log" 2>&1; echo "$(date -u +%FT%TZ) torque $n exit $?"
done
