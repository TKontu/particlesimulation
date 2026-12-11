"""M1-019: copies of the dam-break schemes that reached sensor-1 impact (M1-012/016/017 records), with the
Lobovsky 2014 s.2.5.2 sensing diameter (4.2 mm) on every gauge, end time 0.5 s and no frames. Scheme unchanged."""
import json, pathlib
SCHEMES = ["limiter_delta", "limiter_delta_shift", "limiter_delta_adami_nn", "limiter_delta_shift_adami_nn",
           "limiter_delta_shift_pairnn", "limiter_delta_shift_pairnn_tc0", "limiter_delta_shift_pairnn_tc10k",
           "limiter_delta_shift_pairnn_c80", "limiter_delta_shift_pairnn_tc0_c80", "limiter_delta_shift_adami_nn_tc0"]
root = pathlib.Path(__file__).resolve().parents[3]
out = pathlib.Path(__file__).parent / "cases"
out.mkdir(exist_ok=True)
for s in SCHEMES:
    c = json.loads((root / f"cases/dam_break/lobovsky_h300_{s}.json").read_text())
    d = c["dam_break"]
    for p in d["probes"]:
        p["sensor_diameter_m"] = 0.0042
    d["wcsph"]["end_time_s"] = 0.5
    d["frame_times_s"] = []
    (out / f"lobovsky_h300_{s}_area.json").write_text(json.dumps(c, indent=2) + "\n")
    print(s)
