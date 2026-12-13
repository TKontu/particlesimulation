#!/bin/bash
# gpu.sh EST "NOTE" COMMAND...: one command on the leased RTX A2000; the lease ends with the command. LLM-built.
set -eu
est=$1 note=$2; shift 2
export CUDA_DEVICE_ORDER=PCI_BUS_ID OPENBLAS_NUM_THREADS=1
unset CUDA_VISIBLE_DEVICES
exec gq run -c gpu.a2000#4:2GB -e "$est" -n "particlesimulation M1-074 (R26/A3) $note" -- bash -c ': "${CUDA_VISIBLE_DEVICES:?no lease: CUDA_VISIBLE_DEVICES is unset}"; exec "$@"' _ "$@"
