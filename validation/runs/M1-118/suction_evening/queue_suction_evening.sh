#!/bin/bash
# Does the film hold, and does anything break, without the evening-out of density under suction (M1-118)? The GPU tests of the option and twelve film
# runs in a first gq lease (1 GB of an RTX A2000), twelve runs of the small set in a second one (a whole A2000), on GPU 2 or 4. No time is judged.
# RULES.md says how the word is found. LLM-built (R26/A76), not expert-reviewed. Plain shell: it starts no agent. Called by the coordinator.
#
#   queue_suction_evening.sh [--dry-run] OUT [PROGRAM TOOL TESTS]      OUT: a folder outside the repository that does not exist yet
#   queue_suction_evening.sh [--dry-run] --go-on OUT                   after a stop: makes the runs of OUT that are missing or were cut off, keeps the whole ones
#
# PROGRAM, TOOL, TESTS: the release program, the tool of still_water/watch and the test program tests/suction_evening.rs with the feature gpu, from one
# commit. Without them all three are built from this checkout, before the first lease. --dry-run prints the commands and writes nothing. The second lease
# is left out when the film already says no. If the GPU tests do not pass, no film run is made and no second lease is taken; --go-on runs them again.
# Whatever was run is judged, also after a stop.
# Exit: 0 kept, 1 rejected, 3 cannot be told (OUT/table.md), 2 wrong call or OUT exists, 4 wrong program, case or state, 7 wrong card, no lease or OUT
# in use, 5 an unexpected error, or a step that failed with 1 or 3, which are words only when the judge says them, otherwise the code of the step that
# failed (124 or 137: ended by the time limit of a part).
set -u
SELF=$(readlink -f "${BASH_SOURCE[0]}")
HERE=$(dirname "$SELF")
ROOT=$(readlink -f "$HERE/../../../..")
GQ=${SMALL_SET_GQ:-/work/gpuqueue/bin/gq}              # the tests put a stand-in here
PY=(python3 "$HERE/suction_evening.py")
TESTS_BUILT=$ROOT/target/suction_evening_tests
export CUDA_DEVICE_ORDER=PCI_BUS_ID PATH="$PATH:/usr/local/cuda/bin"

say() { echo "$(date -u +%FT%TZ) $*"; }
usage() { sed -n '6,15p' "$SELF" >&2; exit 2; }
DRY=0 INSIDE= GO_ON=0 BUILD=0
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
[ "${1:-}" = --build ] && { BUILD=1; shift; }           # the parts under a lease; only this script calls them
[ "${1:-}" = --inside ] && { INSIDE=${2:-}; shift 2; }
[ "${1:-}" = --go-on ] && { GO_ON=1; shift; }

# Whatever ends this script also ends what it started: the lease must not outlive it.
KID=
stop() { trap - EXIT; [ -z "$KID" ] || { kill "$KID" 2>/dev/null; wait "$KID" 2>/dev/null; }; }
trap stop EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
# In the background, so that a signal to this script is acted on at once.
do_() {
  if [ $DRY = 1 ]; then printf '%q ' "$@"; echo; return 0; fi
  "$@" & KID=$!
  wait "$KID"; local rc=$?
  KID=
  return $rc
}
no_word() { case $1 in 1|3) echo 5 ;; *) echo "$1" ;; esac; }   # the exit code for a failed step
step() { do_ "$@"; local rc=$?; [ $rc -eq 0 ] || { say "STOP: exit $rc from: $*" >&2; exit "$(no_word $rc)"; }; }

