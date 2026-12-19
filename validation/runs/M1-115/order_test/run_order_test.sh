#!/bin/bash
# Does cell order in memory make the M1-035 steps faster? Saved order (A) and cell order (B) of one state, in turn A-B-A-B, on one A2000 in
# one gq lease (R26/A53, LLM-built). Plain shell: it starts no agent. Called once, by the planner (item M1-115 step 3).
#
#   run_order_test.sh [--dry-run] [OUT]      OUT: a folder that does not exist yet
#
# --dry-run prints the commands, runs nothing and writes nothing. Exit: 0 done (the word is in OUT/result.json), 2 wrong call or OUT exists,
# 4 wrong program, case or state, 7 wrong card or no lease, otherwise the code of the step that failed. It stops at the first error.
set -u
SELF=$(readlink -f "${BASH_SOURCE[0]}")
HERE=$(dirname "$SELF")
R26=/work/particlesimulation/.agent-runs/R26
GQ=/work/gpuqueue/bin/gq
PROGRAM=$R26/M1-035-out/program                      # the program of base_2mm (601d43c)
PROGRAM_SHA=4357995bbd3c6647ab625f5460bb495dbb5cf7472cfbab07005b0e979be849e2
CASE=$R26/M1-035-out/cases/base_2mm.json
CASE_SHA=4ff3f41fed37923ea878caec6a4a1d0ff8be192d7a582efad477f3ec742c9134
STATE=$R26/M1-035-out/base_2mm.state_0000439999.bin  # 3.0 s
STATE_SHA=d003dc9194e174e4f708683b40df479da46f65c2f9f020ffdba92bf3918b789a
END=3.013626                                         # 2000 steps of 3/440000 s after step 439999
LEGS="A1 B1 A2 B2"
SMI="timestamp,index,clocks.sm,clocks.mem,power.draw,temperature.gpu,utilization.gpu"
export CUDA_DEVICE_ORDER=PCI_BUS_ID

say() { echo "$(date -u +%FT%TZ) $*"; }
DRY=0 INSIDE=0
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
[ "${1:-}" = --inside ] && { INSIDE=1; shift; }       # the part that holds the lease; only this script calls it
[ $# -le 1 ] && [[ "${1:-}" != -* ]] || { sed -n '5,8p' "$SELF" >&2; exit 2; }
OUT=$(readlink -m "${1:-$R26/M1-115-order-test/run}")
do_() { if [ $DRY = 1 ]; then printf '%q ' "$@"; echo; else "$@"; fi; }

# Whatever ends this script also ends what it started: the lease must not outlive it.
KIDS=()
stop() { trap - EXIT; [ ${#KIDS[@]} -eq 0 ] || { kill "${KIDS[@]}" 2>/dev/null; wait "${KIDS[@]}" 2>/dev/null; }; }
trap stop EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

leg() {
  local n=$1 from=$STATE dir=$OUT/$1
  [ "${n:0:1}" = B ] && from=$OUT/cell_order.bin
  do_ mkdir "$dir" && do_ cp --no-preserve=mode "$from" "$dir/state.bin" || exit 1
  local run=(timeout -k 30 30m "$PROGRAM" run "$CASE" --out "$dir/record.json" --end-time $END --resume "$dir/state.bin")
  local smi=(env TZ=UTC nvidia-smi -i "${CUDA_VISIBLE_DEVICES:-<card>}" "--query-gpu=$SMI" --format=csv,noheader,nounits -l 1)
  if [ $DRY = 1 ]; then
    printf '%q ' "${smi[@]}"; echo "> $dir/smi.csv &"
    printf '%q ' "${run[@]}"; echo "> $dir/run.log 2>&1; then stop nvidia-smi"
    return
  fi
  say "$n: start"
  "${smi[@]}" > "$dir/smi.csv" & local s=$!
  "${run[@]}" > "$dir/run.log" 2>&1 & local p=$!
  KIDS=("$p" "$s")
  wait "$p"; local rc=$?
  kill -0 "$s" 2>/dev/null || { [ $rc -ne 0 ] || rc=1; say "$n: nvidia-smi stopped early, no clocks"; }
  kill "$s" 2>/dev/null; wait "$s" 2>/dev/null
  KIDS=()
  say "$n: ended with $rc"
  [ $rc -eq 0 ] && [ -s "$dir/record.json" ] || { say "STOP: see $dir/run.log"; [ $rc -ne 0 ] && exit $rc; exit 1; }
}

if [ $INSIDE = 1 ]; then
  # gq sets GQ_LEASE and the card. It runs the command without a lease when its broker cannot be reached: refused here.
  [ -n "${GQ_LEASE:-}" ] || { say "REFUSED: no gq lease"; exit 7; }
  case "${CUDA_VISIBLE_DEVICES:-none}" in 2|4) ;; *) say "REFUSED: card ${CUDA_VISIBLE_DEVICES:-none}, only GPU 2 or 4"; exit 7 ;; esac
  for n in $LEGS; do leg $n; done
  exit 0
fi

same() { [ "$(sha256sum "$2" 2>/dev/null | cut -d' ' -f1)" = "$1" ] || { say "REFUSED: $2 is not $1"; exit 4; }; }
same $PROGRAM_SHA "$PROGRAM"; same $CASE_SHA "$CASE"; same $STATE_SHA "$STATE"
[ ! -e "$OUT" ] || { say "REFUSED: $OUT exists; nothing is written over"; exit 2; }
unset GQ_LEASE CUDA_VISIBLE_DEVICES                  # only gq may set them

LEASE=("$GQ" run -c gpu.a2000 -e 45m -n "M1-115 order test: A-B-A-B, 2000 steps each, from base_2mm at 3.0 s" -- bash "$SELF" --inside "$OUT")
ANALYSE=(python3 -I "$HERE/analyse_order_test.py" "$OUT")
if [ $DRY = 1 ]; then
  echo "# on the host, before the lease"
  do_ mkdir -p "$OUT"
  do_ python3 -I "$HERE/reorder_state.py" "$STATE" "$OUT/cell_order.bin"
  echo "# one lease for all four legs"
  do_ "${LEASE[@]}"
  echo "# what that command runs, with the card gq gives"
  for n in $LEGS; do leg $n; done
  echo "# on the host, after the lease"
  do_ "${ANALYSE[@]}"
  exit 0
fi
mkdir -p "$(dirname "$OUT")" && mkdir "$OUT" || exit 2
python3 -I "$HERE/reorder_state.py" "$STATE" "$OUT/cell_order.bin" > "$OUT/reorder.json" || exit 4
say "queueing; log: $OUT/order_test.log"
"${LEASE[@]}" >> "$OUT/order_test.log" 2>&1 &
KIDS=($!)
wait "${KIDS[0]}"; rc=$?
KIDS=()
say "the lease ended with $rc"
[ $rc -eq 0 ] || { tail -5 "$OUT/order_test.log"; exit $rc; }
"${ANALYSE[@]}"
