#!/usr/bin/env python3
"""Put the particles of a saved state in cell order in memory, changing nothing else (R26/A53, LLM-built, not expert-reviewed).

usage: python3 -I reorder_state.py IN OUT [--shuffle SEED | --identity]      (needs numpy and a C compiler; no GPU)
Default: the order in which the solver's own neighbour search visits the particles (ps_cell_hash and a stable sort, kernels/neighbours.cu).
--shuffle: a random order. --identity: no change, the output is the input byte for byte. Refuses to write over any file.

Only slots with a particle in the bath change places among themselves. An empty slot stays where it is, because its parked position is
computed from its slot number (kernels/pool.cu, park): moved, it could later lie exactly on another parked slot. The free stack therefore
needs no change, but is mapped like every other slot number. Layout and file:line of every array: NOTES.md."""
import argparse, ctypes, hashlib, json, math, os, pathlib, struct, subprocess, sys, tempfile

import numpy as np

MAGIC, FORMAT, NONE = b"PSSTATE\0", 2, 0xFFFFFFFF
FLUID = ["x", "y", "z", "vx", "vy", "vz", "rho"]                                             # Solver::carried
AFTER = ["removed", "max_u2", "non_finite", "first_over", "last_umax", "ids", "cnt", "led", "free_stack", "schedules", "excluded_rows"]   # visit
PER_SLOT = [*FLUID, "removed", "ids"]                                                        # and the guard's uses per particle, in a host array
SIZE = {"removed": 4, "non_finite": 4, "first_over": 4, "free_stack": 4}                    # bytes per value; the others have 8
FNV = "unsigned long long f(const unsigned char *b, unsigned long long n, unsigned long long h) { while (n--) h = (h ^ *b++) * 0x100000001b3ULL; return h; }"
_fnv = None


class Refused(Exception):
    pass


def need(ok, why):
    if not ok:
        raise Refused(why)


def checksum(*parts):
    """FNV-1a 64 over the parts in turn (saved_state.rs, Fnv). A loop over 28 MB is slow in plain Python, so a few lines of C do it."""
    global _fnv
    if _fnv is None:
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["cc", "-O2", "-shared", "-fPIC", "-x", "c", "-", "-o", f"{d}/fnv.so"], input=FNV, text=True, check=True)
            _fnv = ctypes.CDLL(f"{d}/fnv.so").f
        _fnv.restype, _fnv.argtypes = ctypes.c_uint64, [ctypes.c_char_p, ctypes.c_uint64, ctypes.c_uint64]
    h = 0xCBF29CE484222325
    for p in parts:
        h = _fnv(p, len(p), h)
    return h


