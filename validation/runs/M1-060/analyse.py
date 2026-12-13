#!/usr/bin/env python3
"""Verdicts and tables of M1-060 by RULES.md. LLM-built (R25/A37). Checks, limits and scores come from scheme_change/compare.py.

Usage: analyse.py --collect RAW   raw folders of run.py and replay.py -> sets/ (records unchanged), identity.json, cost.json, stops.json
       analyse.py                 these files -> summary.json, tables.md; no device
       analyse.py --check         made-up records with known answers
"""
import csv, gzip, importlib.util, io, json, math, re, shutil, statistics, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent
sys.path[:0] = [str(RUNS / "M1-054"), str(HERE.parents[1] / "metrics/scheme_change")]
import compare as cmp
# The runs used the 160 mL/s case as it was then, at 15 m/s; M1-061 has since raised the bundled one to 18 m/s.
cmp.REGRESSIONS["tank_flood"] = "validation/runs/M1-060/tank_flood_15ms.json"
_spec = importlib.util.spec_from_file_location("m1054_analyse", RUNS / "M1-054/analyse.py")
m54 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m54)

NEW = "density_rate_from_new_velocity"
SETS = ("L_old", "L_new", "LDSNF_old", "LDSNF_new")
BESIDES = re.compile(r"revision|wall_time|elapsed|performance|memory|_bytes|case_fnv1a64|case_path|unix_time_s")  # time, memory, revision; the case file itself holds the new field


def flat(x, at=""):
    if isinstance(x, dict):
        return {k: v for n, y in x.items() for k, v in flat(y, f"{at}.{n}").items()}
    if isinstance(x, list):
        return {k: v for n, y in enumerate(x) for k, v in flat(y, f"{at}[{n}]").items()}
    return {at: x}


def same_record(a, b):
    """Fields compared, and those that differ without being named in RULES.md."""
    a, b = flat(json.loads(Path(a).read_text())), flat(json.loads(Path(b).read_text()))
    d = {k for k in a.keys() | b.keys() if a.get(k, "absent") != b.get(k, "absent")}
    d -= {k for k in d if BESIDES.search(k) or k.endswith(NEW) and k not in a and b[k] is False}
    return {"fields": len(a), "differ": sorted(d)}


def collect(raw):
    for s in sorted((raw / "sets").glob("*/setting.json")):
        d = HERE / "sets" / s.parent.name
        d.mkdir(parents=True, exist_ok=True)
        m = json.loads(s.read_text())
        for r in m["runs"]:
            if (s.parent / r["record"]).is_file():
                shutil.copyfile(s.parent / r["record"], d / r["record"])
            if "history" in r:
                h = s.parent / r["history"]
                r["history"] += ".gz"
                if h.is_file():
                    rows = csv.reader(open(h))
                    head = next(rows)
                    at = [head.index(c) for c in m54.COLUMNS]
                    text = io.StringIO()
                    w = csv.writer(text, lineterminator="\n")
                    w.writerow(m54.COLUMNS)
                    w.writerows([row[i] for i in at] for row in rows if len(row) == len(head))
                    (d / r["history"]).write_bytes(gzip.compress(text.getvalue().encode(), 9, mtime=0))
        (d / "setting.json").write_text(json.dumps(m, indent=1) + "\n")
    ident = {}
    for f in sorted((raw / "identity/before").glob("*/*.json")):
        if not f.name.endswith(".case.json") and f.name != "setting.json":
            ident[f"{f.parent.name}/{f.stem}"] = {**same_record(f, raw / "identity/after" / f.parent.name / f.name), "stopped": json.loads(f.read_text()).get("stopped", False)}
    (HERE / "identity.json").write_text(json.dumps(ident, indent=1) + "\n")
    cost = {}
    for f in sorted((raw / "cost").glob("*/*.json")):
        r = json.loads(f.read_text())
        b = r.get(cmp.BLOCK.get(r.get("stage")))
        if b:
            p = b["performance"]
            cost.setdefault(f.stem, {}).setdefault(f.parent.name.split("_")[0], []).append({"steps": b["steps"], "ms_per_step": 1e3 * b["wall_time_s"] / b["steps"], "rates_ms_per_step": p["stages"]["rates"]["mean_ms_per_step"], "peak_bytes": b["device_memory"]["peak_used_bytes"]})
    (HERE / "cost.json").write_text(json.dumps(cost, indent=1) + "\n")
    stops = {}
    for f in sorted(raw.glob("replay/*/stop.json")):
        r = json.loads(f.read_text())
        x = {k: r.get(k) for k in ("reason", "steps", "t_s", "dt_s", "first_slot", "first_step", "first_id", "emitted_layer")}
        if r.get("track"):
            x["last_state_before_stop"] = {q: r["track"][-1][q] for q in ("pos_m", "vel_m_s", "p_pa", "rho", "volume_sum", "fluid_neighbours", "wall_neighbours", "nearest_fluid_over_dp", "wall_distance_m", "below_emitter_m")}
            x["largest_pressure_of_particle_pa"] = max(abs(q["p_pa"]) for q in r["track"])
        x["layers_emitted"] = None
        steps = f.parent / "steps.csv"
        if steps.is_file():
            x["layers_emitted"] = int(list(csv.DictReader(open(steps)))[-1]["emitted_layers"])
        stops[f.parent.name] = x
    (HERE / "stops.json").write_text(json.dumps(stops, indent=1) + "\n")


