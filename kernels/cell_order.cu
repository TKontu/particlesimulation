// Particle state in cell order (M1-115, decision 0032). Host side, order and reasons: crates/particlesimulation/src/cell_order.rs.
//
// The grid sort of the step has visited every slot cell by cell. ps_cub_live_slots (cub_sort.cu) takes two lists from it, both of *live entries:
//   from[r]  slot of the r-th particle in the order of that visit       to[r]  r-th slot with a particle, by slot number
// What lies in slot from[r] goes to slot to[r]. Slots without a particle (removed != 0) and wall particles (slot >= n_fluid) are in neither
// list, so nothing here reads or writes them: a parked position is computed from its slot number (pool.cu, park) and stays right.

// How much of the order in memory is left: seen[0] += 1 for two slots in a row that both hold a particle, seen[1] += 1 if those lie in one cell or
// in two that touch. keys: cell of every slot, cx + nx (cy + ny cz), from ps_cell_hash. Host oracle: order_seen in cell_order.rs.
extern "C" __global__ void ps_order_seen(const unsigned int *keys, const unsigned int *removed, unsigned int n_fluid, unsigned int nx, unsigned int ny, unsigned int *seen) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i + 1 >= n_fluid || removed[i] != 0 || removed[i + 1] != 0) return;
    unsigned int a = keys[i], b = keys[i + 1];
    int dx = (int)(a % nx) - (int)(b % nx), dy = (int)(a / nx % ny) - (int)(b / nx % ny), dz = (int)(a / nx / ny) - (int)(b / nx / ny);
    atomicAdd(&seen[0], 1u);
    if (abs(dx) <= 1 && abs(dy) <= 1 && abs(dz) <= 1) atomicAdd(&seen[1], 1u);
}

#define RANK unsigned int r = blockIdx.x * blockDim.x + threadIdx.x; if (r >= n || r >= *live) return

// New slot of every particle, by its old one; entries of other slots are not written.
extern "C" __global__ void ps_order_new_places(const unsigned int *from, const unsigned int *to, const unsigned int *live, unsigned int n, unsigned int *new_place) {
    RANK;
    new_place[from[r]] = to[r];
}

// Rename the slot numbers kept in `slots`: the visited order of the search (n = all particles) and the speed record (n = 1). Numbers of walls, of
// empty slots and "none" (0xffffffff) stay. removed[] is the same before and after the move, for the same slots hold particles.
extern "C" __global__ void ps_order_rename(const unsigned int *new_place, const unsigned int *removed, unsigned int n_fluid, unsigned int n, unsigned int *slots) {
    unsigned int s = blockIdx.x * blockDim.x + threadIdx.x;
    if (s >= n) return;
    unsigned int j = slots[s];
    if (j < n_fluid && removed[j] == 0) slots[s] = new_place[j];
}

// The move itself, over a spare copy: first every value out (r by from), then every value in (r by to).
extern "C" __global__ void ps_order_out8(const unsigned int *from, const unsigned int *live, unsigned int n,
    const unsigned long long *a, const unsigned long long *b, const unsigned long long *c, const unsigned long long *d,
    unsigned long long *sa, unsigned long long *sb, unsigned long long *sc, unsigned long long *sd) {
    RANK;
    unsigned int i = from[r];
    sa[r] = a[i]; sb[r] = b[i]; sc[r] = c[i]; sd[r] = d[i];
}
extern "C" __global__ void ps_order_in8(const unsigned int *to, const unsigned int *live, unsigned int n,
    const unsigned long long *sa, const unsigned long long *sb, const unsigned long long *sc, const unsigned long long *sd,
    unsigned long long *a, unsigned long long *b, unsigned long long *c, unsigned long long *d) {
    RANK;
    unsigned int i = to[r];
    a[i] = sa[r]; b[i] = sb[r]; c[i] = sc[r]; d[i] = sd[r];
}
extern "C" __global__ void ps_order_out4(const unsigned int *from, const unsigned int *live, unsigned int n, const unsigned int *a, unsigned int *sa) { RANK; sa[r] = a[from[r]]; }
extern "C" __global__ void ps_order_in4(const unsigned int *to, const unsigned int *live, unsigned int n, const unsigned int *sa, unsigned int *a) { RANK; a[to[r]] = sa[r]; }
