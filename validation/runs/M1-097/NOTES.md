# M1-097: exact-wall map with guard on the bounded 2 mm splash case (diagnostic)

LLM-built (R26/A27 executor), not expert-reviewed. One run per spacing, nothing tuned. No flow is compared with a measurement. Rules: [RULES.md](RULES.md), committed before any GPU run (`b1e3b46`). Diagnostic check under proposed decision 0022 (not M1-035). Zero changes under `crates/`, `kernels/`, `Cargo.toml`, or `Cargo.lock`.

## Answer

**`exact_wall_map` + `wall_map_guard` (with full shifting, M1-087 settings) does NOT clear the wall blocker on the bounded 2 mm splash case.** Although solid walls stay well inside `0.5 dp` (`0.140 dp` disk, `0.000 dp` housing, `0.298 dp` solid tank walls; the `0.991 dp` tank reading comes from oil passing through the open collector window hole) and the run is 43 % faster with 9x fewer runaways, **the guard fails its backstop limits (2 of 4 missed):**

- **Distinct liquid particles ever put back:** **`1.77 %`** (`6078 / 344 068`; limit `<= 1 %` -> **missed**).
- **Guard growth (last 0.05 s / whole run):** **`1.45x`** (`0.0995 %/step` in `0.25–0.30 s` vs `0.0686 %/step` whole run; limit `<= 1.2x` -> **missed**).
- **Guard uses per step:** `0.0686 %` (`236.2 / step`, `10.39 million` total; limit `<= 0.1 %` -> **met**, but `0.25–0.30 s` is already `0.0995 %`, touching the `0.10 %` ceiling).
- **Guard impulse / total wall impulse:** `0.390 %` (`0.0285 N s / 7.303 N s`; limit `<= 1 %` -> **met**).

seen: [summary.json](summary.json), [raw_sha256.txt](raw_sha256.txt).

![Time history of 2 mm splash: guard uses per step by 50 ms window and wall group, deepest oil in a wall, disk torque, and dipped rim cover against the M1-081 wall-particle baseline](history.png)

## Side-by-side limits (2 mm, 0.30 s)

| measure | limit | M1-081 (wall particles) | M1-097 (`exact_wall_map` + guard) | verdict |
| --- | --- | --- | --- | --- |
| reaches 0.30 s | `0.30 s` | `0.30 s` (`2.11 h`) | `0.30 s` (`1.19 h`, 43 % faster) | **met** |
| excluded runaway oil | `<= 1 %` | `0.0052 %` (18, `0.144 mL`) | `0.00058 %` (2, `0.016 mL`) | **met** (9x fewer; M1-084: `BETTER`) |
| removed / collected oil (M1-084) | report | `0.00448` (`18 / 4022`) | `0.00158` (`2 / 1263`) | reported |
| deepest oil in a wall (RULES `deepest()`) | `<= 0.5 dp` | `1.00 dp` tank, `0.83 dp` disk, `0.18 dp` housing | `0.991 dp` tank*, `0.140 dp` disk, `0.000 dp` housing | **missed*** (see note below) |
| clumps near disk (mean / last from 0.10 s) | `< 5 %` | `0.13 / 0.48 %` | `0.10 / 0.14 %` | **met** |
| torque on disk (mean from 0.10 s) | `>= 0.10 N m` | `0.129 N m` | `0.195 N m` (+52 %) | **met** |
| oil at the window | `>= 1 mL` | `32.2 mL` (4022 particles) | `10.1 mL` (1263 particles, 3.2x less) | **met** |
| dipped rim cover (mean / last, info only) | provisional `50 %` | `44.0 / 41.4 %` | `47.6 / 49.0 %` | reported (improved, still `< 50 %`) |
| bath spread (worst from 0.10 s, info) | `<= 2 %` | `0.82 %` | `1.75 %` | **met** (worse by +0.93 pp) |
| bath false pressure (mean / scatter, info) | `<= 200 / 881 Pa` | `-11.2 / 75.3 Pa` | `+2.1 / 143.0 Pa` | **met** (scatter 1.9x higher) |
| **guard: uses / step** | `<= 0.1 %` | n/a | `0.0686 %` (`236.2 / step`) | **met** |
| **guard: ever put back** | `<= 1 %` | n/a | **`1.77 %`** (`6078` particles, max `17 318` on one) | **missed** |
| **guard: impulse / total wall impulse** | `<= 1 %` | n/a | `0.390 %` (`0.0285 / 7.303 N s`) | **met** |
| **guard: growth (last 0.05 s / whole)** | `<= 1.2x` & `<= 0.1 %` | n/a | **`1.45x`** (`0.0995 %` in `0.25–0.30 s`) | **missed** |

\* **Post-run diagnostic on `in_walls.tank = 0.991 dp`:** M1-064's `deepest()` tests the full collector-tank bounding box without subtracting the open window hole (`y in [0.1584, 0.2534]`, `z in [0.0320, 0.0720]`). Oil entering the window travels up to `1 dp` past `x = 0.264` before reaching the drain plane. Separating those particles across all 61 states shows `0.991 dp` occurs exclusively inside the window opening; outside the window (solid tank walls), deepest oil is **`0.298 dp`** (max 5 particles). On the disk (`0.140 dp`, max 249) and housing (`1.3e-6 dp`, max 1), solid-wall penetration is well below `0.5 dp`.

## What the guard did