def order_ok(path):
    """Every record must show the update order its set states."""
    m = json.loads(path.read_text())
    bad = []
    for r in m["runs"]:
        f = path.parent / r["record"]
        if f.is_file() and cmp.effective(json.loads(f.read_text()))["wcsph"].get(NEW) is not m["new_order"]:
            bad.append(r["run"])
    return bad


def free_fall(s, flow):
    """RULES.md: straight down in the falling jet, speed within 1 % of free fall from the emitter."""
    c = json.loads((cmp.ROOT / cmp.REGRESSIONS[flow]).read_text())["tank_drain"]
    e = c["emitters"][0]
    at = s["last_state_before_stop"]
    v0 = e["flow_m3_s"] / (4 * e["half_extents_m"][0] * e["half_extents_m"][1])
    want = math.sqrt(v0**2 + 2 * 9.81 * at["below_emitter_m"])
    u = at["vel_m_s"]
    speed = math.sqrt(sum(x * x for x in u))
    return {"speed_m_s": speed, "free_fall_m_s": want, "sideways_m_s": math.hypot(u[0], u[1]), "is_free_fall": abs(speed / want - 1) <= 0.01 and math.hypot(u[0], u[1]) <= 0.01 * speed}


def cause(old, new, place, flow):
    """RULES.md, "Is the update order the cause?", for one tank run; old/new: entries of "stopped" or None."""
    if old is None:
        return "the old order does not stop"
    if new is None:
        return "yes"
    if not place or not place.get("last_state_before_stop"):
        return "cannot be told"
    c = json.loads((cmp.ROOT / cmp.REGRESSIONS[flow]).read_text())["tank_drain"]
    n = round(4 * c["emitters"][0]["half_extents_m"][0] * c["emitters"][0]["half_extents_m"][1] / c["spacing_m"] ** 2)
    first_layers = place["last_state_before_stop"]["below_emitter_m"] <= 3 * c["spacing_m"] and n > 0
    if new["first_step"] > old["first_step"] and not first_layers:
        return "yes for that stop, another one follows"
    if first_layers and abs(new["first_step"] / old["first_step"] - 1) <= 0.1:
        return "no"
    return "cannot be told"


