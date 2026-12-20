#!/usr/bin/env python3
"""Case files of the small set: the groups `files` (M1-118, build step 2), `film` (step 3), `known` (step 4) and `jet_fall` (step 5). LLM-built (R26/A58
to R26/A62), not expert-reviewed.

usage: make_file_cases.py OUT_DIR

Only geometry, liquid and run controls stand here. run.py writes every option of the locked scheme into each file afterwards, and then the
options a case has of its own (cases.json). The two tank cases, drain_n10 and emitter_n10, stay as they are: the program refuses the locked scheme
there. Why each case is in the set: CASES.md."""
import json, pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[3]
OIL = {"density_kg_m3": 885.0, "viscosity_pa_s": 0.103545}                                   # the oil of the splash cases


def made_by(script, name):
    """One case file of a committed script."""
    with tempfile.TemporaryDirectory() as t:
        subprocess.run([sys.executable, str(ROOT / script), t], check=True, stdout=subprocess.DEVNULL)
        return json.loads((pathlib.Path(t) / f"{name}.json").read_text())


def tank_h40():
    """The committed tank, unchanged."""
    return json.loads((ROOT / "cases/hydrostatic/tank_h40.json").read_text())


def couette_050():
    """The 0.5 mm case of M1-061 (5 mm long), unchanged; run.py sets the two options the wall map asks for."""
    return made_by("validation/runs/M1-061/cases.py", "couette_050.case")


def rest_edges_4mm():
    """rest_4mm with a box held under the oil. Length and width are those of the collector tank of the splash case (80 x 64 mm); the height is cut
    to 24 mm and the place is x 92-172, y 16-40, z 20-84 mm, so that
    - all 8 corners and 12 edges are wet: oil below (16 mm), above (36 mm, level 76 mm) and at both ends (20 mm), each more than the reach of
      the sums (12 mm);
    - it stands inside the region in which the pressure scatter is read (x 12-250, y 8-52 mm). At the place of the tank in the splash case
      (x 264-344 mm) the scatter would not see it.
    Every face lies on a plane between two layers of particles, so none starts inside (tested)."""
    case = made_by("validation/runs/M1-108/make_cases.py", "still_4mm_rel010_20")
    case["scene"]["bodies"].append({"label": "edge_box", "shape": {"box": {"centre_m": [0.132, 0.028, 0.052], "size_m": [0.080, 0.024, 0.064]}}})
    return case


def blob_flight():
    """A block of oil, 200 x 100 mm, thrown level at 2 m/s in an empty tank of 1.0 x 0.8 m, for 0.3 s.
    It touches no wall (tested): its front goes from x = 0.30 to 0.30 + 2 x 0.3 = 0.90 m, its underside from y = 0.60 down to
    0.60 - 9.81 x 0.3^2 / 2 = 0.159 m; left side and top move away from their walls. The smallest gap is 100 mm, a wall reaches 15 mm far.
    Sound speed 50 m/s: the program asks for ten times 2 + 1.5 sqrt(2 g H) = 4.1 m/s, and the block ends at 3.6 m/s.
    All particles every 15 ms, 21 times (4.7 MB), so that all ten layers are judged; the frames of the program hold only the particles that are in the
    first layer at the time."""
    return {"dam_break": {"tank_size_m": [1.0, 0.8], "column_m": [0.2, 0.1], "column_origin_m": [0.1, 0.6], "initial_velocity_m_s": [2.0, 0.0],
            "spacing_m": 0.005, "slab_layers": 10, "density_kg_m3": OIL["density_kg_m3"], "sound_speed_m_s": 50.0,
            "probes": [{"name": "floor", "x_m": 0.5, "y_m": 0.0}],                           # the program wants one; it stays dry
            "front_band_m": 0.01, "probe_interval_steps": 100, "state_times_s": [round(0.015 * k, 3) for k in range(21)], "max_particles": 100000,
            "wcsph": {"viscosity_pa_s": OIL["viscosity_pa_s"], "gravity_m_s2": 9.81, "damping_time_s": 0.0, "end_time_s": 0.3, "hydrostatic_init": False,
                      "max_neighbours": 256, "guard_interval_steps": 50}}}


