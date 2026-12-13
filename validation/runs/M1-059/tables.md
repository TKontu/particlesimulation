# M1-059: all tables

LLM-built, not expert-reviewed. Written by `report.py` from `summary.json`; rules: [RULES.md](RULES.md).
**run** = the code itself ran; **evaluated** = its formulas in `refterms.py`. S = SPHinXsys, D = DualSPHysics v5.4.0.

## Test 4: which pairs the limiter damps

Force on one sheet, + = towards the other sheet; negative work = damping. Density rate of S against ours: equal / equal.

| side | approaching: m/s2 | W | separating: m/s2 | W |
| --- | --- | --- | --- | --- |
| ours, run | -2285 | -18.28 | 2285 | -18.28 |
| ours, limiter, run | -107 | -0.85 | 0 | 0.00 |
| S, evaluated | 0 | 0.00 | 107 | -0.85 |
| S, InterfaceState sign, evaluated | -107 | -0.85 | 0 | 0.00 |

## Test 3: push away from the wall [m/s2], dissipation only

| wall | height [spacings] | motion | ours, run | ours with limiter, run | M1-056 rule, evaluated | S, evaluated | S with the other sign, evaluated |
| --- | --- | --- | --- | --- | --- | --- | --- |
| flat | 0.5 | sliding 8.43 m/s | 0 | 9520 | 0 | 0 | 0 |
| flat | 0.5 | approaching 0.2 m/s | 3201 | 30 | 30 | 0 | 73 |
| flat | 0.5 | approaching 2 m/s | 32007 | 3003 | 3003 | 0 | 7285 |
| flat | 0.5 | receding 2 m/s | -32007 | 0 | 0 | -7285 | 0 |
| flat | 1.0 | sliding 8.43 m/s | 0 | 3452 | 0 | 0 | 0 |
| flat | 1.0 | approaching 0.2 m/s | 1885 | 19 | 19 | 0 | 33 |
| flat | 1.0 | approaching 2 m/s | 18854 | 1926 | 1926 | 0 | 3290 |
| flat | 1.0 | receding 2 m/s | -18854 | 0 | 0 | -3290 | 0 |
| flat | 1.5 | sliding 8.43 m/s | 0 | 635 | 0 | 0 | 0 |
| flat | 1.5 | approaching 0.2 m/s | 640 | 7 | 7 | 0 | 9 |
| flat | 1.5 | approaching 2 m/s | 6401 | 702 | 702 | 0 | 935 |
| flat | 1.5 | receding 2 m/s | -6401 | 0 | 0 | -935 | 0 |
| disk | 0.5 | sliding 8.43 m/s | 4 | 9502 | 0 | 0 | 0 |
| disk | 0.5 | approaching 0.2 m/s | 3172 | 30 | 29 | 0 | 70 |
| disk | 0.5 | approaching 2 m/s | 31719 | 2988 | 2871 | 0 | 7048 |
| disk | 0.5 | receding 2 m/s | -31719 | 0 | 0 | -7048 | 0 |
| disk | 1.0 | sliding 8.43 m/s | -1 | 3466 | 0 | 0 | 0 |
| disk | 1.0 | approaching 0.2 m/s | 1841 | 19 | 18 | 0 | 32 |
| disk | 1.0 | approaching 2 m/s | 18414 | 1891 | 1833 | 0 | 3155 |
| disk | 1.0 | receding 2 m/s | -18414 | 0 | 0 | -3155 | 0 |
| disk | 1.5 | sliding 8.43 m/s | 0 | 639 | 0 | 0 | 0 |
| disk | 1.5 | approaching 0.2 m/s | 614 | 7 | 7 | 0 | 9 |
| disk | 1.5 | approaching 2 m/s | 6143 | 676 | 663 | 0 | 886 |
| disk | 1.5 | receding 2 m/s | -6143 | 0 | 0 | -886 | 0 |

## Test 3: drag along the wall's motion [m/s2], dissipation only

