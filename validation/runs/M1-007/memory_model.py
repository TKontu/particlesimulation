"""M1-007 device-memory layout model (LLM-built). Bytes per particle from the allocations in
crates/particlesimulation/src/{wcsph,neighbours,collector}.rs at the M1-007 head; checked against the
measured after_allocation_bytes of the M1-007 1 mm records; projected to 1e6 and 1e7 particles.
Usage: python3 -I memory_model.py <run_record.json> [...]  (prints JSON)."""
import json, sys

MAX_NB = 192
# Every particle (fluid + wall): positions x,y,z f64; neighbour keys, vals, sorted keys, sorted vals, counts (u32);
# neighbour list MAX_NB u32 slots.
ALL = {"positions_f64x3": 24, "sort_keys_vals_u32x4": 16, "neighbour_counts_u32": 4, "neighbour_list_u32xmax_nb": 4 * MAX_NB}
# Fluid only: vx,vy,vz,rho,ax,ay,az,drho f64; removed u32; wall_load 12 f64; collector px,py,pz,cap_x f64.
FLUID = {"state_and_rates_f64x8": 64, "removed_u32": 4, "wall_load_f64x12": 96, "collector_prev_pos_cap_x_f64x4": 32}
# Wall only: wall velocity 3, rest position 3, normal 3, rest normal 3, depth 1, ghost velocity 3, acceleration 3 (f64); group u32.
WALL = {"wall_vectors_f64x19": 152, "group_u32": 4}
CUB_TEMP_PER_PARTICLE = 8  # approx: CUB radix sort pairs (u32, u32) double buffer; measured residual absorbs the rest

def per(d): return sum(d.values())

def model(n_fluid, n_wall, cells):
    n = n_fluid + n_wall
    return n * (per(ALL) + CUB_TEMP_PER_PARTICLE) + n_fluid * per(FLUID) + n_wall * per(WALL) + 8 * cells

def find(d, k):
    if isinstance(d, dict):
        for a, b in d.items():
            if a == k: return b
            x = find(b, k)
            if x is not None: return x
    return None

out = {"bytes_per_particle": {"every_particle": per(ALL) + CUB_TEMP_PER_PARTICLE, "fluid_extra": per(FLUID), "wall_extra": per(WALL),
       "breakdown_every": ALL, "breakdown_fluid": FLUID, "breakdown_wall": WALL, "neighbour_list_share_of_fluid_particle":
       ALL["neighbour_list_u32xmax_nb"] / (per(ALL) + CUB_TEMP_PER_PARTICLE + per(FLUID))}, "checks": [], "projection": []}
for path in sys.argv[1:]:
    r = json.load(open(path))
    perf = find(r, "performance")
    nf = perf["fluid_particles"]; nw = perf["all_particles"] - nf
    meas = find(r, "after_allocation_bytes")
    m = model(nf, nw, 0)
    out["checks"].append({"record": path, "fluid": nf, "wall": nw, "model_bytes_excl_cells": m, "measured_after_allocation_bytes": meas,
                          "measured_minus_model_bytes": meas - m, "note": "difference = CUDA context/module overhead + cell table + allocation granularity"})
for n in (1_000_000, 10_000_000):
    for share in (0.3, 0.7):  # wall share of all particles: 0.7 as in this 1 mm housing (70 318 / 99 318), 0.3 for a larger housing
        nw = int(n * share); nf = n - nw
        b = model(nf, nw, 0)
        out["projection"].append({"particles": n, "wall_share": share, "bytes": b, "GiB": b / 2**30,
                                  "fits_6GB_lane_cap": b < 6e9, "fits_12GB_A2000": b < 12e9, "fits_24GB_3090": b < 24e9})
print(json.dumps(out, indent=1))