class State:
    """head: bytes up to the first array, kept as they are. host: arrays of the run loop. a: the solver's arrays by name."""

    def __init__(self, b):
        need(len(b) >= 28 and b[:8] == MAGIC, "not a saved state of particlesimulation")
        fmt, n = struct.unpack("<IQ", b[8:20])
        need(fmt == FORMAT, f"format {fmt}, this tool knows {FORMAT}")
        need(struct.unpack("<Q", b[-8:])[0] == checksum(b[:-8]), "damaged: the checksum is wrong")
        self.head, self.header = b[:20 + n], json.loads(b[20:20 + n])
        at, arrays = 20 + n, []
        while at < len(b) - 8:
            size, count = struct.unpack("<IQ", b[at:at + 12])
            need(size in (4, 8) and at + 12 + size * count <= len(b) - 8, "an array runs past the end")
            arrays.append(np.frombuffer(b, f"<u{size}", count, at + 12))
            at += 12 + size * count
        k = self.header["host_arrays"]
        need(len(arrays) == k + len(FLUID) + len(AFTER), f"{len(arrays)} arrays: not a state of a scene with circulation")
        self.host, self.a = arrays[:k], dict(zip(FLUID + AFTER, arrays[k:]))
        self.n = n = len(self.a["x"])
        # The guard's uses per particle (M1-087) lie in the last host array but one, after 9 sums per wall group (Solver::guard_state).
        prm = self.header["case"]["wcsph"]
        self.sums = 9 * (len(self.header["case"]["bodies"]) + 1) if prm.get("wall_map_guard") else None
        if self.sums is not None:
            need(k >= 2 and len(self.host[-2]) == self.sums + n, "the sums of the wall guard do not fit the case")
        for name, v in self.a.items():
            need(v.itemsize == SIZE.get(name, 8), f"{name}: values of {v.itemsize} bytes")
            need(name not in [*PER_SLOT, "free_stack"] or len(v) == n, f"{name}: {len(v)} values for {n} slots")
        for k, v in enumerate(self.host):
            need((k == len(self.host) - 2 and self.sums is not None) or len(v) < n, f"host array {k} has a value per slot that this tool does not know")
        a = self.a
        need([len(a[q]) for q in ("cnt", "led", "first_over")] == [8, 16, 2], "counters, ledger or speed record of another length")
        self.top = int(a["cnt"][0])
        free = a["free_stack"][:self.top]
        need(self.top <= n and len(np.unique(free)) == self.top and (free < n).all() and (a["removed"][free] != 0).all(), "the free stack names a slot twice or one in use")
        need(len(np.unique(a["ids"])) == n, "two slots have the same particle id")
        self.grid = grid(self.header["case"])
        need(parked_in_place(self), "an empty slot does not lie at the parking place of its number: the grid read from the case is not the solver's")

    def uses(self):
        return self.host[-2][self.sums:] if self.sums is not None else np.zeros(self.n, "<u8")

    def parts(self):
        out = [self.head]
        for v in [*self.host, *self.a.values()]:
            out += [struct.pack("<IQ", v.itemsize, len(v)), v.tobytes()]
        return [*out, struct.pack("<Q", checksum(*out))]


def grid(case):
    """Cell grid of the solver: lattice_state (case.rs), initial_state (scene.rs), NeighbourSearch::with_layout (neighbours.rs), Parking::new (pool.rs)."""
    dp, w = case["spacing_m"], case["wcsph"]
    h = 2.0 * (w["h_ratio"] * dp)
    pad = w["wall_layers"] * dp
    hi = [s + pad for s in case["housing"]["size_m"]]
    hi[0] += 3.0 * 2.0 * w["h_ratio"] * dp * (1.0 + 1e-6)
    cell = h * (1.0 + 1e-6)
    return dict(origin=[-pad] * 3, cell=cell, dims=[math.floor((v + pad) / cell) + 1 for v in hi], park_x0=hi[0] + 1.0, park_dx=10.0 * h,
                park_n=[max(math.floor((v + pad) / cell), 1) for v in hi])


def keys(s):
    """ps_cell_hash: cx + nx (cy + ny cz), the first and last cell of an axis taking what lies outside."""
    c = [np.clip(np.floor((s.a[q].view("<f8") - o) / s.grid["cell"]), 0, n - 1).astype(np.int64) for q, o, n in zip("xyz", s.grid["origin"], s.grid["dims"])]
    return c[0] + s.grid["dims"][0] * (c[1] + s.grid["dims"][1] * c[2])


