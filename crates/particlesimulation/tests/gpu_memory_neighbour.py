"""Helper for gpu_fill_pair_memory.rs (M1-046): another process that changes its memory on the same card.

Run it beside the test, under the same lease: python3 gpu_memory_neighbour.py [seconds]
It allocates and frees 32 MiB to 64 MiB (at most about 180 MB with its context) until the time is over.
"""
import ctypes
import itertools
import os
import sys
import time

if not os.environ.get("CUDA_VISIBLE_DEVICES"):
    sys.exit("refusing to start: CUDA_VISIBLE_DEVICES is not set (run under a gq lease)")
cuda = ctypes.CDLL("libcuda.so.1")


def ok(code):
    if code:
        sys.exit(f"CUDA error {code}")


ok(cuda.cuInit(0))
ctx, ptr = ctypes.c_void_p(), ctypes.c_uint64()
ok(cuda.cuCtxCreate_v2(ctypes.byref(ctx), 0, 0))
end = time.monotonic() + (float(sys.argv[1]) if len(sys.argv) > 1 else 60.0)
changes = 0
for mib in itertools.cycle((32, 64, 48)):
    if time.monotonic() > end:
        break
    ok(cuda.cuMemAlloc_v2(ctypes.byref(ptr), ctypes.c_size_t(mib << 20)))
    time.sleep(0.15)
    ok(cuda.cuMemFree_v2(ptr))
    time.sleep(0.1)
    changes += 2
print(f"neighbour: {changes} memory changes", file=sys.stderr)