- **96.0 % of all guard uses are on the rotating disk** (`9.98M` of `10.39M` uses, `226.8 / step`; collector tank `224k`, `5.1 / step`; housing `187k`, `4.2 / step`). Mean push-back distance is tiny (`0.00029 dp`), confirming continuous low-amplitude re-entry into the smooth rotating disk surface under full shifting and centripetal/rim flow.
- **By 50 ms window (`uses / step` as `%` of 344 068 oil):**
  - `0.00–0.05 s` (ramp): `0.0015 %` (disk `0.0015 %`, housing `0`, tank `0`)
  - `0.05–0.10 s` (ramp): `0.0332 %` (disk `0.0332 %`, housing `0`, tank `0`)
  - `0.10–0.15 s` (full speed): `0.0848 %` (disk `0.0845 %`, housing `0.0003 %`, tank `0`)
  - `0.15–0.20 s` (full speed): `0.0975 %` (disk `0.0941 %`, housing `0.0032 %`, tank `0.0002 %`)
  - `0.20–0.25 s` (full speed): `0.0950 %` (disk `0.0897 %`, housing `0.0026 %`, tank `0.0028 %`)
  - `0.25–0.30 s` (full speed): `0.0995 %` (disk `0.0923 %`, housing `0.0013 %`, tank `0.0059 %`)
- **Why growth missed `1.2x`:** part of the `1.45x` ratio comes from the `0.00–0.10 s` ramp-up lowering the whole-run mean (`0.0686 %`). At full speed (`0.10–0.30 s`), disk guard uses **plateau** around `0.090–0.094 %/step` (near the `0.10 %` ceiling), while collector-tank uses grow steadily as splashed oil reaches it, pushing total uses to `0.0995 %/step` in `0.25–0.30 s`. Even setting ramp-up aside, **`1.77 %` distinct particles ever put back** already fails `<= 1 %` and will keep rising over a multi-second run as fresh bath oil cycles across the disk.
- **Additional impulse ratios (transparency):** guard impulse over bath weight impulse `0.397 %`; guard disk torque impulse over total disk angular impulse `0.843 %`; disk-only net force-vector magnitude ratio `80.8 %` (because radial forces around the disk nearly cancel in `||J_wall,disk|| = 0.029 N s`, whereas `||J_guard,disk|| = 0.023 N s` is one-sided where the rim dips and splashes).

![Cross-section through the disk at 300 ms: M1-097 exact-wall map + guard (left) holds a thicker rim film with fewer runaways than M1-081 wall particles (right)](splash.png)

## 4 mm sanity check (0.15 s)

Completed cleanly (`11 000 / 11 000` steps, `stopped: None`, ledger closed every step, `0` excluded, `121.3 s`, `11.03 ms/step`, `194 MiB` peak GPU memory). Deepest oil in walls: `0.073 dp` disk, `0` tank, `0` housing. Guard: `0.060 %/step`, `0.89 %` ever put back (`371 / 41 510`), `0.98 %` impulse, `2.41x` growth (all `274 700` uses on the disk during ramp-up + first 50 ms of full speed).

## Forecast vs actual

- **Right on:** 4 mm completing cleanly, solid-wall depth `< 0.5 dp`, low clumps (`0.10 %`), torque and window oil met, and the risk that distinct particles ever put back on the rotating disk would exceed `1 %` (`1.77 %`).
- **Surprises:** (1) `deepest()` flagged `0.991 dp` in the collector tank due to oil inside the open window hole; (2) disk torque rose +52 % (`0.195` vs `0.129 N m`) while window oil dropped 3.2x (`10.1` vs `32.2 mL`) and runaways dropped 9x (`2` vs `18`); (3) bath spread worsened from `0.82 %` to `1.75 %`.

## Recommendation for the next step on walls (LLM-built; the planner decides)

**Do not treat `exact_wall_map` + shifting + `wall_map_guard` as having cleared the wall blocker for the combined M1-095 + M1-096 + walls check.** Even in the bounded splash domain, `96 %` of guard work sits on the rotating disk, putting back `1.77 %` of all oil (`> 1 %`) at `0.0995 %/step` by `0.25–0.30 s`. Per proposed decision 0022 item 4, stop pursuing `exact_wall_map` with shifting alone and evaluate **wall-normal inward-velocity damping at the map surface** or **semi-analytic walls** (decision 0017 item 4). Separately, update the splash `deepest()` wall-penetration check to subtract the open collector window hole so window transit is not counted as tank-wall penetration.

## Cost, limits, and raw data

- **Device time:** `1.23 h` on RTX A2000 GPU #4 (`121.3 s` for 4 mm, `4294 s` / `1.19 h` for 2 mm; peak device memory `1122 MiB`, maps `846.5 MiB`).
- **Limits:** one run per spacing, no spread known; 0.30 s only; no comparison with measured flow.
- **Raw outputs (not in git):** 138 files, `682 MB` total (`both_4mm` and `both_2mm`: `record.json`, `frame_0..4.csv`, `state_000..060.bin`, and last two `full.state_*.bin`). Every file and its SHA-256 is listed in [raw_sha256.txt](raw_sha256.txt). See [RAW_OUTPUTS.md](../../RAW_OUTPUTS.md).

## Repeat

```sh
python3 validation/runs/M1-097/make_cases.py CASES_DIR
python3 validation/runs/M1-097/make_watch.py TOOLS_DIR
(cd TOOLS_DIR && cargo build --release)
# under a gq gpu.a2000:2GB lease (GPU #2 or #4):
./validation/runs/M1-097/on_gpu.sh TOOLS_DIR/target/release/m1097-watch run CASES_DIR/both_4mm.json RAW_DIR/both_4mm REVISION
./validation/runs/M1-097/on_gpu.sh TOOLS_DIR/target/release/m1097-watch run CASES_DIR/both_2mm.json RAW_DIR/both_2mm REVISION
python3 validation/runs/M1-097/analyse.py RAW_DIR M1_081_RAW_DIR
```

Running `analyse.py` twice produced byte-identical `summary.json`, `history.png`, `splash.png`, and `raw_sha256.txt`.
