"""Random schema pairs, judged by Ajv on random documents.

    python eval/synth_eval.py [PAIRS] [SEED] [--new-keywords]

--new-keywords (added in 0.2.0) also generates and edits prefixItems and
dependentRequired, the two keywords compared since 0.2.0.

For each pair, a base schema is generated and then edited at a random place
(narrowed, widened, or changed sideways). Documents are generated from both
schemas and from mutations of those, and Ajv says which are valid for each.
A *counterexample* is a document valid for the old and invalid for the new.

  soundness:  if compare() reports no break, no counterexample may exist.
  witnesses:  every witness must be valid for old and invalid for new (Ajv).
  recall:     of the pairs where counterexamples exist, how many have a break.
  unconfirmed: pairs with a break but no counterexample from the generator
              (a false alarm, or just a weak generator: not told apart here).
"""
from __future__ import annotations

import copy
import json
import os
import random
import subprocess
import sys
from collections import Counter

from schema_breaks import SchemaError, compare

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = ["a", "b", "c", "d"]
PATTERNS = ["^a", "b$", "^[ab]+$", "^.{2}$"]
NEW = "--new-keywords" in sys.argv


def gen_schema(rng, depth=0):
    r = rng.random()
    if depth < 2 and r < 0.12:
        return {"anyOf": [gen_schema(rng, depth + 1), gen_schema(rng, depth + 1)]}
    if depth < 2 and r < 0.2:
        return {"allOf": [gen_schema(rng, depth + 1), gen_schema(rng, depth + 1)]}
    kind = rng.choice(["string", "integer", "number", "boolean", "null", "array", "object", "object", "multi", "free"])
    s = {}
    if kind == "multi":
        s["type"] = rng.sample(["string", "integer", "null", "boolean", "number"], 2)
        return s
    if kind == "free":
        if rng.random() < 0.5:
            s["minimum"] = rng.randint(-2, 3)
        else:
            s["maxLength"] = rng.randint(0, 4)
        return s
    s["type"] = kind
    if kind == "string":
        if rng.random() < 0.4:
            s["minLength"] = rng.randint(0, 3)
        if rng.random() < 0.4:
            s["maxLength"] = rng.randint(max(1, s.get("minLength", 0)), 6)
        if rng.random() < 0.2:
            s["pattern"] = rng.choice(PATTERNS)
        if rng.random() < 0.25:
            s["enum"] = rng.sample(["a", "b", "ab", "", "abc"], rng.randint(1, 3))
    elif kind in ("integer", "number"):
        if rng.random() < 0.4:
            s["minimum"] = rng.randint(-3, 3)
        if rng.random() < 0.4:
            s["maximum"] = rng.randint(s.get("minimum", -3) + 1, 8)
        if rng.random() < 0.15:
            s["exclusiveMinimum"] = rng.randint(-3, 3)
        if rng.random() < 0.15:
            s["multipleOf"] = rng.choice([1, 2, 3, 0.5, 5])
        if rng.random() < 0.2:
            s["enum"] = rng.sample([0, 1, 2, 3, 4, -1, 1.5], rng.randint(1, 3))
    elif kind == "array":
        if NEW and depth < 3 and rng.random() < 0.4:
            s["prefixItems"] = [gen_schema(rng, depth + 1) for _ in range(rng.randint(1, 3))]
            if rng.random() < 0.3:
                s["items"] = False
        if depth < 3 and rng.random() < 0.8 and "items" not in s:
            s["items"] = gen_schema(rng, depth + 1)
        if rng.random() < 0.3:
            s["minItems"] = rng.randint(0, 3)
        if rng.random() < 0.3:
            s["maxItems"] = rng.randint(s.get("minItems", 0), 5)
        if rng.random() < 0.2:
            s["uniqueItems"] = True
    elif kind == "object":
        props = {}
        for n in rng.sample(NAMES, rng.randint(0, 3)):
            props[n] = gen_schema(rng, depth + 1) if depth < 3 else {"type": "string"}
        if props:
            s["properties"] = props
        if props and rng.random() < 0.5:
            s["required"] = rng.sample(list(props), rng.randint(1, len(props)))
        r2 = rng.random()
        if r2 < 0.2:
            s["additionalProperties"] = False
        elif r2 < 0.3 and depth < 3:
            s["additionalProperties"] = gen_schema(rng, depth + 1)
        if NEW and rng.random() < 0.4:
            s["dependentRequired"] = gen_deps(rng, list(props) or NAMES)
        if rng.random() < 0.15:
            s["minProperties"] = rng.randint(0, 2)
        if rng.random() < 0.1:
            s["maxProperties"] = rng.randint(1, 4)
    return s