build() {
  local made
  step cargo build --release --locked --manifest-path "$ROOT/Cargo.toml" --target-dir "$ROOT/target"
  step cargo build --release --locked --manifest-path "$ROOT/validation/runs/M1-118/still_water/watch/Cargo.toml" --target-dir "$ROOT/target/still_water"
  local tests=(cargo test --features gpu --locked -p particlesimulation --test suction_evening --no-run --manifest-path "$ROOT/Cargo.toml" --target-dir "$ROOT/target")
  step "${tests[@]}"
  if [ $DRY = 1 ]; then echo "cp <the test program cargo names> $TESTS_BUILT"; return 0; fi
  made=$("${tests[@]}" --message-format=json 2>/dev/null | grep -o '"executable":"[^"]*suction_evening[^"]*"' | tail -1 | cut -d'"' -f4)
  cp "$made" "$TESTS_BUILT" || { say "STOP: cargo named no test program" >&2; exit 4; }
}
if [ $BUILD = 1 ]; then build; exit 0; fi
{ [ $# -eq 1 ] || { [ $# -eq 4 ] && [ $GO_ON = 0 ]; }; } && [[ "$1" != -* ]] || usage
OUT=$(readlink -m "$1")
if [ -n "$INSIDE" ]; then
  do_ "${PY[@]}" runs "$OUT" "$INSIDE"                  # refuses without a lease: gq runs the command without one when its broker cannot be reached
  exit $?
fi
PROGRAM=${2:+$(readlink -m "$2")} TOOL=${3:+$(readlink -m "$3")} TESTS=${4:+$(readlink -m "$4")}

unset GQ_LEASE CUDA_VISIBLE_DEVICES                     # only gq may set them
FILM_LIMIT=$("${PY[@]}" limit film) && HARM_LIMIT=$("${PY[@]}" limit harm) || exit 4
FILM=("$GQ" run -c gpu.a2000:1GB -e 15m -n "M1-118 no evening-out under suction: 3 GPU tests, 12 film runs; no time judged, may share the card"
      -- timeout -k 60 "$FILM_LIMIT" bash "$SELF" --inside film "$OUT")
HARM=("$GQ" run -c gpu.a2000 -e 45m -n "M1-118 no evening-out under suction: splash, mixed, jet, tank, with and without; no time judged"
      -- timeout -k 60 "$HARM_LIMIT" bash "$SELF" --inside harm "$OUT")

if [ $GO_ON = 1 ]; then
  [ $DRY = 1 ] || "${PY[@]}" left "$OUT" film > /dev/null || exit $?
else
  [ ! -e "$OUT" ] || { say "REFUSED: $OUT exists; nothing is written over (--go-on goes on with it)" >&2; exit 2; }
  [ $DRY = 0 ] || echo "# on the host, before the first lease"
  if [ -z "$PROGRAM" ]; then
    [ $DRY = 1 ] || [ -z "$(git -C "$ROOT" status --porcelain --untracked-files=no)" ] || { say "REFUSED: $ROOT has uncommitted changes" >&2; exit 4; }
    step "$GQ" run -c cpu:4 -e 15m -n "M1-118 no evening-out under suction: release build and GPU tests" -- env CARGO_BUILD_JOBS=4 bash "$SELF" --build
    [ $DRY = 0 ] || { echo "# what that command runs"; build; }
    PROGRAM=$ROOT/target/release/particlesimulation TOOL=$ROOT/target/still_water/release/m1118-still-water TESTS=$TESTS_BUILT
  fi
  step "${PY[@]}" prepare "$PROGRAM" "$TOOL" "$TESTS" "$OUT"
  [ $DRY = 0 ] || { echo "# what that command does"; "${PY[@]}" prepare "$PROGRAM" "$TOOL" "$TESTS" "$OUT" --dry-run || exit $?; }
fi
RAN=0
part() {  # part NAME COMMAND...: one lease, if anything of it is left
  local name=$1 todo; shift
  if [ $DRY = 1 ]; then
    echo "# the lease for part $name; with --go-on only the runs that are not whole"
    do_ "$@"
    echo "# what that command runs, with the card gq gives"
    "${PY[@]}" runs "$OUT" "$name" --dry-run || exit $?
    return 0
  fi
  [ $RAN -eq 0 ] || return 0
  todo=$("${PY[@]}" left "$OUT" "$name") || exit "$(no_word $?)"
  [ -n "$todo" ] || { say "part $name: nothing to run"; return 0; }
  say "part $name: queueing for an RTX A2000; log: $OUT/card_$name.log"
  do_ "$@" >> "$OUT/card_$name.log" 2>&1; RAN=$?
  [ $RAN -eq 0 ] && say "part $name is done, the lease is given back" || say "STOP: exit $RAN from the lease; what was run is judged. Go on with: $SELF --go-on $OUT"
}
part film "${FILM[@]}"
part harm "${HARM[@]}"
[ $DRY = 0 ] || echo "# on the host, after the leases"
do_ "${PY[@]}" judge "$OUT"; RC=$?
[ $DRY = 1 ] || say "done, answer $RC; table: $OUT/table.md"
[ $RAN -eq 0 ] || exit "$(no_word $RAN)"
exit $RC