def evaluate(base):
    out = {"basis": "LLM-built (M1-060); rules: RULES.md; limits: validation/metrics/scheme_change/README.md", "sets": {}, "old_side_against_M1-054": {}, "cause": {}}
    load = lambda n: json.loads((base / n).read_text()) if (base / n).is_file() else {}
    stops, cost, ident = load("stops.json"), load("cost.json"), load("identity.json")
    for n in SETS:
        p = base / "sets" / n / "setting.json"
        s = out["sets"][n] = m54.checks(p)
        if p.is_file() and (bad := order_ok(p)):
            s.update(answer="cannot be told", refused=bad)
    for s in ("L", "LDSNF"):
        for r in cmp.REGRESSIONS:
            a, b = RUNS / "M1-054/sets" / s / f"{r}.json", base / "sets" / f"{s}_old" / f"{r}.json"
            out["old_side_against_M1-054"][f"{s}/{r}"] = same_record(a, b) if b.is_file() else {"fields": 0, "differ": ["missing"]}
        for flow in ("tank_q55", "tank_flood"):
            find = lambda o: next((x for x in out["sets"][f"{s}_{o}"]["stopped"] if x["run"] == flow), None)
            new, place = find("new"), stops.get(f"{s}_new_{flow}")
            x = out["cause"][f"{s}/{flow}"] = {"answer": cause(find("old"), new, place, flow), "old_first_step": (find("old") or {}).get("first_step"), "new_first_step": (new or {}).get("first_step")}
            if new and place:
                x["replay_same"] = place["first_step"] == new["first_step"] and place["first_slot"] == new["first_particle"]
                x["place"] = place.get("last_state_before_stop")
                x["emitted_layer"] = place["emitted_layer"]
                if x["place"]:
                    x["free_fall"] = free_fall(place, flow)
    d = out["old_side_against_M1-054"]
    out["M1-054_records_reusable"] = all(not x["differ"] for x in d.values())
    out["identity_short_runs"] = {"runs": len(ident), "stopped": sum(x["stopped"] for x in ident.values()), "fields": sum(x["fields"] for x in ident.values()), "differ": {k: x["differ"] for k, x in ident.items() if x["differ"]}}
    out["cost_short_runs"] = {k: {o: {q: {"median": statistics.median(x[q] for x in v), "min": min(x[q] for x in v), "max": max(x[q] for x in v)} for q in ("ms_per_step", "rates_ms_per_step", "peak_bytes")} for o, v in c.items()} for k, c in cost.items()}
    for k, c in out["cost_short_runs"].items():
        c["new_over_old"] = {q: c["new"][q]["median"] / c["old"][q]["median"] for q in ("ms_per_step", "rates_ms_per_step", "peak_bytes")}
    p = base / "sets/LD_new/setting.json"
    if p.is_file():
        c = RUNS / "M1-032/step1/sets"
        o = cmp.compare(c / "C/setting.json", p)
        out["dam_break"] = {"today": cmp.compare(c / "A/setting.json", p)["dam_break"]["before"], "LD_old": o["dam_break"]["before"], "LD_new": o["dam_break"]["after"], "wrong_order": order_ok(p),
                            "runs": {n: {"state": e["state"], "reason": e["reason"], "cost": e.get("cost")} for n, e in cmp.load(p)[1].items()}}
        out["dam_break_reached"] = {}
        for k, q in (("old", c / "C/setting.json"), ("new", p)):
            first = lambda e: re.search(r"first exceeding particle \d+ at step (\d+)", e["reason"] or "")
            out["dam_break_reached"][k] = [{"run": n, "steps": int(first(e)[1]) if first(e) else e["cost"]["steps"], "planned_steps": 56321} for n, e in cmp.load(q)[1].items() if n.startswith("dam_break")]
    return cmp.dam.m26.rounded(json.loads(json.dumps(out)))


