#!/usr/bin/env bash
# M1-020: DualSPHysics v5.4.0 reference run of the Lobovsky H = 300 mm case. Run under a gq GPU lease, e.g.
#   gq run -c gpu.3090#0 -e 30m -n "M1-020 DualSPHysics run" -- validation/runs/M1-020/run.sh /work/tools/m1020_out
# DSPH points at the v5.4.0 checkout with the GPU binary built (see NOTES.md). Output stays outside the repo.
set -euo pipefail
OUT=${1:?output dir}
HERE=$(cd "$(dirname "$0")" && pwd)
DSPH=${DSPH:-/work/tools/DualSPHysics-5.4.0}
B=$DSPH/bin/linux
export LD_LIBRARY_PATH=$B${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
rm -rf "$OUT"; mkdir -p "$OUT"
python3 "$HERE/make_case.py" "$OUT/CaseLobovskyH300_Def.xml"
cd "$OUT"
"$B/GenCase_linux64" CaseLobovskyH300_Def run/CaseLobovskyH300 -save:all > gencase.log 2>&1
t0=$(date +%s); "$B/DualSPHysics5.4_linux64" -gpu run/CaseLobovskyH300 run > dsph.log 2>&1; echo "wall_s=$(( $(date +%s) - t0 ))" > time.log
"$B/PartVTK_linux64" -dirdata run/data -savecsv parts/Fluid -onlytype:-all,+fluid -vars:-all > partvtk.log 2>&1
# Front: max x of fluid within the two lowest particle rows (z < 12.5 mm; wall particle line at z = 0, first
# fluid row at z = dp), the counterpart of our y < front_band_m = 10 mm with a wall face at y = 0.
python3 "$HERE/front.py" "$OUT"
echo done