| wall | height [spacings] | motion | ours, run | ours with limiter, run | M1-056 rule, evaluated | S, evaluated | S with the other sign, evaluated |
| --- | --- | --- | --- | --- | --- | --- | --- |
| flat | 0.5 | sliding 8.43 m/s | 60485 | 9846 | 0 | 0 | 0 |
| flat | 1.0 | sliding 8.43 m/s | 18037 | 2449 | 0 | 0 | 0 |
| flat | 1.5 | sliding 8.43 m/s | 2923 | 309 | 0 | 0 | 0 |
| disk | 0.5 | sliding 8.43 m/s | 57157 | 9295 | 0 | 0 | 0 |
| disk | 1.0 | sliding 8.43 m/s | 16908 | 2321 | 0 | 0 | 0 |
| disk | 1.5 | sliding 8.43 m/s | 2703 | 293 | 0 | 0 | 0 |

## Everything at once: rms difference over the larger rms

Disturbed box, both sides evaluated with smoothing length 1.5 spacings (our formulas equal our solver, `check.json`).

| term | ours with limiter against S | against S with the other sign | rms ours | rms S |
| --- | --- | --- | --- | --- |
| pressure | 0.5 % | 0.5 % | 361.3 | 361.4 |
| dissipation | 80.0 % | 45.0 % | 48.95 | 55.67 |
| viscosity | 0.3 % | 0.3 % | 0.03637 | 0.03637 |
| drho_velocity | 0.3 % | 0.3 % | 2.537e+04 | 2.537e+04 |
| drho_jump | 0.4 % | 0.4 % | 4.727e+04 | 4.728e+04 |

## Test 2a: density that the sum gives to liquid in the floor, above rest [%]

Evaluated. 1 % is 25 000 Pa.

| liquid | depth [spacings] | h 1.3 (S) | h 1.5 (ours) |
| --- | --- | --- | --- |
| one | 0.1 | 5.4 | 3.0 |
| one | 0.3 | 8.9 | 4.9 |
| one | 0.6 | 13.1 | 7.4 |
| one | 0.9 | 15.4 | 9.2 |
| one_between | 0.1 | 9.5 | 5.6 |
| one_between | 0.3 | 11.5 | 6.8 |
| one_between | 0.6 | 14.2 | 8.5 |
| one_between | 0.9 | 15.8 | 9.9 |
| layer | 0.1 | 15.7 | 10.6 |
| layer | 0.3 | 25.0 | 17.2 |
| layer | 0.6 | 37.4 | 26.9 |
| layer | 0.9 | 45.4 | 34.7 |
| followed | 0.1 | 52.1 | 44.5 |
| followed | 0.3 | 52.5 | 44.7 |
| followed | 0.6 | 52.7 | 44.8 |
| followed | 0.9 | 52.1 | 44.5 |

## Test 2a: liquid 0.3 spacings inside the floor, 30 ms

