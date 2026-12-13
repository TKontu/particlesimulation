#!/bin/bash
# The 4 mm splash case of M1-063 to 0.15 s with the program before and after the change: run.sh PROGRAM_OLD PROGRAM_NEW CASES RAW.
# Only under a gq lease; RAW must be new. LLM-built.
set -eu
: "${CUDA_VISIBLE_DEVICES:?no lease: CUDA_VISIBLE_DEVICES is unset}"
export CUDA_DEVICE_ORDER=PCI_BUS_ID
mkdir "$4"
go() { "$1" run "$3/off.json" --out "$4/$2.json" --frames "$4/$2" --save-every 0.05 > "$4/$2.log" 2>&1; echo "$(date -u +%T) $2 done"; }
go "$1" old "$3" "$4"
go "$2" new "$3" "$4"
