#!/usr/bin/env bash
# All runs of RULES.md, one at a time. Usage, under a gq lease: run.sh BINARY RAW_DIR [--smoke]. LLM-built (M1-032).
set -euo pipefail
[ -n "${CUDA_VISIBLE_DEVICES:-}" ] || { echo "refused: no leased device"; exit 2; }
export CUDA_DEVICE_ORDER=PCI_BUS_ID
bin=$1 out=$2 smoke=${3:-}
here=$(cd "$(dirname "$0")" && pwd)
set_py=$here/../../../metrics/scheme_change/run_set.py
mkdir -p "$out"
# Load of device and machine, once a minute, for the cost comparison.
( while :; do echo "$(date -u +%FT%TZ),$(nvidia-smi -i "$CUDA_VISIBLE_DEVICES" --query-gpu=utilization.gpu,memory.used,clocks.sm --format=csv,noheader,nounits | tr -d ' '),$(cut -d' ' -f1 /proc/loadavg)"; sleep 60; done ) >> "$out/load.csv" &
sampler=$!
trap 'kill $sampler' EXIT
say() { echo "$(date -u +%FT%TZ) $*"; }
one() { local name=$1; shift; say "start $name"; python3 "$set_py" "$out/$name" --binary "$bin" --dam-end-time 1.2 $smoke "$@"; say "end $name"; }
still() { local name=$1; shift; say "start $name"; python3 "$here/hydrostatic_only.py" "$out/$name" "$bin" $smoke "$@"; say "end $name"; }
one A
one B --set density_diffusion_delta=0.1
one C --set density_diffusion_delta=0.1 --set riemann_dissipation_limiter=true
still limiter riemann_dissipation_limiter=true
still shifting particle_shifting=2.0
still m1029_options riemann_dissipation_limiter=true density_diffusion_delta=0.1 particle_shifting=2.0 wall_pressure=pair wall_pressure_non_negative=true tensile_pressure_floor_pa=0.0
