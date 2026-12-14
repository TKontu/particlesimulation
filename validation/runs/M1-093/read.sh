#!/usr/bin/env bash
# Reproduce all M1-093 host analysis and plot from the raw run folders:
#   read.sh SHIFT_DIR NOSHIFT_DIR OUT_DIR
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SHIFT_DIR="$1"
NOSHIFT_DIR="$2"
OUT_DIR="$3"
mkdir -p "$OUT_DIR"
python3 "$HERE/analyse.py" "$SHIFT_DIR" "$NOSHIFT_DIR" "$OUT_DIR"
python3 "$HERE/reset_check.py" "$SHIFT_DIR" "$NOSHIFT_DIR" "$OUT_DIR/reset_check.json"
python3 "$HERE/plot.py" "$OUT_DIR" "$OUT_DIR/folded.png"