def parked_in_place(s):
    """Every empty slot lies where `park` puts its number. Also the proof that cell edge, y and z origin and far x end of `grid` are the solver's."""
    i, g = np.flatnonzero(s.a["removed"]), s.grid
    _, ny, nz = g["park_n"]
    want = [g["park_x0"] + i * g["park_dx"], g["origin"][1] + (i % ny + 0.5) * g["cell"], g["origin"][2] + (i // ny % nz + 0.5) * g["cell"]]
    return all(np.abs(s.a[q].view("<f8")[i] - w).max(initial=0.0) <= 1e-9 for q, w in zip("xyz", want))


def order(s, how="cell", seed=0):
    """src: new slot k takes what lay in slot src[k]."""
    src, live = np.arange(s.n), np.flatnonzero(s.a["removed"] == 0)
    if how == "cell":
        src[live] = live[np.argsort(keys(s)[live], kind="stable")]
    elif how == "shuffle":
        src[live] = np.random.default_rng(seed).permutation(live)
    return src


def apply(s, src):
    """Move every per-slot array and rename every slot number, in place."""
    new = np.empty(s.n, "<u4")
    new[src] = np.arange(s.n, dtype="<u4")                                                   # new place of each old slot
    for q in PER_SLOT:
        s.a[q] = s.a[q][src]
    if s.sums is not None:
        s.host[-2] = np.concatenate([s.host[-2][:s.sums], s.host[-2][s.sums:][src]])
    free = s.a["free_stack"].copy()
    free[:s.top] = new[free[:s.top]]                                                         # above the top lie used-up entries no step reads
    s.a["free_stack"] = free
    if s.a["first_over"][0] != NONE:
        s.a["first_over"] = np.array([new[s.a["first_over"][0]], s.a["first_over"][1]], "<u4")


def fingerprint(s):
    """Digest of everything the state says, with particles named by id and not by slot: equal for two orders of one state."""
    h = lambda v: hashlib.sha256(v.tobytes()).hexdigest()
    by_id, ids, over = np.argsort(s.a["ids"], kind="stable"), s.a["ids"], s.a["first_over"]
    out = {q: h(s.a[q][by_id]) for q in PER_SLOT} | {"guard_uses": h(s.uses()[by_id])}
    out["free_stack"] = h(ids[s.a["free_stack"][:s.top]]) + h(s.a["free_stack"][s.top:])     # the same particles in the same order
    out["first_over"] = [int(ids[over[0]]) if over[0] != NONE else None, int(over[1])]
    out |= {q: h(v) for q, v in s.a.items() if q not in out}
    out["header"] = hashlib.sha256(s.head).hexdigest()
    out["host"] = [h(v[:s.sums]) if s.sums is not None and k == len(s.host) - 2 else h(v) for k, v in enumerate(s.host)]
    out["empty_slots_in_place"] = h(np.flatnonzero(s.a["removed"])) if parked_in_place(s) else "moved"
    return out


def visited(s):
    """Ids in the order the solver's search visits the particles of the bath: its stable sort by cell key over all slots."""
    v = np.argsort(keys(s), kind="stable")
    return s.a["ids"][v[s.a["removed"][v] == 0]]


def in_a_row(s):
    """Share of the particles whose successor in memory lies in the same cell."""
    k = keys(s)[s.a["removed"] == 0]
    return float((k[1:] == k[:-1]).mean())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("input", type=pathlib.Path)
    ap.add_argument("output", type=pathlib.Path)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--shuffle", type=int, metavar="SEED")
    g.add_argument("--identity", action="store_true")
    o = ap.parse_args(argv)
    how = "identity" if o.identity else "cell" if o.shuffle is None else "shuffle"
    try:
        need(not os.path.lexists(o.output), f"{o.output} exists")
        b = o.input.read_bytes()
        sha_in = hashlib.sha256(b).hexdigest()
        s = State(b)
        del b
        before, row, src = fingerprint(s), in_a_row(s), order(s, how, o.shuffle or 0)
        apply(s, src)
        wrong = [q for q, v in fingerprint(s).items() if v != before[q]]
        need(not wrong, f"the new state is not the same particles: {wrong}")
        parts = s.parts()
        part = o.output.with_name(o.output.name + ".part")
        with open(part, "xb") as f:
            f.writelines(parts)
        os.link(part, o.output)                                                              # fails when the name has come into use
        part.unlink()
    except (Refused, OSError) as e:
        print(f"REFUSED {o.input}: {e}", file=sys.stderr)
        return 1
    print(json.dumps(dict(order=how, input_sha256=sha_in, output_sha256=hashlib.sha256(b"".join(parts)).hexdigest(), slots=s.n, empty_slots=int((s.a["removed"] != 0).sum()),
                          particles_moved=int((src != np.arange(s.n)).sum()), next_in_memory_in_same_cell=[round(row, 4), round(in_a_row(s), 4)])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
