#!/bin/bash
# run.sh BIN_DIR CASES_DIR RAW_DIR REVISION JOB...   One after another, only under a gq lease on the assigned card.
# JOB: splash_on[:END_S:STATES], jet_on[:END_S], still_on (same with _off). A run that exists is not repeated.
set -u
: "${CUDA_VISIBLE_DEVICES:?no lease: CUDA_VISIBLE_DEVICES is unset}"
export CUDA_DEVICE_ORDER=PCI_BUS_ID
bin=$1 cases=$2 raw=$3 rev=$4; shift 4
for j in "$@"; do
  IFS=: read -r name end more <<< "$j"; o=$raw/${j//:/_}
  [ -e "$o/rc" ] && continue
  mkdir -p "$o"; echo "start $(date -Is) $rev" > "$o/log"
  case $name in
    splash*) "$bin/m1062-watch" "$cases/${name%@*}.json" "$o" "$rev" ${end:-} ${more:-} ;;
    jet*) "$bin/m1052-watch" "$cases/${name%@*}.json" "$o" "${end:-full}" ;;
    still*) "$bin/particlesimulation" run "$cases/${name%@*}.json" --out "$o/r.json" ;;
  esac >> "$o/log" 2>&1
  echo $? > "$o/rc"; echo "end $(date -Is)" >> "$o/log"; echo "$j exit $(cat "$o/rc")"
done
