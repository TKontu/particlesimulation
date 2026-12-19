#!/usr/bin/env python3
"""Snapshot of the evidence on the time per step of the M1-035 base runs (R26/A51, LLM-built). Reads only; touches no run and no card.

usage: python3 -I step34_evidence.py RAW_3MM_2MM RAW_1.5MM USAGE.csv OUT.json
USAGE.csv: gq usage --last 72h --csv --step 5m; kept outside git, its SHA-256 is in OUT.json. Two of the runs were still going, and a run keeps only its two newest states, so this is
taken once and committed; step34_analyse.py works on the committed file."""
import csv, datetime, hashlib, json, math, pathlib, struct, subprocess, sys

Q = "index,clocks.sm,clocks.max.sm,clocks.mem,power.draw,power.limit,temperature.gpu,clocks_event_reasons.active,clocks_event_reasons_counters.sw_power_cap,clocks_event_reasons_counters.sw_thermal_slowdown,clocks_event_reasons_counters.hw_thermal_slowdown"


def state(p):
    """Step, time and run time so far from the head of a saved state (saved_state.rs: magic, format, header, first host array)."""
    with open(p, "rb") as f:
        assert f.read(8) == b"PSSTATE\0"
        fmt, n = struct.unpack("<IQ", f.read(12))
        h = json.loads(f.read(n))
        size, count = struct.unpack("<IQ", f.read(12))
        assert (fmt, size, count) == (2, 8, 11), (fmt, size, count)
        fig = struct.unpack("<11d", f.read(88))
    return dict(file=p.name, step=h["step"], time_s=h["time_s"], elapsed_s=fig[6], mtime=p.stat().st_mtime, pci=h["saved_by"]["pci_bus_id"])


def leg(name, first, start_elapsed, steps, frames, end=None, states=(), gpu=None):
    """Points (step, run time). A frame is dated by its file time against the end of the leg, or against a state of a leg still going."""
    pts = [dict(step=first, elapsed_s=start_elapsed, source="end of the leg before" if first else "start")]
    ref = end or states[-1]
    for k, p in frames:
        if p.exists():
            pts.append(dict(step=k, elapsed_s=ref["elapsed_s"] - (ref["mtime"] - p.stat().st_mtime), source=f"file time of {p.parent.name}/{p.name}"))
    for s in states:
        pts.append(dict(step=s["step"], elapsed_s=s["elapsed_s"], source=f"run time in {s['file']}"))
    pts.sort(key=lambda p: p["step"])
    return dict(run=name, gpu=gpu, steps=steps, still_running=end is None, points=pts)


# First second of each leg: unix_time_s of its record, or the grant of its gq lease (a4c7356e12, 6838ee7f58) while it still runs.
STARTS = {("base_3mm", 1): 1797415997, ("base_3mm", 2): 1797422177, ("base_3mm", 3): 1797633847, ("base_2mm", 1): 1797416752, ("base_2mm", 2): 1797439886,
          ("base_2mm", 3): 1797653954, ("base_1.5mm", 1): 1797423695, ("base_1.5mm", 2): 1797445941}


def cards(legs, usage):
    """Load, memory, power and temperature of the card during each leg: the 5-minute rows of gq that lie wholly inside it."""
    out, seen = [], {}
    for l in legs:
        k = seen[l["run"]] = seen.get(l["run"], 0) + 1
        t0, card = STARTS[l["run"], k], {"00000000:06:1b.0": "gpu2", "00000000:09:0d.0": "gpu4"}[l["gpu"]]
        t1 = math.inf if l["still_running"] else t0 + l["points"][-1]["elapsed_s"] - l["points"][0]["elapsed_s"]
        rows = [r for r in usage if r["resource"] == card and float(r["epoch"]) >= t0 + 60 and float(r["epoch"]) + 300 <= t1]
        f = lambda key: [float(r[key]) for r in rows]
        out.append(dict(run=l["run"], leg=k, card=card, rows_5min=len(rows), load_percent_min=min(f("util_avg")), memory_gb=[min(f("mem_avg_gb")), max(f("mem_max_gb"))],
                        power_w=[min(f("power_avg_w")), max(f("power_avg_w"))], core_c_max=max(f("temp_max")), hotspot_c_max=max(f("hotspot_max")), memory_c_max=max(f("vram_temp_max"))))
    return out


