# M1-120 — `exact_wall_map` `start_angle_rad` Pose Rotation Fix, Regression Tests & FZG 2.0 mm Shakedown

> [!IMPORTANT]
> **Solver fix verdict: PASS (RED -> GREEN verified across host, 6 GPU suites, and live FZG 2.0 mm runs).**
>
> **Physics finding for M1-036 follow-up:** With involute teeth properly aligned (`acceptance.pass = true`, `0` particles deep inside bodies, `wall_map_guard` `ever_put_back_share < 0.08%`), real non-colliding gear-mesh squeeze jets still exceed `0.1 c0 = 1.0 * v_tip1` during the spin-up ramp (`OP-03`: `3.132 > 2.333 m/s` at step `759–800`; `OP-10`: `17.003 > 11.811 m/s` at step `2171–2200`). Unmodified `build_case.py` (`c0 = 10 * v_tip1`) therefore needs `c0` headroom in a separate M1-036 decision/lane before Stage 1 / Stage 2 re-runs.

- **Authorship:** LLM-built (R26/A119), not expert-reviewed.
- **Code revision (solver fix):** `684b375` (branched from `a114bb510db0d9842766591ca64a901f6d4d88e3`; round base `7030c945a9627d6b35ba60d44467d86b9af45413`).
- **Device (via `gq` on RTX A2000 12GB, GPU 2, PCI `00000000:06:1B.0`):**
  - `op03_2mm` shakedown (`gq` lease `fabd01bc69`): `210 -> 1897 MHz`, `44 -> 52 °C`.
  - `op10_2mm` shakedown (`gq` lease `fabd01bc69`): `1897 -> 1912 MHz`, `51 -> 55 °C`.
  - Pre-abort 3-leg diagnostics & slices (`gq` lease `ede2ca3dd4`): `CUDA_VISIBLE_DEVICES=2`, `NVIDIA RTX A2000 12GB`, `164.0 MiB` peak VRAM.
- **Machine-readable record:** [result.json](result.json).
- **Raw outputs (outside git):** `/work/particlesimulation-data/validation/runs/M1-120/`.

---

## 1. Implementation Summary (Zero `.cu` Kernel Edits)

1. `crates/particlesimulation/src/wall_map.rs` (+ `wall_map/tests/half_floats.rs`):
   - Added `pub start_angle_rad: f64` to `WallMap` (default `0.0` in `WallMap::build_for`) and builder helper `WallMap::with_start_angle`.
   - Kept `WallShape::InvoluteGear` and `WallMap::build_for` in the canonical unrotated rest frame (`angle = 0`), preserving exact `2*pi/teeth` tooth symmetry, `y`-reflection, `ReachMap`, `half_floats`, and `anchor`.
2. `crates/particlesimulation/src/kinematics.rs`:
   - Kept `RotatingBody::rotation_matrix(&self, t)` untouched so wall-particle runs remain 100% bit-identical.
   - Added `RotatingBody::rotation_matrix_with_start_angle(&self, t, start_angle_rad)` (production caller: `wcsph::Solver::map_pose_at`), fast-pathing `start_angle_rad == 0.0` bit-for-bit to `self.rotation_matrix(t)` and otherwise composing `R_total = self.rotation_matrix(t) * R_z(start_angle_rad)`.
3. `crates/particlesimulation/src/scene.rs`:
   - Added `SceneCase::build_wall_maps(&self, h_m)` (production caller: `scene::build_solver`), propagating `self.bodies[m.group - 1].start_angle_rad` onto each body map (`group >= 1`) while leaving housing (`group == 0`) at `0.0`.
4. `crates/particlesimulation/src/wcsph.rs`:
   - Updated `Solver::map_pose(&self, map: &WallMap)` and `Solver::map_pose_at(&self, map: &WallMap, t: f64)` and all 7 call sites (`build_body_f32`, `build_guard_body_f64`, `launch_map_rates`, `launch_map_guard`, `launch_map_sums`, `launch_map_surface_sums`, `launch_project_shift`) to pass `map` and apply `rotation_matrix_with_start_angle`.

---

## 2. RED -> GREEN Regression Evidence