| liquid | side | how | out | at [ms] | height at the end [spacings] | fastest particle [m/s] | all liquid in walls at the end |
| --- | --- | --- | --- | --- | --- | --- | --- |
| followed | S | evaluated | yes | 0.7 | 2.03 | 18.10 | 4 |
| followed | S, 1.5 | evaluated | yes | 5.8 | 1.73 | 14.33 | 4 |
| followed | ours | run | no |  | -0.30 | 0.00 | 100 |
| followed | ours + reset | evaluated | yes | 1.3 | 0.45 | 7.79 | 0 |
| followed | ours + reset, limiter | evaluated | yes | 0.5 | 2.73 | 14.20 | 0 |
| followed | ours, limiter | run | no |  | -0.43 | 0.17 | 100 |
| followed | ours, limiter, v_w | run | no |  | -0.76 | 0.23 | 100 |
| layer | D | run | no |  | -0.01 | 0.51 | 56 |
| layer | D, no-penetration | run | no |  | 0.02 | 0.49 | 28 |
| layer | S | evaluated | yes | 19.8 | 2.28 | 11.30 | 40 |
| layer | S, 1.5 | evaluated | no |  | 1.20 | 7.05 | 36 |
| layer | ours | run | no |  | -0.29 | 0.01 | 100 |
| layer | ours + reset | evaluated | yes | 1.5 | 0.16 | 5.34 | 0 |
| layer | ours + reset, limiter | evaluated | yes | 0.4 | 1.49 | 8.95 | 0 |
| layer | ours, limiter | run | no |  | -0.17 | 0.18 | 80 |
| layer | ours, limiter, v_w | run | no |  | -0.20 | 0.18 | 100 |
| one | S | evaluated | yes | 24.4 | 0.13 | 2.35 | 0 |
| one | S, 1.5 | evaluated | yes | 29.6 | 0.01 | 1.32 | 0 |
| one | ours | run | no |  | -0.29 | 0.00 | 1 |
| one | ours + reset | evaluated | no |  | -0.02 | 0.74 | 1 |
| one | ours + reset, limiter | evaluated | yes | 2.1 | 0.51 | 1.59 | 0 |
| one | ours, limiter | run | no |  | -0.26 | 0.03 | 1 |
| one | ours, limiter, v_w | run | no |  | -0.36 | 0.06 | 1 |
| one_between | D | run | no |  | -0.19 | 0.09 | 1 |
| one_between | D, no-penetration | run | no |  | -0.19 | 0.09 | 1 |
| one_between | S | evaluated | yes | 15.8 | 0.15 | 2.76 | 0 |
| one_between | S, 1.5 | evaluated | yes | 26.2 | 0.07 | 1.68 | 0 |
| one_between | ours | run | no |  | -0.29 | 0.00 | 1 |
| one_between | ours + reset | evaluated | yes | 6.2 | 0.07 | 0.96 | 0 |
| one_between | ours + reset, limiter | evaluated | yes | 1.1 | 0.46 | 2.12 | 0 |
| one_between | ours, limiter | run | no |  | -0.29 | 0.06 | 1 |
| one_between | ours, limiter, v_w | run | no |  | -0.44 | 0.11 | 1 |

## Test 2b: false pressure of the sum at once, lowest layer [Pa]

Evaluated. Hydrostatic pressure there is 466 Pa, stagnation pressure of the M1-055 jet 3920 Pa.

| arrangement | mean | scatter | largest |
| --- | --- | --- | --- |
| lattice, h 1.3 | -466 | 0 | -466 |
| lattice, h 1.5 | -466 | 0 | -466 |
| 5 %, seed 1, h 1.3 | 8246 | 12354 | 65586 |
| 5 %, seed 1, h 1.5 | 5244 | 7894 | 39314 |
| 5 %, seed 2, h 1.3 | 9917 | 16204 | 61203 |
| 5 %, seed 2, h 1.5 | 7069 | 11711 | 47137 |
| 5 %, seed 3, h 1.3 | 9956 | 13480 | 57079 |
| 5 %, seed 3, h 1.5 | 6776 | 9803 | 36219 |
| 10 %, seed 1, h 1.3 | 18068 | 25609 | 133613 |
| 10 %, seed 1, h 1.5 | 11430 | 16126 | 78849 |
| 10 %, seed 2, h 1.3 | 21707 | 33487 | 123916 |
| 10 %, seed 2, h 1.5 | 15428 | 24025 | 96143 |
| 10 %, seed 3, h 1.3 | 21391 | 27765 | 117862 |
| 10 %, seed 3, h 1.5 | 14429 | 19948 | 74867 |

## Test 2b: the same liquid during 0.05 to 0.1 s

