#!/bin/bash
# GPU check of the finer stage marks (M1-115 step 0, R26/A55, LLM-built): the GPU tests, parity with the parent revision, and the profile,
# in one gq lease on one A2000. Plain shell: it starts no agent. The coordinator calls it once, from a clean checkout of the head to check.
#
#   run_stage_check.sh [--dry-run] [OUT]      OUT: a folder that does not exist yet (default: a new one named by the time)
#
# --dry-run prints the commands, runs nothing and writes nothing. Exit: 0 passed, 1 not passed (OUT/comparison.json says why), 2 wrong call or
# OUT exists, 3 parity cannot be told, 4 wrong case, state or checkout, 7 wrong card or no lease, otherwise the code of the step that failed.
# It stops at the first error.
set -u
SELF=$(readlink -f "${BASH_SOURCE[0]}")
HERE=$(dirname "$SELF")
R26=/work/particlesimulation/.agent-runs/R26
GQ=/work/gpuqueue/bin/gq
PARENT=1c380eb78bd9b061f043b44ac66d201490aab5d3
RING=$R26/M1-109-out/cases/ring_2mm_rel002_100.json         # as M1-109 ran it
RING_SHA=21932494b79c7f02b6d1745dde82eb9a3c785d23de90e3e42ea9eaeb8f5a45d3
SPLASH=$R26/M1-109-out/cases/splash_4mm_rel002_100.json     # to 0.15 s, the locked scheme
SPLASH_SHA=eec50199dea5ae236e8f9239d80b27a358719884b3a313aec859cdff2b8cba63
BASE=$R26/M1-035-out/cases/base_2mm.json
BASE_SHA=4ff3f41fed37923ea878caec6a4a1d0ff8be192d7a582efad477f3ec742c9134
STATE=$R26/M1-035-out/base_2mm.state_0000439999.bin         # 3.0 s
STATE_SHA=d003dc9194e174e4f708683b40df479da46f65c2f9f020ffdba92bf3918b789a
START_END=0.01363636                                        # 2000 steps of 3/440000 s from 0
LATE_END=3.013626                                           # 2000 steps from step 439999
export CUDA_DEVICE_ORDER=PCI_BUS_ID PATH="/usr/local/cuda/bin:$PATH"

say() { echo "$(date -u +%FT%TZ) $*"; }
DRY=0 PART=all
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
case "${1:-}" in --build|--inside) PART=$1; shift ;; esac    # the parts under a lease; only this script calls them
[ $# -le 1 ] && [[ "${1:-}" != -* ]] || { sed -n '5,10p' "$SELF" >&2; exit 2; }
OUT=$(readlink -m "${1:-$R26/M1-115-stage-marks/run-$(date -u +%Y%m%dT%H%M%SZ)}")
do_() { if [ $DRY = 1 ]; then printf '%q ' "$@"; echo; else "$@"; fi; }

# Whatever ends this script also ends what it started: the lease must not outlive it. Builds, tests and runs go through `timeout`, which passes
# the signal on to everything they started.
KID=
trap '[ -z "$KID" ] || { kill "$KID" 2>/dev/null; wait "$KID" 2>/dev/null; }' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

step() {  # step LOG COMMAND...: run it, log it, stop the script when it fails
  local log=$1; shift
  if [ $DRY = 1 ]; then printf '%q ' "$@"; echo "> $log 2>&1"; return; fi
  say "start: $log"
  "$@" > "$log" 2>&1 & KID=$!
  wait "$KID"; local rc=$?
  KID=
  # The ring never meets the torque limit of its case (M1-109): the program then writes the record and returns 1.
  [ $rc -eq 1 ] && grep -q "acceptance not met (record written)" "$log" && rc=0
  say "ended with $rc: $log"
  [ $rc -eq 0 ] || { tail -5 "$log"; exit $rc; }
}
sim() {  # sim DIR PROGRAM CASE [OPTION...]
  local dir=$OUT/$1 program=$OUT/build/$2/target/release/particlesimulation case=$3; shift 3
  do_ mkdir -p "$dir" || exit 1
  step "$dir/run.log" timeout -k 30 40m "$program" run "$case" --out "$dir/record.json" "$@"
  [ $DRY = 1 ] || [ -s "$dir/record.json" ] || { say "STOP: no $dir/record.json"; exit 1; }
}
build() {
  local who
  for who in parent head; do step "$OUT/build/$who.log" timeout -k 30 30m env -C "$OUT/build/$who" cargo build --release --locked; done
  step "$OUT/build/gpu_tests.log" timeout -k 30 30m env -C "$OUT/build/head" cargo test --workspace --features gpu --locked --no-run
}
card() {
  local who
  step "$OUT/gpu_tests.log" timeout -k 30 50m env -C "$OUT/build/head" cargo test --workspace --features gpu --locked
  for who in parent head parent_again; do sim "ring_2mm/$who" "${who%_again}" "$RING"; done
  for who in parent head parent_again; do sim "splash_4mm/$who" "${who%_again}" "$SPLASH" --frames "$OUT/splash_4mm/$who/frames"; done
  sim base_2mm_start head "$BASE" --end-time $START_END
  sim base_2mm_late head "$BASE" --end-time $LATE_END --resume "$STATE" --allow-other-revision
}

if [ $PART = --build ]; then build; exit 0; fi
if [ $PART = --inside ]; then
  # gq sets GQ_LEASE and the card. It runs the command without a lease when its broker cannot be reached: refused here.
  [ -n "${GQ_LEASE:-}" ] || { say "REFUSED: no gq lease"; exit 7; }
  case "${CUDA_VISIBLE_DEVICES:-none}" in 2|4) ;; *) say "REFUSED: card ${CUDA_VISIBLE_DEVICES:-none}, only GPU 2 or 4"; exit 7 ;; esac
  card
  exit 0