### Intended Failing Test (RED — before fix, `gq` lease `c3095f4b2c`, GPU 2)
- Command: `cargo test --features gpu --test gpu_wall_map_start_angle -- --nocapture`
- Result: **FAILED (exit 101)** on `fzg_cpt_2mm_exact_wall_map_start_angle_classic_and_fast`:
  - `[classic] pass=false, acceptance.pass=false, deep_inside=22, outside=0, guard_uses=(pinion=0, wheel=36146)`

### Post-Fix Verification (GREEN — after fix)
- **Host unit & integration tests:** `cargo test --workspace` (`gq` lease `3c9217683c`) — **PASS (exit 0)**, including new host unit tests `kinematics::tests::rotation_matrix_with_start_angle_matches_rz_composition_and_fast_path` and `scene::tests::fzg_cpt_scene_wall_shapes_and_build_maps` (verifying `maps[0].start_angle_rad == 0.0`, `maps[1].start_angle_rad == 0.0`, `maps[2].start_angle_rad == PI / 24.0`).
- **Licence gate:** `cargo deny --locked check licenses` — **PASS (exit 0, `licenses ok`)**.
- **Targeted GPU suites on RTX A2000 (`gq` leases `54043902c7` & `dd98b0e3fb`):**
  - `gpu_elementwise_fusions`: **5/5 PASS**
  - `gpu_listless_slim`: **6/6 PASS**
  - `gpu_wall_map`: **12/12 PASS**
  - `gpu_wall_map_fast`: **7/7 PASS**
  - `gpu_wall_map_half`: **8/8 PASS**
  - `gpu_wall_map_start_angle`: **4/4 PASS**:
    - `fzg_cpt_2mm_exact_wall_map_start_angle_classic_and_fast`:
      - `[classic] pass=true, acceptance.pass=true, deep_inside=0, outside=0, guard_uses=(pinion=0, wheel=0)`
      - `[cuda-floor-030] pass=true, acceptance.pass=true, deep_inside=0, outside=0, guard_uses=(pinion=0, wheel=0)`
    - `single_involute_gear_tooth_pitch_periodicity`: `guard=(0:0, 2pi/z:0)`, torque delta `0.13%` (`-1.6559e-2` vs `-1.6582e-2 N m`), `max_u` delta `1.06%` (`0.5684` vs `0.5624 m/s`), `deep_inside=0`.
    - `stationary_rotated_gear_has_zero_penetration_and_near_zero_guard`: `pass=true, deep_inside=0, gear_guard_uses=0`.
    - `resumed_rotated_gear_pair_matches_uninterrupted_bit_identically`: **exact `final_state_fnv1a64` and `wall_map_guard.totals` match** between uninterrupted and mid-run resumed rotated gear pair.

---

## 3. Live FZG 2.0 mm Shakedown on RTX A2000 (`--profile cuda-floor-030`)

Both unmodified `build_case.py` cases (`op03_2mm.json` to `1.0 s`, `op10_2mm.json` to `0.5 s`) ran past the old pre-fix tooth-collision failure and hit the `0.1 c0 = v_tip1` speed guard later in the `0.05 s` spin-up ramp due to **real, non-colliding meshing-zone squeeze jets**. Pre-abort 3-leg resumable diagnostics (`leg1`, `leg2`, `record`) were captured just before each abort and analysed with frozen `validation/runs/M1-036/analyse.py --render-slices`.

| Case | Full-run status | Abort step / time (s) | Abort `max \|u\|` vs `0.1 c0` (m/s) | Pre-abort 3-leg end (step / t) | Pre-abort `acceptance.pass` / deep inside / housing inside | Pre-abort `wall_map_guard` (`housing / pinion / wheel`, `ever_put_back_share`) | Pre-abort `GPU-h/s` & VRAM |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `op03_2mm` | `aborted_speed_guard` | step `759` (`0.03636 s`), checked at `800` (`0.03833 s`) | `3.132` > `2.333` (`1.34x v_tip1`) | step `756` (`0.03622 s`) | **`true` / `0` / `0`** | `0 / 868 / 1,101` (`0.057%` ever put back, `guard_healthy=true`) | `0.01466 GPU-h/s`, `164.0 MiB` |
| `op10_2mm` | `aborted_speed_guard` | step `2171` (`0.02055 s`), checked at `2200` (`0.02083 s`) | `17.003` > `11.811` (`1.44x v_tip1`) | step `2156` (`0.02041 s`) | **`true` / `0` / `0`** | `0 / 2,183 / 3,908` (`0.080%` ever put back, `guard_healthy=true`) | `0.07887 GPU-h/s`, `164.0 MiB` |

