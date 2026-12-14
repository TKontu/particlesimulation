#!/bin/bash
# read.sh WALLS.bin RAW_OF_M1_081/both_2mm RAW_OF_M1_085 RAW BUDGET_DIR   Everything read from the runs, no GPU, 4 threads, about 20 minutes. LLM-built.
set -eu
w=$1 first=$2/ long=$3/long from=$3/from raw=$4 b=$5
cd "$(dirname "$(readlink -f "$0")")"; mkdir -p "$b"
python3 premise.py "$first" "$long" > "$b/premise.log"
python3 budget.py "$w" "$b/pairs.json" pairs "$raw/check_030" "$raw/check_095" > "$b/log"
python3 budget.py "$w" "$b/states.json" states "$long:0.30:1.0:2:0.1" >> "$b/log"
python3 budget.py "$w" "$b/variants.json" states "$raw/noshift_030:0.30:0.4:0:0.1" "$raw/noshift_035:0.40:0.5:0:0.1" "$raw/noshift_095:0.95:1.0:0:0.1" "$raw/nodiff_030:0.30:0.4:2:0" "$raw/nodiff_095:0.95:1.0:2:0" >> "$b/log"
python3 analyse.py "$long" "$raw" "$b/states.json" "$b/pairs.json" "$b/variants.json"
a=$from/full.state_0000043999.bin c=$long/full.state_0000139346.bin
python3 follow.py "$w" follow.json "noshift_030=$a,$raw/noshift_030/pair_0058666.bin" "nodiff_030=$a,$raw/nodiff_030/pair_0058666.bin" "stored_095=$c,$long/full.state_0000146666.bin" "noshift_095=$c,$raw/noshift_095/full.state_0000146666.bin" "nodiff_095=$c,$raw/nodiff_095/full.state_0000146666.bin"
python3 source.py "$w" "noshift_030_to_050=$a,$raw/noshift_035/pair_0073333.bin" "stored_095=$c,$long/full.state_0000146666.bin" "noshift_095=$c,$raw/noshift_095/full.state_0000146666.bin"
python3 cure.py "$w" "$long"
python3 where.py "$w" "$long"
