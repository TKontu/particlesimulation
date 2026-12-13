#!/bin/bash
# One DualSPHysics run of the splash collector: run.sh SPACING_MM mdbc|dbc END_S OUT_DIR [FRAME_S]. Only under a gq lease on an RTX A2000.
# DSPH = the installed v5.4.0 package (read only). Raw output stays outside the repository.
set -eu
: "${CUDA_VISIBLE_DEVICES:?no lease: CUDA_VISIBLE_DEVICES is unset}"
: "${DSPH:?set DSPH to the DualSPHysics v5.4.0 directory}"
export CUDA_DEVICE_ORDER=PCI_BUS_ID
here=$(cd "$(dirname "$0")" && pwd)
bin=$DSPH/bin/linux out=$4 name=splash_$2_$1mm
export LD_LIBRARY_PATH=$bin
test ! -e "$out/$name"
mkdir -p "$out/$name"
cd "$out/$name"
python3 -I "$here/make_case.py" "$1" "$2" "${name}_Def.xml" "$3" "${5:-0.0025}"
"$bin/GenCase_linux64" "${name}_Def" "case/$name" -save:-all,+bi -threads:4 > gencase.log 2>&1
code=0
SECONDS=0
"$bin/DualSPHysics5.4_linux64" -gpu "case/$name" run -cellmode:half > dsph.log 2>&1 || code=$?
echo "{\"exit_code\": $code, \"wall_s\": $SECONDS}" > exit.json
"$bin/PartVTK_linux64" -dirdata run/data -savevtk vtk/fluid -onlytype:-all,+fluid -vars:-all,+idp,+vel,+rhop -threads:4 > partvtk.log 2>&1
"$bin/PartVTKOut_linux64" -dirdata run/data -saveresume out_resume -savecsv out_particles > partvtkout.log 2>&1 || true
# the state at rest; with dynamic boundaries there are no normals to check, the particles are those of the mDBC case
if [ "$2" = mdbc ]; then python3 "$here/check_start.py" "$PWD" "$1" > start.json || echo "$name START STATE WRONG"; fi
echo "$name exit $code, $SECONDS s"