| arrangement | side | how | false pressure, lowest layer [Pa] | floor force over weight | its swing (std) | fastest [m/s] |
| --- | --- | --- | --- | --- | --- | --- |
| 10 %, seed 1 | D | run | 3 |  |  | 0.095 |
| 10 %, seed 1 | S | evaluated | 103 | 1.074 | 0.200 | 0.281 |
| 10 %, seed 1 | S, 1.5 | evaluated | -14 | 1.019 | 0.322 | 0.162 |
| 10 %, seed 1 | ours | run | -7 | 1.000 | 0.000 | 0.001 |
| 10 %, seed 1 | ours + reset | evaluated | -66 | 1.002 | 0.052 | 0.009 |
| 10 %, seed 1 | ours + reset, limiter | evaluated | 10 | 1.021 | 0.095 | 0.104 |
| 10 %, seed 1 | ours, limiter | run | -6 | 1.000 | 0.002 | 0.036 |
| 10 %, seed 2 | S | evaluated | 164 | 1.110 | 0.357 | 0.495 |
| 10 %, seed 2 | S, 1.5 | evaluated | -1 | 1.020 | 0.301 | 0.165 |
| 10 %, seed 2 | ours | run | -7 | 1.000 | 0.000 | 0.001 |
| 10 %, seed 2 | ours + reset | evaluated | -79 | 1.002 | 0.056 | 0.010 |
| 10 %, seed 2 | ours + reset, limiter | evaluated | 10 | 1.015 | 0.144 | 0.160 |
| 10 %, seed 2 | ours, limiter | run | -4 | 1.000 | 0.002 | 0.038 |
| 10 %, seed 3 | S | evaluated | 169 | 1.131 | 0.335 | 0.504 |
| 10 %, seed 3 | S, 1.5 | evaluated | 3 | 1.020 | 0.289 | 0.175 |
| 10 %, seed 3 | ours | run | -7 | 1.000 | 0.000 | 0.001 |
| 10 %, seed 3 | ours + reset | evaluated | -56 | 1.002 | 0.030 | 0.010 |
| 10 %, seed 3 | ours + reset, limiter | evaluated | 14 | 1.022 | 0.154 | 0.164 |
| 10 %, seed 3 | ours, limiter | run | -4 | 1.000 | 0.002 | 0.038 |
| 5 %, seed 1 | S | evaluated | -1 | 1.002 | 0.261 | 0.132 |
| 5 %, seed 1 | S, 1.5 | evaluated | -28 | 1.002 | 0.381 | 0.154 |
| 5 %, seed 1 | ours | run | -3 | 1.000 | 0.000 | 0.001 |
| 5 %, seed 1 | ours + reset | evaluated | -33 | 1.002 | 0.027 | 0.008 |
| 5 %, seed 1 | ours + reset, limiter | evaluated | -3 | 0.999 | 0.032 | 0.037 |
| 5 %, seed 1 | ours, limiter | run | -3 | 1.000 | 0.001 | 0.021 |
| 5 %, seed 2 | S | evaluated | 1 | 0.995 | 0.236 | 0.137 |
| 5 %, seed 2 | S, 1.5 | evaluated | -22 | 1.002 | 0.356 | 0.152 |
| 5 %, seed 2 | ours | run | -3 | 1.000 | 0.000 | 0.000 |
| 5 %, seed 2 | ours + reset | evaluated | -37 | 1.002 | 0.027 | 0.006 |
| 5 %, seed 2 | ours + reset, limiter | evaluated | -1 | 1.003 | 0.023 | 0.051 |
| 5 %, seed 2 | ours, limiter | run | -2 | 1.000 | 0.001 | 0.021 |
| 5 %, seed 3 | S | evaluated | -2 | 0.988 | 0.282 | 0.159 |
| 5 %, seed 3 | S, 1.5 | evaluated | -30 | 1.002 | 0.397 | 0.153 |
| 5 %, seed 3 | ours | run | -3 | 1.000 | 0.000 | 0.001 |
| 5 %, seed 3 | ours + reset | evaluated | -33 | 1.001 | 0.018 | 0.008 |
| 5 %, seed 3 | ours + reset, limiter | evaluated | -1 | 1.001 | 0.026 | 0.047 |
| 5 %, seed 3 | ours, limiter | run | -2 | 1.000 | 0.001 | 0.021 |
| lattice | D | run | 1 |  |  | 0.072 |
| lattice | S | evaluated | 6 | 0.993 | 0.242 | 0.130 |
| lattice | S, 1.5 | evaluated | -32 | 1.002 | 0.439 | 0.147 |
| lattice | ours | run | 0 | 1.000 | 0.000 | 0.000 |
| lattice | ours + reset | evaluated | -4 | 1.000 | 0.003 | 0.001 |
| lattice | ours + reset, limiter | evaluated | 0 | 1.000 | 0.007 | 0.006 |
| lattice | ours, limiter | run | 0 | 1.000 | 0.000 | 0.005 |

