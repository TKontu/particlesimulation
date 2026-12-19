#!/usr/bin/env python3
"""Check the figures quoted in PROPOSAL.md and CASES.md against the committed records. LLM-built (R26/A54).

usage: check_costs.py [COSTS.json]   read every source again; exit 1 if a quoted figure differs
       check_costs.py --self-test    change each figure by one last digit; exit 1 if one change goes unnoticed

A figure in CASES.md is followed by its name in square brackets. Every name there must be in costs.json with the same text in
front of it, and every entry of costs.json must be used in one of the two documents."""
import ast, copy, json, operator, pathlib, re, sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TAG = re.compile(r"\[([a-z0-9]+(?:_[a-z0-9]+)+)\](?!\()")
NUMBER = re.compile(r"-?\d[\d ]*(?:\.\d+)?")
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
texts, parsed = {}, {}


def text(source):
    if source not in texts:
        texts[source] = (ROOT / source).read_text(encoding="utf-8")
    return texts[source]


def number(s):
    return float(s.replace(" ", ""))


def read(entry):
    source, path = entry["source"], entry["path"]
    if path.startswith("re:"):
        found = re.findall(path[3:], text(source))
        if len(found) != 1:
            raise ValueError(f"pattern found {len(found)} times")
        value = number(found[0])
    else:
        if source not in parsed:
            parsed[source] = json.loads(text(source))
        value = parsed[source]
        for key in path.strip("/").split("/"):
            value = value[int(key)] if isinstance(value, list) else value[key]
    return float(value) * entry.get("scale", 1)


def formula(expression, values):
    def go(n):
        if isinstance(n, ast.BinOp):
            return OPS[type(n.op)](go(n.left), go(n.right))
        if isinstance(n, ast.Name):
            return values[n.id]
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        raise ValueError(f"not allowed in a formula: {expression}")
    return go(ast.parse(expression, mode="eval").body)


def quoted(entry):
    m = NUMBER.match(entry["quote"]).group().strip()
    return number(m), entry.get("digits", len(m.partition(".")[2]))


def problems(costs, docs):
    bad, values, entries = [], {}, {**costs["recorded"], **costs["derived"]}
    for name, e in entries.items():
        try:
            values[name] = read(e) if "source" in e else formula(e["formula"], values)
            said, digits = quoted(e)
            # Half of the last quoted digit, plus room for how a decimal is stored.
            if abs(values[name] - said) > 0.5 * 10.0 ** -digits * (1 + 1e-6):
                bad.append(f"{name}: quoted {e['quote']}, source gives {values[name]:.6g}")
        except (OSError, KeyError, IndexError, ValueError, TypeError) as err:
            bad.append(f"{name}: cannot be read: {err!r}")
    used = set()
    for m in TAG.finditer(docs["CASES.md"]):
        name = m[1]
        used.add(name)
        if name not in entries:
            bad.append(f"CASES.md: [{name}] is not in costs.json")
        elif not re.search(r"(?<![\d.])" + re.escape(entries[name]["quote"]) + r" $", docs["CASES.md"][:m.start()]):
            bad.append(f"CASES.md: the text before [{name}] is not {entries[name]['quote']}")
    for name, e in entries.items():
        if name not in used and not re.search(r"(?<![\d.])" + re.escape(e["quote"]) + r"(?![\d])", docs["PROPOSAL.md"]):
            bad.append(f"{name}: {e['quote']} is quoted in neither document")
    return bad


def self_test(costs, docs):
    missed = []
    for part in ("recorded", "derived"):
        for name, e in costs[part].items():
            changed = copy.deepcopy(costs)
            said, digits = quoted(e)
            changed[part][name]["quote"] = f"{said + 10.0 ** -digits:.{max(digits, 0)}f}"
            if not any(p.startswith(f"{name}: quoted") for p in problems(changed, docs)):
                missed.append(name)
    print(f"self-test: {len(costs['recorded']) + len(costs['derived'])} figures changed one at a time, {len(missed)} not noticed")
    return missed


def main(args):
    docs = {n: (HERE / n).read_text(encoding="utf-8") for n in ("PROPOSAL.md", "CASES.md")}
    test = args == ["--self-test"]
    costs = json.loads(pathlib.Path(args[0] if args and not test else HERE / "costs.json").read_text(encoding="utf-8"))
    bad = self_test(costs, docs) if test else problems(costs, docs)
    for b in bad:
        print("FAILED", b)
    if not test:
        print(f"{len(costs['recorded'])} recorded and {len(costs['derived'])} derived figures, {len(bad)} problems")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