def tables(o):
    num = cmp.num
    mark = lambda v: num(v["value"]) if v["verdict"] == "pass" else f"**{v['verdict']}**" if v["value"] is None else f"**{num(v['value'])}, {v['verdict']}**"
    L = ["# M1-060: tables", "", "LLM-built (analyse.py). Old: density rate from the velocity before the step (today). New: from the velocity after the kick. One run per case.", "", "## The nine checks", "",
         "| check | limit | " + " | ".join(n.replace("_", ", ") for n in SETS) + " |", "| --- |" + " --- |" * (1 + len(SETS))]
    for i, c in enumerate(m54.SHORT):
        L.append(f"| {c} | {num(cmp.CHECKS[i][2])} | " + " | ".join(mark(o["sets"][n]["checks"][i]) for n in SETS) + " |")
    L.append("| **answer** | | " + " | ".join(o["sets"][n]["answer"] for n in SETS) + " |")
    L.append("| 55 mL/s verdict, for information | | " + " | ".join(str(o["sets"][n]["drain_verdict_55"]) for n in SETS) + " |")
    L += ["", "## Is the update order the cause of the stop?", "", "| set, tank | old order: first too-fast particle at step | new order | answer | place with the new order |", "| --- | --- | --- | --- | --- |"]
    for k, x in o["cause"].items():
        p = x.get("place")
        where = "-" if not p else f"{1e3 * p['below_emitter_m']:.1f} mm below the emitter, {1e3 * p['pos_m'][2]:.1f} mm above the floor, layer {x['emitted_layer']}, {x['free_fall']['speed_m_s']:.3f} m/s (free fall {x['free_fall']['free_fall_m_s']:.3f}), sideways {x['free_fall']['sideways_m_s']:.3f}, {p['rho']:.0f} kg/m3, {p['p_pa'] / 1e3:+.2f} kPa, {p['wall_neighbours']} wall neighbours"
        L.append(f"| {k} | {x['old_first_step'] or 'no stop'} | {x['new_first_step'] or 'no stop'} | {x['answer']} | {where} |")
    L += ["", "**LDSNF at 160 mL/s: the rule's answer misleads.** It only asks for a later step and a place outside the first layers, and one step later counts. M1-054 found the old-order stop at the same place (51.2 mm below the emitter, straight down at 1.500 m/s).",
          "So it is the same free-fall stop in both orders, and the update order is not its cause."]
    d = o["old_side_against_M1-054"]
    i = o["identity_short_runs"]
    L += ["", "## Option off", "", f"- Against the M1-054 records (8 full runs): {sum(not x['differ'] for x in d.values())} of {len(d)} the same in every field but time, memory, revision and the new field; {sum(x['fields'] for x in d.values())} fields compared.",
          f"- Against the binary from before the change (short runs: FP32, and moving walls in both precisions): {i['runs'] - len(i['differ'])} of {i['runs']} the same, {i['fields']} fields; {i['stopped']} of them stop at the same step."]
    L += [f"- **{k} differs**: {', '.join(x['differ'][:8])}" for k, x in d.items() if x["differ"]] + [f"- **{k} differs**: {', '.join(x[:8])}" for k, x in i["differ"].items()]
    L += ["", "## Cost, short runs in turns on a shared card", "", "Median (min-max) of 3.", "", "| run | old, ms per step | new, ms per step | new / old | rates stage, old | rates stage, new | peak memory old / new, MB |", "| --- |" + " --- |" * 6]
    r = lambda x: f"{x['median']:.3g} ({x['min']:.3g}-{x['max']:.3g})"
    for k, c in o["cost_short_runs"].items():
        L.append(f"| {k} | {r(c['old']['ms_per_step'])} | {r(c['new']['ms_per_step'])} | {c['new_over_old']['ms_per_step']:.2f} | {r(c['old']['rates_ms_per_step'])} | {r(c['new']['rates_ms_per_step'])} | {c['old']['peak_bytes']['median'] / 1e6:.1f} / {c['new']['peak_bytes']['median'] / 1e6:.1f} |")
    L += ["", "## Dam break, LD, 3 draws, 1.2 s", ""]
    if "dam_break" in o:
        b = o["dam_break"]
        D = [b[k] for k in ("today", "LD_old", "LD_new")]
        L += ["| score | today's defaults | LD, old order | LD, new order |", "| --- | --- | --- | --- |"] + [f"| {k} | " + " | ".join(cmp.score_cell(x, k) for x in D) + " |" for k in cmp.dam.SCORES]
        L.append("| runs planned / with history / stopped | " + " | ".join(f"{x['runs_planned']} / {x.get('runs', 0)} / {x.get('stopped', 0)}" for x in D) + " |")
        L += [""] + [f"- {n}: {x['state']}{', ' + x['reason'] if x['reason'] else ''}" for n, x in b["runs"].items()]
    else:
        L.append("Not run.")
    return "\n".join(L) + "\n"