def gen_deps(rng, names):
    out = {}
    for t in rng.sample(names, rng.randint(1, min(2, len(names)))):
        others = [x for x in NAMES if x != t]
        out[t] = rng.sample(others, rng.randint(1, 2))
    return out


def nodes(s, path=()):
    if isinstance(s, dict):
        yield path, s
        for k, v in s.items():
            if k in ("properties",):
                for n, sub in v.items():
                    yield from nodes(sub, path + (k, n))
            elif k in ("items", "additionalProperties") and isinstance(v, dict):
                yield from nodes(v, path + (k,))
            elif k in ("anyOf", "allOf", "prefixItems") and isinstance(v, list):
                for i, sub in enumerate(v):
                    yield from nodes(sub, path + (k, i))


def mutate(rng, s):
    s = copy.deepcopy(s)
    path, node = rng.choice(list(nodes(s)))
    ops = ["type", "min", "max", "enum", "required", "addprop", "delprop", "addl", "len", "items", "multiple",
           "pattern", "unique", "drop", "wrap"]
    if NEW:
        ops += ["prefix", "prefix", "deps", "deps"]
    op = rng.choice(ops)
    if op == "prefix":
        pre = list(node.get("prefixItems", []))
        r = rng.random()
        if pre and r < 0.3:
            pre.pop(rng.randrange(len(pre)))
        elif pre and r < 0.6:
            pre[rng.randrange(len(pre))] = gen_schema(rng, 2)
        else:
            pre.append(gen_schema(rng, 2) if rng.random() < 0.7 else True)
        if pre:
            node["prefixItems"] = pre
        else:
            node.pop("prefixItems", None)
        if rng.random() < 0.2:
            node["items"] = rng.choice([False, True, {"type": "string"}])
        return s
    if op == "deps":
        d = {k: list(v) for k, v in node.get("dependentRequired", {}).items()}
        r = rng.random()
        if d and r < 0.35:
            k = rng.choice(list(d))
            if len(d[k]) > 1 and rng.random() < 0.5:
                d[k].pop()
            else:
                d.pop(k)
        else:
            t = rng.choice(list(node.get("properties", {})) or NAMES)
            d.setdefault(t, [])
            d[t] = list(dict.fromkeys(d[t] + [rng.choice([x for x in NAMES if x != t])]))
        if d:
            node["dependentRequired"] = d
        else:
            node.pop("dependentRequired", None)
        return s
    if op == "type":
        t = node.get("type")
        node["type"] = rng.choice(["string", "integer", "number", "boolean", "null", ["string", "null"], ["integer", "string"]])
    elif op == "min":
        node["minimum"] = rng.randint(-3, 4) if rng.random() < 0.8 else node.get("minimum", 0)
        if rng.random() < 0.3:
            node.pop("minimum")
    elif op == "max":
        node["maximum"] = rng.randint(-1, 9)
        if rng.random() < 0.3:
            node.pop("maximum")
    elif op == "enum":
        if "enum" in node and rng.random() < 0.7:
            e = list(node["enum"])
            if rng.random() < 0.5 and len(e) > 1:
                e.pop(rng.randrange(len(e)))
            else:
                e.append(rng.choice(["a", "zz", 7, 1.5, None]))
            node["enum"] = e
        else:
            node["enum"] = rng.sample(["a", "b", 0, 1, 2, None, True], rng.randint(1, 3))
    elif op == "required":
        names = list(node.get("properties", {})) or NAMES
        r = list(node.get("required", []))
        if r and rng.random() < 0.5:
            r.pop(rng.randrange(len(r)))
        else:
            r.append(rng.choice(names))
        node["required"] = list(dict.fromkeys(r)) or None
        if node["required"] is None:
            del node["required"]
    elif op == "addprop":
        node.setdefault("properties", {})[rng.choice(NAMES)] = gen_schema(rng, 2)
    elif op == "delprop":
        if node.get("properties"):
            node["properties"].pop(rng.choice(list(node["properties"])))
    elif op == "addl":
        node["additionalProperties"] = rng.choice([False, True, {"type": "string"}, {"type": "integer"}])
        if rng.random() < 0.2:
            node.pop("additionalProperties")
    elif op == "len":
        k = rng.choice(["minLength", "maxLength", "minItems", "maxItems", "minProperties", "maxProperties"])
        node[k] = rng.randint(0, 5)
        if rng.random() < 0.3:
            node.pop(k)
    elif op == "items":
        node["items"] = gen_schema(rng, 2) if rng.random() < 0.7 else True
        if rng.random() < 0.2:
            node.pop("items")
    elif op == "multiple":
        node["multipleOf"] = rng.choice([1, 2, 3, 0.5, 4, 6])
        if rng.random() < 0.3:
            node.pop("multipleOf")
    elif op == "pattern":
        node["pattern"] = rng.choice(PATTERNS)
        if rng.random() < 0.4:
            node.pop("pattern")
    elif op == "unique":
        node["uniqueItems"] = rng.random() < 0.5
        if not node["uniqueItems"]:
            node.pop("uniqueItems")
    elif op == "drop":
        for k in rng.sample(list(node), min(len(node), rng.randint(1, 2))):
            node.pop(k, None)
    elif op == "wrap":
        old = copy.deepcopy(node)
        node.clear()
        node["anyOf" if rng.random() < 0.5 else "allOf"] = [old, gen_schema(rng, 2)]
    return s