### Squeeze-Jet Particle Diagnostics (Pre-Abort State)
- **`op03_2mm` (step `756`, `t = 0.03622 s`):**
  - First exceeding particle `48670` is at `(x, y, z) = (122.55, 70.06, 29.85) mm` with `v = (+0.832, +2.121, +0.269) m/s` (`|u| = 2.2941 m/s`).
  - Its mid-plane mirror twin `45690` is at `(122.55, 70.06, 26.15) mm` with `v = (+0.832, +2.121, -0.268) m/s` (`|u| = 2.2944 m/s`).
  - Both sit right at the pitch-point meshing pocket (`x_pitch = 120.85 mm`, `z_c = 28.0 mm ± 1.85 mm`), being squeezed cleanly upward (`+y`) out of the converging involute teeth.
  - Compared to pre-fix `PR #393` (`op03_2mm_pre667`: `acceptance.pass = false`, `224` deep inside bodies, `58,903` wheel guard uses), post-fix wheel guard uses dropped **53x** (to `1,101`, symmetric with pinion `868`) and deep penetration dropped to **`0`**.
- **`op10_2mm` (step `2156`, `t = 0.02041 s`):**
  - First exceeding particle `45689` is at `(116.35, 80.19, 24.64) mm` with `v = (+0.420, +6.944, -3.805) m/s` (`|u| = 7.929 m/s`, accelerating past `11.811 m/s` at step `2160–2171`), and fastest pre-abort particle `48593` is at `(117.49, 81.27, 36.00) mm` with `v = (+0.757, +6.701, +4.689) m/s` (`|u| = 8.213 m/s`) — symmetric upward + axial (`±z`) squeeze ejection out of the meshing zone.
- **Frozen `analyse.py` health checks (pre-abort):** 8/9 health checks pass (`acceptance_pass`, `deep_inside_zero`, `finite`, `guard_healthy`, `housing_inside_zero`, `ledger_or_mass_ok`, `runaways_le_1pct`, `vram_le_12gb`); only `steady_samples_ge_10` is `false` because the run did not reach the steady window (`[0.4, 1.0] s` / `[0.2, 0.5] s`) under `c0 = 10 * v_tip1`.

---

## 4. Pre-Abort 2D XY/XZ Particle Slices

In both 6-panel slices below, submerged oil cleanly occupies every wheel tooth space with **zero** oil inside the drawn wheel teeth (confirming exact `start_angle_rad = pi/24` alignment), and a clean physical squeeze jet emerges upward/axially from the meshing pocket.

![OP-03 2.0 mm pre-abort 2D XY/XZ oil distribution slices](op03_2mm_slices.png)

![OP-10 2.0 mm pre-abort 2D XY/XZ oil distribution slices](op10_2mm_slices.png)

---

## 5. Raw Output SHA-256 Manifest

