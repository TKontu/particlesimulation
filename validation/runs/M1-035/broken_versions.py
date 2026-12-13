#!/usr/bin/env python3
"""Breaks verdict.py in one place at a time and runs test_verdict.py on each copy: every copy must fail. LLM-built (R25/A43).

usage: python3 validation/runs/M1-035/broken_versions.py"""
import os, pathlib, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
BROKEN = [  # what is broken, text, replacement
    ("measured value", "MEASURED, U_EXP, U_EXP_BESIDE = 177.5", "MEASURED, U_EXP, U_EXP_BESIDE = 176.9"),
    ("U_exp", "177.5, 14.2, 9.9", "177.5, 14.3, 9.9"),
    ("window start", "WINDOW, LATER = (1.0, 3.0)", "WINDOW, LATER = (0.5, 3.0)"),
    ("later window", "(3.0, 5.0)", "(2.0, 5.0)"),
    ("number of blocks", "BLOCKS, T_FACTOR = 8", "BLOCKS, T_FACTOR = 4"),
    ("factor 2.36", "8, 2.36", "8, 1.96"),
    ("n instead of n - 1", "/ (BLOCKS - 1)", "/ BLOCKS"),
    ("flow drift limit, up", "FLOW_DRIFT, LEVEL_DRIFT = 14.0", "FLOW_DRIFT, LEVEL_DRIFT = 14.2"),
    ("flow drift limit, down", "FLOW_DRIFT, LEVEL_DRIFT = 14.0", "FLOW_DRIFT, LEVEL_DRIFT = 13.95"),
    ("level drift limit, up", "14.0, 0.5", "14.0, 0.52"),
    ("level drift limit, down", "14.0, 0.5", "14.0, 0.495"),
    ("only the flow must be steady", "and dl <= LEVEL_DRIFT + EPS", ""),
    ("only the level must be steady", "dq <= FLOW_DRIFT + EPS and ", ""),
    ("unsteady run counts", 'if not tried[-1]["steady"]:', "if False:"),
    ("no second window", 'if not tried[0]["steady"] and', "if False and"),
    ("second window always", 'if not tried[0]["steady"] and', "if"),
    ("stop ignored", 'if c.get("stopped"):', "if False:"),
    ("missing steps ignored", 'elif get(s, "steps_done") != get(s, "steps"):', "elif False:"),
    ("ledger ignored", 'why.append("the particle ledger does not close on every step")', "pass"),
    ("ledger residual ignored", ' and get(l, "max_abs_residual") == 0', ""),
    ("escaped particles ignored", 'if get(l, "max_escaped") > 0:', "if get(l, 'max_escaped') > 1:"),
    ("empty pool ignored", 'if get(l, "emit_deficit") > 0:', "if get(l, 'emit_deficit') > 1:"),
    ("double ids ignored", 'if get(c, "ids_unique") is not True:', "if False:"),
    ("ledger and series not compared", 'get(l, "drained") != rows[-1][1]', "False"),
    ("liquid inside: limit", "INSIDE_SHARE = 0.01 ", "INSIDE_SHARE = 0.02 "),
    ("liquid inside: disk instead of tank", '{"the tank or its walls": ends[tank]}', '{"the tank or its walls": max(ends.values())}'),
    ("1 % of all liquid since the start", "too_much_inside(parts, crossed,", "too_much_inside(parts, rows[-1][1],"),
    ("run without a flow not held to the 1 %", 'why += too_much_inside(parts, rows[-1][1], f"{rows[-1][1]:g} counted")', "pass"),
    ("housing walls: no limit", 'parts["the housing walls"] = walls["inside"]', "pass"),
    ("housing walls: limit, up", 'parts["the housing walls"] = walls["inside"]', 'parts["the housing walls"] = walls["inside"] - 1'),
    ("housing walls: limit, down", 'parts["the housing walls"] = walls["inside"]', 'parts["the housing walls"] = walls["inside"] + 1'),
    ("housing walls: only the deep ones", 'parts["the housing walls"] = walls["inside"]', 'parts["the housing walls"] = walls["deeper_than_spacing"]'),
    ("tank and housing walls share one limit", 'parts["the housing walls"] = walls["inside"]', 'parts["the housing walls"] = walls["inside"] + ends[tank]'),
    ("missing housing walls ignored", 'why.append("the record does not say how much liquid is inside the housing walls")', "pass"),
    ("housing walls: no check of the number", "type(n) is int and n >= 0", "True"),
    ("housing walls not shown", "inside the housing walls at the end: ", "walls: "),
    ("level drop not shown", "near_wall_drop_mm = {", "drop = {"),
    ("short run counts", "if not fall and t[-1] < WINDOW[1] - 1e-6:", "if False:"),
    ("4 mm counts", "if dp not in (3, 2, 1.5):", "if False:"),
    ("hole ignored", "> 1.5 * get(case", "> 1e9 * get(case"),
    ("backward time ignored", "if any(b <= a for a, b in zip(t, t[1:])) or any(b < a for a, b in zip(ml, ml[1:])):", "if False:"),
    ("operating point not checked", "    if off:", "    if False:"),
    ("U_num factor", "u = 3 * abs(q15 - q2)", "u = 2 * abs(q15 - q2)"),
    ("order not checked", "if a * b >= -EPS and", "if"),
    ("growing change not seen", "abs(b) / 0.5 <= abs(a) / 1.0 + EPS", "True"),
    ("range instead of the larger", "return max(u, max(q3, q2, q15) - min(q3, q2, q15))", "return (max(q3, q2, q15) - min(q3, q2, q15))"),
    ("switch, up", "SWITCH = 0.30", "SWITCH = 0.32"),
    ("switch, down", "SWITCH = 0.30", "SWITCH = 0.29"),
    ("switch against Q(3)", "SWITCH * q2", 'SWITCH * b3["Q_mL_s"]'),
    ("housing judged at the spacing of the tests", 'HOUSING_AT if name == "housing" else tests_at', "tests_at"),
    ("housing at 3 mm", "HOUSING_AT = 2 ", "HOUSING_AT = 3 "),
    ("zero flow not handled", 'if base[1.5]["Q_mL_s"] <= 0:', "if False:"),
    ("zero at 2 mm taken for zero at 1.5 mm", 'if base[1.5]["Q_mL_s"] <= 0:', 'if base[2]["Q_mL_s"] <= 0:'),
    ("without 3 mm the tests stay at 3 mm", "EPS else 2\n", "EPS or not b3 else 2\n"),
    ("sum instead of the largest of an assumption", "parts[name] = max(ds)", "parts[name] = sum(ds)"),
    ("plain sum over the assumptions", "total += parts[name] ** 2", "total += parts[name]"),
    ("no floor from U_stat", 'ds.append(max(abs(r["Q_mL_s"] - ref["Q_mL_s"]) / ref["Q_mL_s"], floor))', 'ds.append(abs(r["Q_mL_s"] - ref["Q_mL_s"]) / ref["Q_mL_s"])'),
    ("floor from one run", 'math.hypot(r["U_stat_mL_s"], ref["U_stat_mL_s"])', 'ref["U_stat_mL_s"]'),
    ("U_in from the base run", 'u["U_in_mL_s"] = q[1.5] * rel', 'u["U_in_mL_s"] = q[3] * rel'),
    ("missing test ignored", "None if missing else math.sqrt(total)", "math.sqrt(total)"),
    ("missing tests not named", "reasons += missing", "pass"),
    ("moved axis not seen", 'for n in ("axis height", "axis from near wall") if', 'for n in ("axis height", "axis from near wall") if False and'),
    ("level test not checked", "if abs(want - has) > 0.1 + 1e-6:", "if False:"),
    ("level drop not limited", "want = min(max(ref[\"near_wall_drop_mm\"], DROP[0]), DROP[1])", 'want = ref["near_wall_drop_mm"]'),
    ("192 mL", "REFILL, REFILL_FROM = 192.0", "REFILL, REFILL_FROM = 180.0"),
    ("192 mL from the start", "192.0, 1.0", "192.0, 0.0"),
    ("U_num not in U_sim", "+ u_num ** 2", ""),
    ("U_in not in U_sim", ' + u["U_in_mL_s"] ** 2', ""),
    ("agrees without a limit on U_sim", "abs(e) <= U_EXP + EPS and u_sim <= U_EXP + EPS", "abs(e) <= U_EXP + EPS"),
    ("does not agree without U_sim", "abs(e) > U_EXP + u_sim + EPS", "abs(e) > U_EXP + EPS"),
    ("missing spacing ignored", "if 2 in base and 1.5 in base and not reasons:", "if 2 in base and 1.5 in base:\n        reasons.clear()"),
    ("settings not compared", "return sorted(k for k in x.keys() | y.keys() if x.get(k) != y.get(k))", "return []"),
    ("last of two records wins", "        if key in runs:", "        if False:"),
    ("sentence left out", "{r['always_said']}", ""),
    ("resumed run refused", "why += gates(s, c, rows)", "why += gates(s, c, rows) + (['resumed'] if s.get('resumes') else [])"),
    ("made-up records mixed in", "if made_up and len(made_up) != len(judged):", "if False:"),
]
source, missed = (HERE / "verdict.py").read_text(), []
with tempfile.TemporaryDirectory() as t:
    for k, (name, old, new) in enumerate([("unchanged", "", ""), *BROKEN]):
        if k and source.count(old) != 1:
            sys.exit(f"'{name}': the text to break is there {source.count(old)} times, not once")
        p = pathlib.Path(t) / f"verdict_{k}.py"
        p.write_text(source.replace(old, new) if k else source)
        r = subprocess.run([sys.executable, "-B", str(HERE / "test_verdict.py")], env={**os.environ, "VERDICT": str(p)}, capture_output=True, text=True)
        caught = r.returncode != 0
        last = [l.split(" ")[1] for l in r.stderr.splitlines() if l.startswith(("FAIL:", "ERROR:"))]
        print(f"{'caught' if caught else 'PASSES'}  {name}" + (f"  ({', '.join(dict.fromkeys(last))})" if caught else ""), flush=True)
        if caught != bool(k):
            missed.append(name)
print(f"{len(BROKEN) - len([m for m in missed if m != 'unchanged'])} of {len(BROKEN)} broken versions caught; the unchanged program {'fails' if 'unchanged' in missed else 'passes'}")
sys.exit(bool(missed))