def hints(*schemas):
    h = {"names": set(NAMES), "nums": {0, 1, -1, 2}, "strs": {"", "a", "b", "ab", "abc", "zz"}}

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf") and isinstance(v, (int, float)):
                    for d in (-1, -0.5, 0, 0.5, 1):
                        h["nums"].add(v + d)
                    h["nums"].add(v * 2)
                if k == "enum":
                    for e in v:
                        if isinstance(e, (int, float)) and not isinstance(e, bool):
                            h["nums"].add(e)
                        if isinstance(e, str):
                            h["strs"].add(e)
                if k == "properties":
                    h["names"].update(v)
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    for s in schemas:
        walk(s)
    return {k: sorted(v, key=str) for k, v in h.items()}


def rand_json(rng, h, depth=0):
    r = rng.random()
    if r < 0.2:
        return None
    if r < 0.3:
        return rng.random() < 0.5
    if r < 0.5:
        return rng.choice(h["nums"])
    if r < 0.7:
        return rng.choice(h["strs"])
    if depth > 2 or r < 0.8:
        return rng.choice(h["strs"])
    if r < 0.9:
        return [rand_json(rng, h, depth + 1) for _ in range(rng.randint(0, 4))]
    return {rng.choice(h["names"]): rand_json(rng, h, depth + 1) for _ in range(rng.randint(0, 3))}


def gen_inst(rng, s, h, root, depth=0):
    if s is True or s == {} or depth > 4 or not isinstance(s, dict):
        return rand_json(rng, h)
    if "$ref" in s:
        return gen_inst(rng, root, h, root, depth + 1) if rng.random() < 0.1 else rand_json(rng, h)
    for key in ("anyOf", "allOf"):
        if key in s:
            return gen_inst(rng, rng.choice(s[key]) if key == "anyOf" else s[key][0], h, root, depth + 1)
    if rng.random() < 0.12:
        return rand_json(rng, h)
    if "enum" in s and rng.random() < 0.85:
        return rng.choice(s["enum"])
    t = s.get("type")
    t = rng.choice(t) if isinstance(t, list) else (t or rng.choice(["string", "integer", "number", "object", "array", "null", "boolean"]))
    if t == "null":
        return None
    if t == "boolean":
        return rng.random() < 0.5
    if t in ("integer", "number"):
        cand = list(h["nums"])
        v = rng.choice(cand)
        return int(v) if t == "integer" and rng.random() < 0.85 and v == int(v) else (v if t == "number" or rng.random() < 0.1 else int(v))
    if t == "string":
        if "pattern" in s and rng.random() < 0.7:
            return rng.choice(["a", "ab", "ba", "b", "abab", "aa", "bb", "xy", ""])
        n = rng.choice([0, 1, 2, 3, 4, 5, 6, s.get("minLength", 1), s.get("maxLength", 3), s.get("minLength", 1) - 1, s.get("maxLength", 3) + 1])
        base = rng.choice(["a", "b"])
        return base * max(0, n) if rng.random() < 0.7 else rng.choice(h["strs"])
    if t == "array":
        n = rng.choice([0, 1, 2, 3, s.get("minItems", 1), s.get("maxItems", 2), s.get("minItems", 1) - 1, s.get("maxItems", 2) + 1])
        item = s.get("items", True)
        pre = s.get("prefixItems", [])
        if pre and rng.random() < 0.5:
            n = rng.choice([len(pre) - 1, len(pre), len(pre) + 1, n])
        out = [gen_inst(rng, pre[i] if i < len(pre) else item, h, root, depth + 1) for i in range(max(0, n))]
        if s.get("uniqueItems") and rng.random() < 0.7:
            out = [[i, v] for i, v in enumerate(out)]
        return out
    if t == "object":
        out = {}
        props = s.get("properties", {})
        req = set(s.get("required", []))
        for name, sub in props.items():
            if name in req and rng.random() < 0.85 or rng.random() < 0.6:
                out[name] = gen_inst(rng, sub, h, root, depth + 1)
        if rng.random() < 0.3:
            ap = s.get("additionalProperties", True)
            out[rng.choice(["x", "y", "a", "b"])] = gen_inst(rng, ap, h, root, depth + 1) if isinstance(ap, dict) else rand_json(rng, h)
        for t, need in s.get("dependentRequired", {}).items():
            if t in out and rng.random() < 0.7:
                for x in need:
                    if x not in out:
                        out[x] = gen_inst(rng, props.get(x, True), h, root, depth + 1)
            elif rng.random() < 0.3:
                out[t] = gen_inst(rng, props.get(t, True), h, root, depth + 1)
        extra = s.get("minProperties", 0)
        while len(out) < extra and rng.random() < 0.8:
            out[f"p{len(out)}"] = rand_json(rng, h)
        return out
    return rand_json(rng, h)