All raw outputs live outside git under `/work/particlesimulation-data/validation/runs/M1-120/`:

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `cases/op03_2mm.json` | 3,128 | `785b3ed5d6905cb7e9f9bc06aab4f624866f3a948294089b15cff6189a8b7e2d` |
| `cases/op10_2mm.json` | 3,129 | `d96fafe1380495e1bc6f7a19e37b3ace3f74a0f9217c2b5e7f64d0097942fc28` |
| `op03_2mm/pre_abort/analysis.json` | 1,758 | `a72bd6519d2ba03679b5d0ceda416a721b3659f942d1e3521f86399c8baf0d81` |
| `op03_2mm/pre_abort/leg1.json` | 21,685 | `528ad4203a49fc8e1a72b9f55328f8925b1e74214f3dc7f8d3e35684a78e89b6` |
| `op03_2mm/pre_abort/leg1.state_0000000249.bin` | 6,221,480 | `4b10bea72ce8a26d7c1561c1c962e31a63037b1e0898ceb2be3d1a2a61ad0b38` |
| `op03_2mm/pre_abort/leg2.json` | 23,980 | `296c8e00890cef0ab7863267e97c025527489fa59c877c369d87fd6749225a92` |
| `op03_2mm/pre_abort/leg2.state_0000000500.bin` | 6,222,173 | `d54744b2e6af82667553f84ec98d1a4b9d58d4bd84868c98c6c452ee23d4af24` |
| `op03_2mm/pre_abort/record.json` | 25,957 | `0d362c8cd75bfe0866e0f2ce1f5a74674c38fab5d1f054898f3efa69d837eea6` |
| `op03_2mm/pre_abort/record.state_0000000755.bin` | 6,222,869 | `5052ec5f28bbefad142d7ccfab401d968901d7c67699d6a4a025f539e3efab52` |
| `op03_2mm/pre_abort/slices.png` | 767,157 | `aee59da7d7d43300a8b5a5c8814a0e310376e6d3545ba83a3032e318a0787ff1` |
| `op03_2mm/pre_abort/state_000.bin` | 2,560,336 | `86507e086387ea4cf4c643e30231c38ee175da0bb4f7c7229d3a4d0a1cd7c971` |
| `op03_2mm/pre_abort/state_001.bin` | 2,560,336 | `5db71679cd80969c90ae6cce460cffc5c89daf6402088ae4115825c87b2e7b7d` |
| `op03_2mm/pre_abort/state_002.bin` | 2,560,336 | `82ebffb60e7424c0ac059488018f1a8e41b43e73a13e544a27621773e976e763` |
| `op10_2mm/pre_abort/analysis.json` | 1,766 | `fd2dc6fecae569eab1f38fd26e0a51b9267d27520fff90d54cfad4f173d86eaf` |
| `op10_2mm/pre_abort/leg1.json` | 24,379 | `3423724bed7e004f9ebbfcd70d58ef453df2362e73ad2026661505e5ab4b398d` |
| `op10_2mm/pre_abort/leg1.state_0000000719.bin` | 6,221,985 | `c9496e1e898dc80929219afa65662109be1b3d38a9f0f3ebcf03ee61073cfea8` |
| `op10_2mm/pre_abort/leg2.json` | 30,734 | `4a7b82ed7fcf4019f206f99145fb98ed83ff65fab3dce6ba07194f6999c3e1c9` |
| `op10_2mm/pre_abort/leg2.state_0000001440.bin` | 6,223,422 | `906e14b5a64013e391a7332c93934cc37de55835da4d4aae6cf9d079bc2ce352` |
| `op10_2mm/pre_abort/record.json` | 35,345 | `dbc3ed281f5c37604d9706463f0db11dba48e6f0015aacf6068cbc0c2859df8f` |
| `op10_2mm/pre_abort/record.state_0000002155.bin` | 6,224,623 | `1de887785413b71f175c5b9b5e91ab364d158b0b7baac8fb4589f281eb1d3b05` |
| `op10_2mm/pre_abort/slices.png` | 797,764 | `01777621a2382644a1a0f9526a021e166e9f6aa025cb27419ff7ed8bf316514b` |
| `op10_2mm/pre_abort/state_000.bin` | 2,560,336 | `6728974126b7fa3f64d832bece88688db797f12d42984bfb9334608f4712e214` |
| `op10_2mm/pre_abort/state_001.bin` | 2,560,336 | `5601ea21fecf11d25ba2094d0684ad9b024697b322e4f53759df856a5c094c7f` |
| `op10_2mm/pre_abort/state_002.bin` | 2,560,336 | `fada3e9fec793cdcf3bbefd736b95dda3907d41912046006d4a48c8ed3bc444d` |
| `pre_abort_diag.json` | 23,208 | `4fb74d17635484299b10913911d5e3634af060c089c78b1c09a79a5fde7e0f17` |
| `shakedown_raw.json` | 1,826 | `ac7c50d00cbe2cd7c2d8a71a2aaa951909f9c1712e5bb045e15a3f44131bbaa0` |
