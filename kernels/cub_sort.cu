// C ABI over CUB (CUDA 12.8 toolkit CCCL): DeviceRadixSort::SortPairs for the grid sort (M0-002), DeviceSelect::If for the cell order (M1-115).
// All buffers are owned by the Rust host (cudarc); the sort is enqueued on the caller's stream.
#include <cub/device/device_radix_sort.cuh>
#include <cub/device/device_select.cuh>
#include <thrust/iterator/counting_iterator.h>

extern "C" int ps_cub_sort_pairs_temp_bytes(unsigned int n, int end_bit, size_t *bytes) {
    return (int)cub::DeviceRadixSort::SortPairs(nullptr, *bytes, (const unsigned int *)nullptr, (unsigned int *)nullptr,
                                                (const unsigned int *)nullptr, (unsigned int *)nullptr, (int)n, 0, end_bit);
}

extern "C" int ps_cub_sort_pairs(void *temp, size_t bytes, const unsigned int *keys_in, unsigned int *keys_out,
                                 const unsigned int *vals_in, unsigned int *vals_out, unsigned int n, int end_bit,
                                 void *stream) {
    return (int)cub::DeviceRadixSort::SortPairs(temp, bytes, keys_in, keys_out, vals_in, vals_out, (int)n, 0, end_bit,
                                                (cudaStream_t)stream);
}

// Liquid slots that hold a particle (M1-115; kernels/cell_order.cu). Both selections keep the order of their input, so nothing is sorted again.
struct HoldsParticle {
    const unsigned int *removed;
    unsigned int n_fluid;
    __host__ __device__ bool operator()(unsigned int j) const { return j < n_fluid && removed[j] == 0; }
};

// Enough for both selections of ps_cub_live_slots: the first visits all n particles, the second the n_fluid slots.
extern "C" int ps_cub_live_slots_temp_bytes(unsigned int n, unsigned int n_fluid, size_t *bytes) {
    HoldsParticle h{nullptr, n_fluid};
    size_t a = 0, b = 0;
    unsigned int *out = nullptr;
    cudaError_t e = cub::DeviceSelect::If(nullptr, a, (const unsigned int *)nullptr, out, out, (int)n, h);
    if (e != cudaSuccess) return (int)e;
    e = cub::DeviceSelect::If(nullptr, b, thrust::counting_iterator<unsigned int>(0u), out, out, (int)n_fluid, h);
    *bytes = a > b ? a : b;
    return (int)e;
}

// from: the slots with a particle in the order of `visited` (n entries, walls among them); to: the same slots by number; live: how many.
extern "C" int ps_cub_live_slots(void *temp, size_t bytes, const unsigned int *visited, const unsigned int *removed, unsigned int n, unsigned int n_fluid,
                                 unsigned int *from, unsigned int *to, unsigned int *live, void *stream) {
    HoldsParticle h{removed, n_fluid};
    cudaError_t e = cub::DeviceSelect::If(temp, bytes, visited, from, live, (int)n, h, (cudaStream_t)stream);
    if (e != cudaSuccess) return (int)e;
    return (int)cub::DeviceSelect::If(temp, bytes, thrust::counting_iterator<unsigned int>(0u), to, live, (int)n_fluid, h, (cudaStream_t)stream);
}
