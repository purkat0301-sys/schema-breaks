"""Check compare() against the JSON-Schema-Test-Suite's own validity labels.

    python eval/suite_eval.py PATH/TO/validation/tests

Every group in the suite is a schema plus test instances, each labelled
valid or invalid by the suite's authors. That gives labels this project did
not write. For every group three comparisons are made:

  compare(S, S)      the same schema twice: should report nothing
  compare(S, true)   nothing is narrower than "accept everything": no breaks
  compare(true, S)   if the suite has an instance S rejects, then S is
                     narrower than "accept everything", so a break or an
                     "unknown" must be reported (never silence)

and each witness is re-checked with Ajv (a different validator from the one
used inside the tool).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from collections import Counter

from schema_breaks import SchemaError, compare

HERE = os.path.dirname(os.path.abspath(__file__))


def ajv(pairs):
    env = dict(os.environ, NODE_PATH=os.environ.get("NODE_PATH", "/workspace/forge/evaljs/node_modules"))
    p = subprocess.run(["node", os.path.join(HERE, "ajv_check.js")], input=json.dumps(pairs), capture_output=True,
                       text=True, env=env, check=True)
    return json.loads(p.stdout)


def main() -> int:
    root = sys.argv[1]
    groups = []
    for fn in sorted(os.listdir(root)):
        if not fn.endswith(".json"):
            continue
        data = json.load(open(os.path.join(root, fn), encoding="utf8"))
        for g in data["tests"]:
            groups.append((fn, g))
    c = Counter()
    witnesses = []  # (schema_old, schema_new, doc)
    silent = []
    for fn, g in groups:
        s = g["schema"]
        invalid = [t for t in g["tests"] if not t["valid"]]
        c["groups"] += 1
        try:
            same = compare(s, s)
            to_true = compare(s, True)
            from_true = compare(True, s)
        except SchemaError:
            c["refused (SchemaError: remote or unusable $ref)"] += 1
            continue
        except Exception as exc:  # a crash is a bug
            c["CRASH"] += 1
            print("CRASH", fn, type(exc).__name__, str(exc)[:80])
            continue
        c["compare(S, S) reports nothing"] += not same.breaks
        c["compare(S, S) reports a break"] += bool(same.errors)
        c["compare(S, true) reports a break"] += bool(to_true.errors)
        if invalid:
            c["groups with an instance S rejects"] += 1
            if from_true.errors:
                c["  ... compare(true, S) reports a break"] += 1
            elif from_true.unknown:
                c["  ... only 'unknown'"] += 1
            else:
                c["  ... SILENT (soundness failure)"] += 1
                silent.append((fn, g["description"]))
        for b in from_true.errors:
            if b.has_witness:
                witnesses.append((True, s, b.witness))
    res = ajv(witnesses)
    ok = sum(1 for r in res if r["old"] and not r["new"])
    print(f"{c['groups']} schema groups from the suite")
    for k in ("refused (SchemaError: remote or unusable $ref)", "CRASH", "compare(S, S) reports nothing", "compare(S, S) reports a break",
              "compare(S, true) reports a break", "groups with an instance S rejects", "  ... compare(true, S) reports a break",
              "  ... only 'unknown'", "  ... SILENT (soundness failure)"):
        print(f"{c[k]:6d}  {k}")
    print(f"{len(res):6d}  witnesses produced by compare(true, S)")
    print(f"{ok:6d}  of them accepted by true and rejected by S in Ajv")
    for f, d in silent[:10]:
        print("SILENT:", f, d)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
