# Fused fluid-rates and multi-body wall-map passes: rejected

LLM-built, not expert-reviewed. Rules: validation/runs/M1-115/fused_rates_maps/RULES.md. A: wall_map_reach_test + shift_single_precision. B: + fused_rates_maps.

- broken: mixed_2mm gained 0.996 and 0.999, 1.1 is asked in both pairs

ptxas (`ps_wcsph_rates_f32_fast`): {'kernel': 'ps_wcsph_rates_f32_fast', 'arch': 'sm_86', 'stack_bytes': 0, 'spill_stores': 0, 'spill_loads': 0, 'registers': 56}

GPU tests: {'passed': 340, 'failed': 0, 'ignored': 3, 'gpu_named_tests_passed': 129, 'pass': True, 'exit': '0'}

## Speed

| case | A, million | B, million | B1/A1 | B2/A2 | rates A1, s | rates B1, s | maps A1, s | maps B1, s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `mixed_2mm` | 6.272 | 6.258 | 0.996 | 0.999 | 5.7915 | 4.1961 | 2.9107 | 2.6676 |
| `fresh_2mm` | - | - | - | - | - | - | - | - |
| `splash_4mm` | - | - | - | - | - | - | - | - |

Million fluid-particle-steps per second.

## Exact Parity

| case | identical | A state hash | B state hash | differences |
| --- | ---: | ---: | ---: | ---: |
| `mixed_2mm pair 1` | yes | 6349a3de4bba0979 | 6349a3de4bba0979 | - |
| `mixed_2mm pair 2` | yes | 6349a3de4bba0979 | 6349a3de4bba0979 | - |