def main(a, b, usage, out):
    rec = lambda p: json.loads(p.read_text())
    legs, recs = [], {}

    def done(name, label, record, frames, first, start):
        r = rec(record)
        s = r["scene"]
        n = s["steps_done"]
        end = dict(elapsed_s=s["performance"]["elapsed_s"], mtime=(frames / "frame_4.csv").stat().st_mtime)
        legs.append(leg(name, first, start, n, [(q * n // 4, frames / f"frame_{q}.csv") for q in (1, 2, 3, 4) if q * n // 4 > first], end, gpu=r["device"]["pci_bus_id"]))
        g = s["wall_map_guard"]
        recs[label] = dict(run=name, steps_done=n, particles=r["particle_count"], dt_s=s["dt_s"], peak_device_memory_mib=s["performance"]["peak_device_memory_mib"],
                           neighbour_pool=s["performance"]["neighbour_pool"], wall_map_bytes=s["wall_map"]["bytes"], wall_map_nodes=[m["nodes"] for m in s["wall_map"]["maps"]],
                           guard_uses_per_step=g["uses_per_step"], saved_states={k: v for k, v in (s.get("saved_states") or {}).items() if k != "note"},
                           collected=s["circulation"]["series"][-1][1])
        return n, s["performance"]["elapsed_s"]

    n, e = done("base_3mm", "3mm to 0.3 s", a / "look_base_3mm.json", a / "look_base_3mm", 0, 0.0)
    n, e = done("base_3mm", "3mm to 3 s", a / "base_3mm.json", a / "step2_base_3mm", n, e)
    done("base_3mm", "3mm to 5 s", a / "ext5/base_3mm.json", a / "ext5/frames_base_3mm", n, e)
    n, e = done("base_2mm", "2mm to 0.3 s", a / "look_base_2mm.json", a / "look_base_2mm", 0, 0.0)
    n, e = done("base_2mm", "2mm to 3 s", a / "base_2mm.json", a / "step2_base_2mm", n, e)
    st = sorted(map(state, (a / "ext5").glob("base_2mm.state_*.bin")), key=lambda s: s["step"])
    N = 733334
    legs.append(leg("base_2mm", n, e, N, [(q * N // 4, a / f"ext5/frames_base_2mm/frame_{q}.csv") for q in (3,)], states=st, gpu=st[-1]["pci"]))
    n, e = done("base_1.5mm", "1.5mm to 0.3 s", b / "look_base_1.5mm.json", b / "look_base_1.5mm", 0, 0.0)
    st = sorted(map(state, b.glob("base_1.5mm.state_*.bin")), key=lambda s: s["step"])
    N = 586670
    legs.append(leg("base_1.5mm", n, e, N, [(q * N // 4, b / f"step2_base_1.5mm/frame_{q}.csv") for q in (1, 2, 3)], states=st, gpu=st[-1]["pci"]))
    raw = usage.read_bytes()
    rows = list(csv.DictReader(raw.decode().splitlines()))
    smi = [dict(zip(Q.split(","), [x.strip() for x in line.split(",")])) for line in
           subprocess.run(["nvidia-smi", "-i", "2,4", f"--query-gpu={Q}", "--format=csv,noheader"], check=True, capture_output=True, text=True).stdout.strip().splitlines()]
    out.write_text(json.dumps(dict(note="LLM-built snapshot by step34_evidence.py; run time = scene.performance.elapsed_s, which goes on across a resume",
                                   taken_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), legs=legs, records=recs, nvidia_smi=smi,
                                   usage_csv=dict(file=usage.name, sha256=hashlib.sha256(raw).hexdigest()), cards=cards(legs, rows)), indent=1) + "\n")


if __name__ == "__main__":
    main(*map(pathlib.Path, sys.argv[1:5]))