fi

same() { [ "$(sha256sum "$2" 2>/dev/null | cut -d' ' -f1)" = "$1" ] || { say "REFUSED: $2 is not $1"; exit 4; }; }
same $RING_SHA "$RING"; same $SPLASH_SHA "$SPLASH"; same $BASE_SHA "$BASE"; same $STATE_SHA "$STATE"
REPO=$(git -C "$HERE" rev-parse --show-toplevel) && HEAD=$(git -C "$REPO" rev-parse HEAD) || exit 4
[ $DRY = 1 ] || [ -z "$(git -C "$REPO" status --porcelain --untracked-files=no)" ] || { say "REFUSED: $REPO has changes that are not committed"; exit 4; }
git -C "$REPO" merge-base --is-ancestor $PARENT "$HEAD" && [ "$HEAD" != $PARENT ] || { say "REFUSED: $HEAD does not follow the parent $PARENT"; exit 4; }
[ ! -e "$OUT" ] || { say "REFUSED: $OUT exists; nothing is written over"; exit 2; }
unset GQ_LEASE CUDA_VISIBLE_DEVICES                          # only gq may set them

HOST=("$GQ" run -c cpu:8 -e 20m -n "M1-115 stage marks: build parent and head" -- bash "$SELF" --build "$OUT")
LEASE=("$GQ" run -c gpu.a2000 -e 60m -n "M1-115 stage marks: GPU tests, parity with 1c380eb, stage profile" -- bash "$SELF" --inside "$OUT")
ANALYSE=(python3 -I "$HERE/compare_stage_check.py" "$OUT")
clone() {  # a clone has its own .git, so cargo does not build again in the lease (a worktree has none where build.rs looks). --no-local: copying
  # the object files one by one fails when another worktree changes them meanwhile
  do_ git clone -q --no-local --no-checkout "$REPO" "$OUT/build/$1" && do_ git -C "$OUT/build/$1" checkout -q --detach "$2" && do_ git -C "$OUT/build/$1" status --short || exit 1
}
[ $DRY = 0 ] || echo "# on the host, before the card is leased"
do_ mkdir -p "$(dirname "$OUT")" && do_ mkdir "$OUT" "$OUT/build" || exit 2
clone parent $PARENT; clone head "$HEAD"
if [ $DRY = 1 ]; then
  do_ "${HOST[@]}"
  echo "# what that command runs"; build
  echo "# one lease for everything on the card"
  do_ "${LEASE[@]}"
  echo "# what that command runs, with the card gq gives"; card
  echo "# on the host, after the lease"
  do_ "${ANALYSE[@]}"
  exit 0
fi
say "output: $OUT"
step "$OUT/build.log" "${HOST[@]}"
say "queueing for the card; log: $OUT/card.log"
step "$OUT/card.log" "${LEASE[@]}"
"${ANALYSE[@]}"
