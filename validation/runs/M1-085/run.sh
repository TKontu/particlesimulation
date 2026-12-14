#!/bin/bash
# run.sh WATCH_BINARY CASE M1_081_RUN RAW_DIR DEVICE_HOURS   Under one gq lease: the resume check, and the run to 1.0 s only if it agrees. LLM-built.
set -eu
: "${CUDA_VISIBLE_DEVICES:?no lease: CUDA_VISIBLE_DEVICES is unset}"
export CUDA_DEVICE_ORDER=PCI_BUS_ID
bin=$1 case=$2 first=$3 raw=$4 hours=$5 rev=376c090804eced58fe73b1c286484df024eabedd
here=$(dirname "$(readlink -f "$0")")
mkdir -p "$raw/from" "$raw/check" "$raw/long"
for s in 36670 43999; do cp "$first/full.state_00000$s.bin" "$raw/from/"; done
(cd "$raw/from" && sha256sum -c <<< "4f89813ec75bab06834ed15332ac8336c24d211251575ac87da916b552f3a2d3  full.state_0000036670.bin
24bfda0dd09a460b446a4ca59b6b11eb7c4ad2b9b212c03a54d92a89e56722ec  full.state_0000043999.bin")
"$bin" run "$case" "$raw/check" $rev 0.3 60 "$raw/from/full.state_0000036670.bin" 2 2>&1 | tee "$raw/check/log"
[ "${PIPESTATUS[0]}" = 0 ]
python3 "$here/check.py" "$first" "$raw/check" || { echo "the resumed run differs: the long run is not started"; exit 1; }
date -u +"long run starts %FT%TZ"
"$bin" run "$case" "$raw/long" $rev 1.0 200 "$raw/from/full.state_0000043999.bin" "$hours" 2>&1 | tee "$raw/long/log"
[ "${PIPESTATUS[0]}" = 0 ]
date -u +"long run ended %FT%TZ"