## Test 5: one particle moving at a wall

| place | speed [m/s] | side | how | lowest height [spacings], below 0 = in the wall | height at the end | speed at the end [m/s], + = away |
| --- | --- | --- | --- | --- | --- | --- |
| alone | 0.2 | D | run | 1.46 | 1.51 | -0.20 |
| alone | 0.2 | D, no-penetration | run | 1.46 | 1.51 | -0.20 |
| alone | 0.2 | S | evaluated | 1.29 | 1.29 | -0.00 |
| alone | 0.2 | S without reset | evaluated | 1.39 | 1.39 | 0.01 |
| alone | 0.2 | S, 1.5 | evaluated | 1.43 | 1.43 | -0.00 |
| alone | 0.2 | S, other sign of the limiter | evaluated | 1.30 | 1.30 | -0.00 |
| alone | 0.2 | ours, M1-055 at 1.0 | evaluated | 1.48 | 1.50 | -0.00 |
| alone | 0.2 | ours, M1-055 at 1.0, limiter | evaluated | 1.44 | 1.58 | -0.30 |
| alone | 0.2 | ours, M1-055 at 1.25 | evaluated | 1.48 | 1.50 | -0.00 |
| alone | 0.2 | ours, M1-055 at 1.25, limiter | evaluated | 1.44 | 1.58 | -0.30 |
| alone | 0.2 | ours, ghost | run | 1.48 | 1.50 | -0.00 |
| alone | 0.2 | ours, ghost, limiter | run | 1.42 | 1.43 | -0.07 |
| alone | 0.2 | ours, v_w | run | 1.48 | 1.50 | -0.00 |
| alone | 0.2 | ours, v_w + reset | evaluated | 1.47 | 1.47 | -0.00 |
| alone | 0.2 | ours, v_w + reset, limiter | evaluated | 1.35 | 1.35 | -0.00 |
| alone | 0.2 | ours, v_w, limiter | run | 1.44 | 1.59 | -0.27 |
| alone | 1.0 | D | run | 1.34 | 4.07 | 0.60 |
| alone | 1.0 | D, no-penetration | run | 1.34 | 4.07 | 0.60 |
| alone | 1.0 | S | evaluated | 1.09 | 1.09 | -0.00 |
| alone | 1.0 | S without reset | evaluated | 1.27 | 2.69 | 0.27 |
| alone | 1.0 | S, 1.5 | evaluated | 1.26 | 1.26 | -0.00 |
| alone | 1.0 | S, other sign of the limiter | evaluated | 1.12 | 1.12 | -0.00 |
| alone | 1.0 | ours, M1-055 at 1.0 | evaluated | 1.42 | 1.51 | -0.00 |
| alone | 1.0 | ours, M1-055 at 1.0, limiter | evaluated | 1.35 | 1.47 | -0.81 |
| alone | 1.0 | ours, M1-055 at 1.25 | evaluated | 1.42 | 1.51 | -0.00 |
| alone | 1.0 | ours, M1-055 at 1.25, limiter | evaluated | 1.35 | 1.47 | -0.81 |
| alone | 1.0 | ours, ghost | run | 1.43 | 1.51 | 0.00 |
| alone | 1.0 | ours, ghost, limiter | run | 1.39 | 1.74 | -0.39 |
| alone | 1.0 | ours, v_w | run | 1.42 | 1.51 | -0.00 |
| alone | 1.0 | ours, v_w + reset | evaluated | 1.39 | 1.39 | -0.00 |
| alone | 1.0 | ours, v_w + reset, limiter | evaluated | 1.16 | 1.16 | -0.00 |
| alone | 1.0 | ours, v_w, limiter | run | 1.35 | 1.50 | -0.84 |
| alone | 2.0 | D | run | 1.23 | 4.95 | 1.84 |
| alone | 2.0 | D, no-penetration | run | 1.23 | 4.95 | 1.84 |
| alone | 2.0 | S | evaluated | 0.93 | 0.93 | -0.00 |
| alone | 2.0 | S without reset | evaluated | 1.06 | 1.14 | 1.02 |
| alone | 2.0 | S, 1.5 | evaluated | 1.07 | 1.07 | -0.00 |
| alone | 2.0 | S, other sign of the limiter | evaluated | 1.00 | 1.00 | -0.00 |
| alone | 2.0 | ours, M1-055 at 1.0 | evaluated | 1.35 | 1.52 | 0.00 |
| alone | 2.0 | ours, M1-055 at 1.0, limiter | evaluated | 1.26 | 4.46 | 1.56 |
| alone | 2.0 | ours, M1-055 at 1.25 | evaluated | 1.35 | 1.52 | 0.00 |
| alone | 2.0 | ours, M1-055 at 1.25, limiter | evaluated | 1.26 | 4.46 | 1.56 |
| alone | 2.0 | ours, ghost | run | 1.38 | 1.52 | 0.00 |
| alone | 2.0 | ours, ghost, limiter | run | 1.31 | 4.25 | 1.37 |
| alone | 2.0 | ours, v_w | run | 1.35 | 1.52 | 0.00 |
| alone | 2.0 | ours, v_w + reset | evaluated | 1.31 | 1.31 | -0.00 |
| alone | 2.0 | ours, v_w + reset, limiter | evaluated | 1.05 | 1.05 | -0.00 |
| alone | 2.0 | ours, v_w, limiter | run | 1.27 | 4.42 | 1.56 |
| in liquid | 0.2 | D | run | 0.17 | 0.18 | 0.02 |
| in liquid | 0.2 | D, no-penetration | run | 0.25 | 0.28 | 0.03 |
| in liquid | 0.2 | S | evaluated | 0.44 | 0.46 | 0.02 |
| in liquid | 0.2 | S without reset | evaluated | 0.44 | 0.49 | 0.00 |
| in liquid | 0.2 | S, 1.5 | evaluated | 0.44 | 0.44 | -0.00 |
| in liquid | 0.2 | S, other sign of the limiter | evaluated | 0.45 | 0.47 | 0.02 |
| in liquid | 0.2 | ours, M1-055 at 1.0 | evaluated | 0.50 | 0.50 | 0.00 |
| in liquid | 0.2 | ours, M1-055 at 1.0, limiter | evaluated | 0.38 | 0.43 | 0.02 |
| in liquid | 0.2 | ours, M1-055 at 1.25 | evaluated | 0.50 | 0.50 | 0.00 |
| in liquid | 0.2 | ours, M1-055 at 1.25, limiter | evaluated | 0.38 | 0.42 | 0.02 |
| in liquid | 0.2 | ours, ghost | run | 0.50 | 0.50 | 0.00 |
| in liquid | 0.2 | ours, ghost, limiter | run | 0.45 | 0.47 | 0.01 |
| in liquid | 0.2 | ours, v_w | run | 0.50 | 0.50 | 0.00 |
| in liquid | 0.2 | ours, v_w + reset | evaluated | 0.50 | 0.50 | 0.00 |
| in liquid | 0.2 | ours, v_w + reset, limiter | evaluated | 0.39 | 0.40 | -0.01 |
| in liquid | 0.2 | ours, v_w, limiter | run | 0.27 | 0.28 | 0.01 |
| in liquid | 1.0 | D | run | -0.30 | -0.12 | 0.17 |
| in liquid | 1.0 | D, no-penetration | run | 0.26 | 1.95 | 0.06 |
| in liquid | 1.0 | S | evaluated | 0.28 | 0.41 | 0.05 |
| in liquid | 1.0 | S without reset | evaluated | 0.28 | 0.41 | 0.01 |
| in liquid | 1.0 | S, 1.5 | evaluated | 0.30 | 0.34 | 0.01 |
| in liquid | 1.0 | S, other sign of the limiter | evaluated | 0.35 | 0.43 | 0.02 |
| in liquid | 1.0 | ours, M1-055 at 1.0 | evaluated | 0.49 | 0.49 | 0.00 |
| in liquid | 1.0 | ours, M1-055 at 1.0, limiter | evaluated | 0.19 | 0.29 | 0.05 |
| in liquid | 1.0 | ours, M1-055 at 1.25 | evaluated | 0.49 | 0.49 | 0.00 |
| in liquid | 1.0 | ours, M1-055 at 1.25, limiter | evaluated | 0.21 | 0.34 | 0.06 |
| in liquid | 1.0 | ours, ghost | run | 0.49 | 0.49 | 0.00 |
| in liquid | 1.0 | ours, ghost, limiter | run | 0.33 | 0.41 | 0.02 |
| in liquid | 1.0 | ours, v_w | run | 0.49 | 0.49 | 0.00 |
| in liquid | 1.0 | ours, v_w + reset | evaluated | 0.49 | 0.49 | 0.00 |
| in liquid | 1.0 | ours, v_w + reset, limiter | evaluated | 0.25 | 0.35 | -0.03 |
| in liquid | 1.0 | ours, v_w, limiter | run | 0.07 | 0.10 | 0.02 |
| in liquid | 2.0 | D | run | -0.46 | -0.16 | 0.25 |
| in liquid | 2.0 | D, no-penetration | run | 0.27 | 2.92 | 0.13 |
| in liquid | 2.0 | S | evaluated | 0.15 | 0.34 | 0.04 |
| in liquid | 2.0 | S without reset | evaluated | 0.15 | 0.33 | 0.01 |
| in liquid | 2.0 | S, 1.5 | evaluated | 0.15 | 0.23 | 0.02 |
| in liquid | 2.0 | S, other sign of the limiter | evaluated | 0.29 | 0.43 | 0.04 |
| in liquid | 2.0 | ours, M1-055 at 1.0 | evaluated | 0.47 | 0.47 | 0.00 |
| in liquid | 2.0 | ours, M1-055 at 1.0, limiter | evaluated | 0.08 | 0.19 | 0.04 |
| in liquid | 2.0 | ours, M1-055 at 1.25 | evaluated | 0.47 | 0.47 | 0.00 |
| in liquid | 2.0 | ours, M1-055 at 1.25, limiter | evaluated | 0.14 | 0.33 | 0.08 |
| in liquid | 2.0 | ours, ghost | run | 0.48 | 0.48 | 0.00 |
| in liquid | 2.0 | ours, ghost, limiter | run | 0.24 | 0.36 | 0.03 |
| in liquid | 2.0 | ours, v_w | run | 0.47 | 0.47 | 0.00 |
| in liquid | 2.0 | ours, v_w + reset | evaluated | 0.47 | 0.48 | 0.00 |
| in liquid | 2.0 | ours, v_w + reset, limiter | evaluated | 0.15 | 0.30 | -0.03 |
| in liquid | 2.0 | ours, v_w, limiter | run | -0.03 | -0.00 | 0.02 |