def perturb(rng, v, h):
    if isinstance(v, dict) and v and rng.random() < 0.5:
        v = dict(v)
        k = rng.choice(list(v))
        if rng.random() < 0.4:
            v.pop(k)
        else:
            v[k] = perturb(rng, v[k], h)
        return v
    if isinstance(v, list) and v and rng.random() < 0.5:
        v = list(v)
        i = rng.randrange(len(v))
        v[i] = perturb(rng, v[i], h)
        return v
    return rand_json(rng, h) if rng.random() < 0.3 else v


def ajv(batch):
    env = dict(os.environ, NODE_PATH=os.environ.get("NODE_PATH", "/workspace/forge/evaljs/node_modules"))
    p = subprocess.run(["node", os.path.join(HERE, "ajv_batch.js")], input=json.dumps(batch), capture_output=True,
                       text=True, env=env, check=True)
    return json.loads(p.stdout)


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    n = int(args[0]) if args else 1500
    seed = int(args[1]) if len(args) > 1 else 20261129
    rng = random.Random(seed)
    pairs = []
    while len(pairs) < n:
        old = gen_schema(rng)
        if rng.random() < 0.15:  # a shared $defs entry, to exercise $ref
            old = {"$defs": {"x": old}, "type": "object", "properties": {"a": {"$ref": "#/$defs/x"}}}
        new = mutate(rng, old)
        if rng.random() < 0.3:
            new = mutate(rng, new)
        h = hints(old, new)
        insts = []
        for _ in range(220):
            src = rng.choice([old, new])
            v = gen_inst(rng, src, h, src)
            insts.append(perturb(rng, v, h) if rng.random() < 0.3 else v)
        pairs.append({"old": old, "new": new, "instances": insts})
    judged = ajv(pairs)
    c = Counter()
    unsound = []
    rows = []  # (pair, judge rows, result)
    wit_batch, wit_owner = [], []
    for p, j in zip(pairs, judged):
        if j is None:
            c["pairs Ajv could not compile (skipped)"] += 1
            continue
        try:
            res = compare(p["old"], p["new"])
        except SchemaError:
            c["pairs refused by compare (skipped)"] += 1
            continue
        rows.append((p, j, res))
        for b in res.errors:
            c["breaks reported"] += 1
            if b.has_witness:
                c["breaks with a witness"] += 1
                wit_batch.append({"old": p["old"], "new": p["new"], "instances": [b.witness]})
                wit_owner.append(len(rows) - 1)
    wj = ajv(wit_batch)
    verified = set()
    good = 0
    for owner, x in zip(wit_owner, wj):
        if x and x[0][0] and not x[0][1]:
            good += 1
            verified.add(owner)
    for i, (p, j, res) in enumerate(rows):
        c["pairs judged"] += 1
        counter = any(o and not nw for o, nw in j)
        c["pairs with a counterexample among the generated documents"] += counter
        c["pairs where compare reports a break"] += bool(res.errors)
        c["pairs where compare reports only 'unknown'"] += bool(res.unknown and not res.errors)
        c["pairs where compare reports nothing"] += not res.breaks
        if counter and not res.errors:
            if res.unknown:
                c["  counterexample exists, only 'unknown' reported (not silent)"] += 1
            else:
                c["  counterexample exists but NOTHING reported (soundness failure)"] += 1
                unsound.append(p)
        if res.errors:
            if counter:
                c["  break reported, confirmed by a generated document"] += 1
            elif i in verified:
                c["  break reported, confirmed only by its witness"] += 1
            else:
                c["  break reported, NOT confirmed by either (false alarm or weak generator)"] += 1
    c["witnesses valid for old and invalid for new (Ajv)"] = good
    print(f"{n} random schema pairs, 220 documents each (seed {seed}{', with prefixItems and dependentRequired' if NEW else ''})")
    for k, v in c.items():
        print(f"{v:7d}  {k}")
    if unsound:
        json.dump(unsound[:5], open("/tmp/unsound.json", "w"))
        print("unsound examples written to /tmp/unsound.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
