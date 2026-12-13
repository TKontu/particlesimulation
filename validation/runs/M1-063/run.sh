#!/bin/bash
# The live runs of RULES.md: run.sh PROGRAM_BEFORE PROGRAM CASES_DIR RAW_DIR. Only under a gq lease; RAW_DIR must be new.
set -eu
: "${CUDA_VISIBLE_DEVICES:?no lease: CUDA_VISIBLE_DEVICES is unset}"
export CUDA_DEVICE_ORDER=PCI_BUS_ID
before=$1 bin=$2 cases=$3 raw=$4
mkdir "$raw"
go() { local p=$1 c=$2 n=$3; shift 3; "$p" run "$cases/$c.json" --out "$raw/$n.json" --frames "$raw/$n" "$@" >> "$raw/$n.log" 2>&1; }
note() { echo "$(date -u +%T) $*" | tee -a "$raw/runs.log"; }
go "$before" off off_before; note off_before done
go "$bin" off off_after; note off_after done
go "$bin" live plain; note plain done
go "$bin" live whole --save-every 0.03; note whole done

# Stopped without warning after the second state, then resumed from the newest one.
"$bin" run "$cases/live.json" --out "$raw/killed.json" --frames "$raw/killed" --save-every 0.03 >> "$raw/killed.log" 2>&1 & pid=$!
until [ "$(ls "$raw" | grep -c '^killed\.state_[0-9]*\.bin$')" -ge 2 ]; do kill -0 $pid; sleep 0.5; done
sleep 5
kill -9 $pid
code=0; wait $pid || code=$?
[ ! -e "$raw/killed.json" ]
note "killed: exit $code, states $(ls "$raw" | grep '^killed\.state_' | tr '\n' ' ')"
state=$(ls "$raw"/killed.state_*.bin | tail -1)

# Refusals, each before any device work.
cp "$state" "$raw/damaged.bin"
printf '\xff' | dd of="$raw/damaged.bin" bs=1 seek=1000000 conv=notrunc status=none
cmp -s "$state" "$raw/damaged.bin" && { printf '\x00' | dd of="$raw/damaged.bin" bs=1 seek=1000000 conv=notrunc status=none; }
for c in "live $raw/damaged.bin" "other $state"; do
  set -- $c
  if "$bin" run "$cases/$1.json" --out "$raw/refused.json" --resume "$2" 2>> "$raw/refused.log"; then echo "not refused: $c"; exit 1; fi
done
if "$bin" run "$cases/live.json" --out "$raw/killed.json" --save-every 0.03 2>> "$raw/refused.log"; then echo "not refused: started again"; exit 1; fi

go "$bin" live killed --save-every 0.03 --resume "$state"; note killed resumed and done
go "$bin" live ended --save-every 0.03 --end-time 0.1; note ended at 0.1 done
go "$bin" live later --resume "$(ls "$raw"/ended.state_*.bin | tail -1)"; note later done
