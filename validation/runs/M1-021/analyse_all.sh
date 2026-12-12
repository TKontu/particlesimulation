#!/bin/bash
# Score every finished run under <runs dir>/{3090_0,a2000_4}. Usage: analyse_all.sh <runs dir>
cd "$1" && L=$(ls 3090_0/*.rc a2000_4/*.rc | sed 's/\.rc$//' | sort) && cd - > /dev/null && python3 "$(dirname "$0")/analyse.py" "$1" $L
