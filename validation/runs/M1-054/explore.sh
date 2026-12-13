#!/usr/bin/env bash
# Look at the tank stop (no rules needed for this part). Usage, under a gq lease: explore.sh PROBE RAW_DIR NAME FLOW(q55|flood) STEPS_KEPT MOST_STEPS [OPTION=VALUE ...]. LLM-built (M1-054).
set -euo pipefail
[ -n "${CUDA_VISIBLE_DEVICES:-}" ] || { echo "refused: no leased device"; exit 2; }
export CUDA_DEVICE_ORDER=PCI_BUS_ID
here=$(cd "$(dirname "$0")" && pwd)
probe=$1 out=$2/$3 flow=$4 keep=$5 most=$6; shift 6
[ ! -e "$out" ] || { echo "refused: $out exists"; exit 2; }
mkdir -p "$out"
python3 "$here/tank_case.py" "$flow" "$@" > "$out/case.json"
"$probe" "$out/case.json" "$out" "$keep" "$most" > "$out/log" 2>&1 || { tail -2 "$out/log"; exit 1; }
python3 -c "import json,sys; r=json.load(open(sys.argv[1])); print(sys.argv[2], {k: r.get(k) for k in ('reason','steps','t_s','first_slot','first_step','emitted_layer')})" "$out/stop.json" "$(basename "$out")"