def check():
    place = lambda below, u: {"last_state_before_stop": {"below_emitter_m": below, "vel_m_s": u}}
    old = {"first_step": 931}
    assert cause(None, old, None, "tank_q55") == "the old order does not stop" and cause(old, None, None, "tank_q55") == "yes"
    assert cause(old, {"first_step": 940}, place(0.005, [0, 0, -1.5]), "tank_q55") == "no" and cause(old, {"first_step": 5000}, place(0.05, [0, 0, -1.5]), "tank_q55").startswith("yes for that stop")
    assert cause(old, {"first_step": 5000}, place(0.005, [0, 0, -1.5]), "tank_q55") == "cannot be told" == cause(old, {"first_step": 5000}, None, "tank_q55")
    v = 160e-6 / 144e-6
    v = math.sqrt(v * v + 2 * 9.81 * 0.05)
    assert free_fall(place(0.05, [0, 0, -v]), "tank_flood")["is_free_fall"] and not free_fall(place(0.05, [0.1 * v, 0, -v]), "tank_flood")["is_free_fall"] and not free_fall(place(0.05, [0, 0, -1.05 * v]), "tank_flood")["is_free_fall"]
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        src = RUNS / "M1-054/sets/L"
        for new in (False, True):  # the records of M1-054 with the new field added
            d = t / "sets" / ("L_new" if new else "L_old")
            d.mkdir(parents=True)
            for f in cmp.REGRESSIONS:
                r = json.loads((src / f"{f}.json").read_text())
                r["case"]["wcsph"][NEW] = new
                b = r.get(cmp.BLOCK.get(r["stage"]))
                if b:
                    b["params"][NEW] = new
                (d / f"{f}.json").write_text(json.dumps(r))
            m = json.loads((src / "setting.json").read_text())
            (d / "setting.json").write_text(json.dumps({**m, "new_order": new}))
        o = evaluate(t)
        x = o["old_side_against_M1-054"]
        assert all(not x[f"L/{r}"]["differ"] and x[f"L/{r}"]["fields"] > 20 for r in cmp.REGRESSIONS) and not o["M1-054_records_reusable"]
        assert o["sets"]["L_old"]["answer"] == o["sets"]["L_new"]["answer"] == "not kept" and o["sets"]["LDSNF_new"]["answer"] == "cannot be told"
        f = t / "sets/L_new/couette.json"
        f.write_text(f.read_text().replace(f'"{NEW}": true', f'"{NEW}": false'))
        assert evaluate(t)["sets"]["L_new"]["refused"] == ["couette"]
        f = t / "sets/L_old/couette.json"
        r = json.loads(f.read_text())
        r["couette"]["torque"]["inner_relative_error"] *= 1 + 1e-12
        f.write_text(json.dumps(r))
        assert evaluate(t)["old_side_against_M1-054"]["L/couette"]["differ"] == [".couette.torque.inner_relative_error"]
        assert "cannot be told" in tables(evaluate(t))
    print("check passed")


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        check()
    elif sys.argv[1:2] == ["--collect"]:
        collect(Path(sys.argv[2]))
    else:
        res = evaluate(HERE)
        (HERE / "summary.json").write_text(json.dumps(res, indent=1) + "\n")
        (HERE / "tables.md").write_text(tables(res))
        print({n: s["answer"] for n, s in res["sets"].items()}, {k: x["answer"] for k, x in res["cause"].items()})