def two_rollers():
    """Two equal cylinders turning against each other in a full box. The case is its own mirror image about x = 80 mm (tested on the particles).
    Full speed from 0.05 s on, the torque is read from 0.1 s. Sound speed 20 m/s, 14 times the larger of rim speed and free fall."""
    roller = lambda name, x, omega: {"label": name, "shape": {"cylinder": {"centre_m": [x, 0.050, 0.030], "radius_m": 0.020, "length_m": 0.045}}, "omega_rad_s": omega, "ramp_s": 0.05}
    return {"scene": {"housing": {"size_m": [0.160, 0.100, 0.060]}, "bodies": [roller("left", 0.050, 50.0), roller("right", 0.110, -50.0)],
            "fill_height_m": 0.100, "spacing_m": 0.0025, "density_kg_m3": OIL["density_kg_m3"], "sound_speed_m_s": 20.0, "clearance_spacings": 0.49,
            "max_particles": 200000, "sample_every_steps": 50,
            "wcsph": {"end_time_s": 0.3, "viscosity_pa_s": OIL["viscosity_pa_s"], "damping_time_s": 0.0, "guard_interval_steps": 50, "max_neighbours": 256}}}


def film_roll():
    """The committed film case, unchanged (cases/couette)."""
    return json.loads((ROOT / "cases/couette/film_roll.json").read_text())


def film_thin():
    """The same film at 4 mm spacing, unchanged (cases/couette)."""
    return json.loads((ROOT / "cases/couette/film_thin.json").read_text())


def dam_5mm():
    """The nominal 5 mm, 80 m/s draw of M1-021, with two changes:
    - without `wall_pressure_non_negative`. The older scheme switched suction at the walls off with it. SCHEME.json does not name it, so it would stay
      on beside the locked options, and the case would test neither scheme;
    - three pictures: start, first impact (0.45 s) and end."""
    case = json.loads((ROOT / "validation/runs/M1-021/cases/dp5_c80_nom.json").read_text())
    del case["dam_break"]["wcsph"]["wall_pressure_non_negative"]
    case["dam_break"]["frame_times_s"] = [0.0, 0.45, 0.56]
    return case


def drain_n10():
    """The committed case of M1-033, unchanged, with its older scheme and wall particles."""
    return json.loads((ROOT / "validation/runs/M1-033/cases/drain_n10.json").read_text())


def emitter_n10():
    """The same for the emitter check of M1-033."""
    return json.loads((ROOT / "validation/runs/M1-033/cases/emitter_n10.json").read_text())


def jet_032():
    """The short jet of M1-047 (base), with two changes:
    - without `wall_pressure_non_negative`, as in dam_5mm;
    - all particles every 1 ms, 321 times from 0 to 0.32 s. M1-047 read liquid behind the plate at these times; the step is 0.034 ms, so about 29 steps lie
      between two of them. Force and clumps use the 10 ms ones. 0.43 GB."""
    case = json.loads((ROOT / "validation/runs/M1-047/jet/cases/base.json").read_text())
    del case["dam_break"]["wcsph"]["wall_pressure_non_negative"]
    case["dam_break"]["frame_times_s"] = []
    case["dam_break"]["state_times_s"] = [round(0.001 * k, 3) for k in range(321)]
    return case


def fall_4mm():
    """The falling cubes of M1-096 as a case of the release program: the bath is the column, the cubes fall onto it. Places, speeds, offsets and the 401
    state times are those of the stored run (tested in dam_break.rs against its first state). 0.21 GB of states. The pressure probe is one the program
    wants; nothing is judged on it."""
    old = json.loads((ROOT / "validation/runs/M1-096/cases/fall_shift_first_term_two_sided.json").read_text())
    keep = ("end_time_s", "viscosity_pa_s", "damping_time_s", "guard_interval_steps", "max_neighbours")          # the rest of its options is the locked scheme's
    return {"dam_break": {"tank_size_m": old["tank_size_m"], "column_m": [old["tank_size_m"][0], old["bath_depth_m"]], "falling_cubes": {**old["cubes"], "start_jitter_spacings": old["start_jitter_spacings"]},
            **{k: old[k] for k in ("spacing_m", "slab_layers", "density_kg_m3", "sound_speed_m_s")}, "probes": [{"name": "floor", "x_m": 0.15, "y_m": 0.0}], "front_band_m": 0.01, "probe_interval_steps": 100,
            "state_times_s": [round(0.005 * k, 3) for k in range(old["states"] + 1)], "max_particles": 100000, "wcsph": {**{k: old["wcsph"][k] for k in keep}, "hydrostatic_init": False}}}


CASES = (tank_h40, rest_edges_4mm, couette_050, blob_flight, two_rollers, film_roll, film_thin, dam_5mm, drain_n10, emitter_n10, jet_032, fall_4mm)

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    out = pathlib.Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for make in CASES:
        (out / f"{make.__name__}.json").write_text(json.dumps(make(), indent=1) + "\n")
