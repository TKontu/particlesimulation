// C ABI over CUB DeviceRadixSort::SortPairs (CUDA 12.8 toolkit CCCL) for the grid sort (M0-002).
// All buffers are owned by the Rust host (cudarc); the sort is enqueued on the caller's stream.
#include <cub/device/device_radix_sort.cuh>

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
