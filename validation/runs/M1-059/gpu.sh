#!/bin/bash
# gpu.sh EST "NOTE" COMMAND...: one command on the leased RTX A2000. Set M1059_RAW (raw output, outside the repository), M1059_OURS (the m1059-ours binary), DSPH (DualSPHysics v5.4.0).
set -eu
est=$1 note=$2; shift 2
export CUDA_DEVICE_ORDER=PCI_BUS_ID OPENBLAS_NUM_THREADS=1
unset CUDA_VISIBLE_DEVICES
exec gq run -c gpu.a2000#3:1GB -e "$est" -n "M1-059 (R25/A38) $note" -- bash -c ': "${CUDA_VISIBLE_DEVICES:?no lease: CUDA_VISIBLE_DEVICES is unset}"; exec "$@"' _ "$@"
