#!/bin/bash
# The run of M1-058/run.sh in three steps, so that only the middle one holds a graphics card:
#   run91.sh prepare SPACING_MM on|off END_S OUT_DIR
#   run91.sh solve   SPACING_MM OUT_DIR MAX_DEVICE_S     under a gq lease on an RTX A2000; ends the run with the file TERMINATE after MAX_DEVICE_S
#   run91.sh finish  SPACING_MM OUT_DIR
# DSPH = the installed v5.4.0 package (read only). Raw output stays outside the repository. LLM-built.
set -eu
: "${DSPH:?set DSPH to the DualSPHysics v5.4.0 directory}"
here=$(cd "$(dirname "$0")" && pwd)
bin=$DSPH/bin/linux name=splash_mdbc_$2mm
export LD_LIBRARY_PATH=$bin
case $1 in
prepare)
    test ! -e "$5/$name"
    mkdir -p "$5/$name"
    cd "$5/$name"
    python3 -I "$here/case91.py" "$2" "${name}_Def.xml" "$4" 0.0025 "$3"
    "$bin/GenCase_linux64" "${name}_Def" "case/$name" -save:-all,+bi -threads:4 > gencase.log 2>&1 ;;
solve)
    : "${CUDA_VISIBLE_DEVICES:?no lease: CUDA_VISIBLE_DEVICES is unset}"
    export CUDA_DEVICE_ORDER=PCI_BUS_ID
    cd "$3/$name"
    test ! -e run
    SECONDS=0
    "$bin/DualSPHysics5.4_linux64" -gpu "case/$name" run -cellmode:half > dsph.log 2>&1 &
    pid=$! ended=false memory=0
    while kill -0 $pid 2>/dev/null; do
        m=$(nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader,nounits | awk -F, -v p=$pid '$1 == p {print $2 + 0}')
        if [ "${m:-0}" -gt $memory ]; then memory=$m; fi
        if [ $ended = false ] && [ $SECONDS -ge "$4" ]; then touch run/TERMINATE; ended=true; fi
        sleep 5
    done
    code=0
    wait $pid || code=$?
    echo "{\"exit_code\": $code, \"wall_s\": $SECONDS, \"ended_by_us\": $ended, \"device_memory_MiB\": $memory}" > exit.json
    echo "$name exit $code, $SECONDS s, $memory MiB, ended by us: $ended"
    exit $code ;;
finish)
    cd "$3/$name"
    "$bin/PartVTK_linux64" -dirdata run/data -savevtk vtk/fluid -onlytype:-all,+fluid -vars:-all,+idp,+vel,+rhop -threads:4 > partvtk.log 2>&1
    "$bin/PartVTKOut_linux64" -dirdata run/data -saveresume out_resume -savecsv out_particles > partvtkout.log 2>&1 || true
    python3 "$here/../M1-058/check_start.py" "$PWD" "$2" > start.json || echo "$name START STATE WRONG" ;;
*) exit 2 ;;
esac
