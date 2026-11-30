"""Does a new JSON Schema still accept every document the old one accepted?

``compare(old, new)`` walks both schemas and reports where the new one is
narrower. It never says "compatible" for a keyword it does not understand:
those come back as level ``"unknown"``. For every break it also tries to build
a *witness*: a JSON document that the old schema accepts and the new one
rejects, checked with the ``jsonschema`` library before it is shown.

Constraints the old schema has but this module ignores only make the old
schema look wider than it is, so they can cause an extra report but never a
missed one.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

from jsonschema import Draft202012Validator

__all__ = ["Break", "Result", "compare", "SchemaError"]


class SchemaError(Exception):
    pass


ANNOTATIONS = {"$schema", "$id", "$comment", "title", "description", "default", "examples", "deprecated",
               "readOnly", "writeOnly", "$defs", "definitions", "$anchor"}
HANDLED = {"type", "enum", "const", "properties", "required", "additionalProperties", "items", "minItems",
           "maxItems", "uniqueItems", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
           "minLength", "maxLength", "pattern", "format", "minProperties", "maxProperties", "allOf", "anyOf",
           "oneOf", "$ref", "prefixItems", "dependentRequired"}
ALL_TYPES = ["null", "boolean", "integer", "number", "string", "array", "object"]
DELETE = object()


@dataclass
class Break:
    level: str                     # "break" or "unknown"
    code: str
    where: str                     # instance location, e.g. "/items/price" ("" = the document itself)
    message: str
    witness: Any = None
    has_witness: bool = False
    detail: Any = field(default=None, repr=False, compare=False)  # extra facts for the witness builder

    def as_dict(self) -> dict:
        d = {"level": self.level, "code": self.code, "where": self.where or "/", "message": self.message}
        if self.has_witness:
            d["witness"] = self.witness
        return d


@dataclass
class Result:
    breaks: list[Break] = field(default_factory=list)

    @property
    def errors(self) -> list[Break]:
        return [b for b in self.breaks if b.level == "break"]

    @property
    def unknown(self) -> list[Break]:
        return [b for b in self.breaks if b.level == "unknown"]


# ---------------------------------------------------------------- helpers

def _deref(root: dict, s: Any, seen: tuple = ()) -> Any:
    while isinstance(s, dict) and isinstance(s.get("$ref"), str):
        ref = s["$ref"]
        if not ref.startswith("#"):
            raise SchemaError(f"only local $ref values are supported, got {ref!r}")
        if ref in seen:
            raise SchemaError(f"$ref loop that never reaches a schema: {ref}")
        seen = seen + (ref,)
        target: Any = root
        for part in [p for p in ref[1:].split("/") if p != ""]:
            part = part.replace("~1", "/").replace("~0", "~")
            try:
                target = target[int(part)] if isinstance(target, list) else target[part]
            except (KeyError, IndexError, ValueError, TypeError):
                raise SchemaError(f"cannot resolve {ref!r}") from None
        rest = {k: v for k, v in s.items() if k != "$ref" and k not in ANNOTATIONS}
        s = {"allOf": [target, rest]} if isinstance(target, dict) and rest else target
    return s


def _types(s: dict) -> list[str]:
    t = s.get("type")
    if t is None:
        return list(ALL_TYPES)
    ts = [t] if isinstance(t, str) else list(t)
    if "number" in ts and "integer" not in ts:
        ts.append("integer")
    return ts


def _num(x: Any) -> Fraction:
    return Fraction(str(x))


def _bounds(s: dict):
    """(lo, lo_closed, hi, hi_closed); None = unbounded."""
    lo = hi = None
    lo_c = hi_c = True
    if "minimum" in s:
        lo, lo_c = _num(s["minimum"]), True
    if "exclusiveMinimum" in s and not isinstance(s["exclusiveMinimum"], bool):
        v = _num(s["exclusiveMinimum"])
        if lo is None or v >= lo:
            lo, lo_c = v, False
    if "maximum" in s:
        hi, hi_c = _num(s["maximum"]), True
    if "exclusiveMaximum" in s and not isinstance(s["exclusiveMaximum"], bool):
        v = _num(s["exclusiveMaximum"])
        if hi is None or v <= hi:
            hi, hi_c = v, False
    return lo, lo_c, hi, hi_c


def _deps(s: dict) -> dict[str, set[str]]:
    """dependentRequired as a closure: property -> every property it brings along, directly or through others."""
    raw = s.get("dependentRequired")
    if not isinstance(raw, dict):
        return {}
    out = {k: set(v) for k, v in raw.items() if isinstance(v, list)}
    changed = True
    while changed:
        changed = False
        for k, v in out.items():
            more = set().union(*(out.get(x, set()) for x in v)) - v - {k}
            if more:
                v |= more
                changed = True
    return out


def _position(s: dict, i: int) -> Any:
    """The schema for array position ``i``: prefixItems[i], else items (2020-12)."""
    pre = s.get("prefixItems")
    if isinstance(pre, list) and i < len(pre):
        return pre[i]
    it = s.get("items", True)
    return it if isinstance(it, (dict, bool)) else True


def _jp(*parts: str) -> str:
    return "".join("/" + str(p).replace("~", "~0").replace("/", "~1") for p in parts)


def _valid(schema: Any, inst: Any) -> bool:
    try:
        return Draft202012Validator(schema).is_valid(inst)
    except Exception:  # an unusable schema or an unsupported keyword: no witness
        return False


# ---------------------------------------------------------------- sampling

def sample(root: dict, s: Any, depth: int = 0, want: str | None = None) -> Any:
    """Build one document that (usually) satisfies ``s``. Callers always re-check it."""
    s = _deref(root, s)
    if s is True or s == {}:
        return None if want is None else {"string": "a", "integer": 0, "number": 0, "boolean": True, "null": None,
                                          "array": [], "object": {}}[want]
    if s is False or depth > 6 or not isinstance(s, dict):
        return None
    if "const" in s:
        return copy.deepcopy(s["const"])
    if "enum" in s and s["enum"]:
        return copy.deepcopy(s["enum"][0])
    if s.get("allOf"):
        merged: dict = {k: v for k, v in s.items() if k != "allOf"}
        for m in s["allOf"]:
            m = _deref(root, m)
            if not isinstance(m, dict):
                continue
            for k, v in m.items():
                if k == "properties":
                    merged["properties"] = {**merged.get("properties", {}), **v}
                elif k == "required":
                    merged["required"] = list(dict.fromkeys(merged.get("required", []) + v))
                else:
                    merged.setdefault(k, v)
        return sample(root, merged, depth + 1, want)
    for key in ("anyOf", "oneOf"):
        if s.get(key):
            return sample(root, s[key][0], depth + 1, want)
    ts = _types(s) if want is None else [want]
    if want is None and "type" not in s:
        if "properties" in s or "required" in s:
            ts = ["object"]
        elif "items" in s or "prefixItems" in s:
            ts = ["array"]
        elif any(k in s for k in ("minLength", "maxLength", "pattern")):
            ts = ["string"]
        elif any(k in s for k in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf")):
            ts = ["number"]
        else:
            ts = ["string"]
    t = ts[0]
    if t == "null":
        return None
    if t == "boolean":
        return True
    if t in ("integer", "number"):
        lo, lo_c, hi, hi_c = _bounds(s)
        m = _num(s["multipleOf"]) if s.get("multipleOf") else (Fraction(1) if t == "integer" else None)
        cand = Fraction(0)
        if lo is not None and (cand < lo or (cand == lo and not lo_c)):
            cand = lo if lo_c else lo + (Fraction(1) if m is None else Fraction(0))
        if m:
            k = -(-cand // m)
            cand = k * m
            if lo is not None and not lo_c and cand <= lo:
                cand += m
        elif lo is not None and not lo_c:
            cand = lo + Fraction(1, 2)
        if hi is not None and (cand > hi or (cand == hi and not hi_c)) and lo is not None:
            cand = (lo + hi) / 2 if m is None else cand
        return int(cand) if cand.denominator == 1 else float(cand)
    if t == "string":
        n = max(int(s.get("minLength", 0)), 1 if "maxLength" not in s or s["maxLength"] >= 1 else 0)
        return "a" * n
    if t == "array":
        k = int(s.get("minItems", 0))
        item = s.get("items", True) if isinstance(s.get("items", True), (dict, bool)) else True
        if isinstance(s.get("prefixItems"), list):
            item = None
        if s.get("uniqueItems"):
            return [_distinct(sample(root, item if item is not None else _position(s, i), depth + 1), i) for i in range(k)]
        return [sample(root, item if item is not None else _position(s, i), depth + 1) for i in range(k)]
    if t == "object":
        out = {}
        props = s.get("properties", {})
        need = list(s.get("required", []))
        deps = _deps(s)
        for name in list(need):
            need += [d for d in sorted(deps.get(name, ())) if d not in need]
        for name in need:
            out[name] = sample(root, props.get(name, True), depth + 1)
        for i in range(int(s.get("minProperties", 0)) - len(out)):
            out[f"p{i}"] = None
        return out
    return None


def _distinct(v: Any, i: int) -> Any:
    if isinstance(v, bool) or v is None:
        return v if i == 0 else [i]
    if isinstance(v, (int, float)):
        return v + i
    if isinstance(v, str):
        return v + "b" * i
    if isinstance(v, list):
        return v + [i]
    return {**v, f"u{i}": i} if isinstance(v, dict) else v


def _pool(o: dict, n: dict) -> list[Any]:
    """Scalar candidates built from the numbers and lengths both schemas mention."""
    vals: list[Any] = [0, 1, -1, 0.5, 1.5, "", "a", True, None, [], {}]
    nums: list[Fraction] = []
    for s in (o, n):
        for k in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf"):
            v = s.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                nums.append(_num(v))
        for k in ("minLength", "maxLength"):
            v = s.get(k)
            if isinstance(v, int) and not isinstance(v, bool):
                for d in (-1, 0, 1):
                    if v + d >= 0:
                        vals.append("a" * min(v + d, 2000))
        for k in ("minItems", "maxItems", "minProperties", "maxProperties"):
            v = s.get(k)
            if isinstance(v, int) and not isinstance(v, bool):
                for d in (-1, 0, 1):
                    if v + d >= 0:
                        vals.append(list(range(min(v + d, 200))))
                        vals.append({f"p{i}": 0 for i in range(min(v + d, 200))})
                        vals.append([_distinct("x", i) for i in range(min(v + d, 200))])
    for x in nums:
        for d in (Fraction(0), Fraction(1), Fraction(-1), Fraction(1, 2), Fraction(-1, 2)):
            y = x + d
            vals.append(int(y) if y.denominator == 1 else float(y))
        for k in (2, 3):
            y = x * k
            vals.append(int(y) if y.denominator == 1 else float(y))
    for s in (o, n):
        for e in s.get("enum", []) if isinstance(s.get("enum"), list) else []:
            vals.append(e)
    seen, out = set(), []
    for v in vals:
        key = json.dumps(v, sort_keys=True)
        if key not in seen:
            seen.add(key)
            out.append(v)
    return out


def _child(root: dict, schema: Any, step: Any) -> Any:
    """The old sub-schema for one step of an instance path."""
    schema = _deref(root, schema)
    if not isinstance(schema, dict):
        return True
    if isinstance(step, int):
        return _position(schema, step)
    if step == "*":
        it = schema.get("items", True)
        if it is True and schema.get("allOf"):
            for m in schema["allOf"]:
                c = _child(root, m, step)
                if c is not True:
                    return c
        return it if isinstance(it, (dict, bool)) else True
    props = schema.get("properties", {})
    if step in props:
        return props[step]
    for m in schema.get("allOf", []):
        c = _child(root, m, step)
        if c is not True:
            return c
    return schema.get("additionalProperties", True)


def _embed(root_old: dict, ipath: list, value: Any) -> Any:
    """Document that is valid for the old schema except at ``ipath`` where ``value`` goes."""
    doc: Any = sample(root_old, root_old)
    if not ipath:
        return None if value is DELETE else value
    schema: Any = root_old
    if not isinstance(doc, (dict, list)):
        doc = {} if isinstance(ipath[0], str) and ipath[0] != "*" else []
    cur = doc
    for i, step in enumerate(ipath):
        last = i == len(ipath) - 1
        child = _child(root_old, schema, step)
        if isinstance(step, int):
            if not isinstance(cur, list):
                return None
            while len(cur) <= step:
                cur.append(sample(root_old, _child(root_old, schema, len(cur))))
            if last:
                if value is DELETE:
                    return None
                cur[step] = value
            else:
                if not isinstance(cur[step], (dict, list)):
                    cur[step] = sample(root_old, child)
                    if not isinstance(cur[step], (dict, list)):
                        cur[step] = [] if any(isinstance(x, int) or x == "*" for x in ipath[i + 1:i + 2]) else {}
                cur = cur[step]
        elif step == "*":
            if not isinstance(cur, list):
                return None
            if not cur:
                cur.append(sample(root_old, child))
            if last:
                if value is DELETE:
                    return None
                cur[0] = value
            else:
                if not isinstance(cur[0], (dict, list)):
                    cur[0] = sample(root_old, child)
                cur = cur[0]
        else:
            if not isinstance(cur, dict):
                return None
            if last:
                if value is DELETE:
                    cur.pop(step, None)
                else:
                    cur[step] = value
            else:
                if not isinstance(cur.get(step), (dict, list)):
                    cur[step] = sample(root_old, child)
                    if not isinstance(cur[step], (dict, list)):
                        cur[step] = {}
                cur = cur[step]
        schema = child
    return doc


# ---------------------------------------------------------------- comparison

class _Cmp:
    def __init__(self, old: Any, new: Any):
        self.old, self.new = old, new
        self.out: list[tuple[Break, list, Any, Any, bool]] = []
        self._active: set = set()
        self.depth = 0

    def add(self, level, code, ipath, msg, o, n, delete=False):
        # a negative step is the tail of a tuple: every position from -step-1 on, shown as "/2.."
        where = "".join("/*" if p == "*" else f"/{-p - 1}.." if isinstance(p, int) and p < 0 else "/" + str(p) for p in ipath)
        if ipath and ipath[-1] == "*extra":
            where = where[: -len("/*extra")] + "/<any other property>"
            if code == "nothing-allowed":
                code, msg = "additional-properties-closed", "properties that are not listed are now rejected"
        if code == "nothing-allowed" and ipath and isinstance(ipath[-1], int):
            k = ipath[-1] if ipath[-1] >= 0 else -ipath[-1] - 1
            msg = f"an item at position {k} is no longer allowed" if ipath[-1] >= 0 else f"items from position {k} on are no longer allowed"
        elif code == "nothing-allowed" and ipath and ipath[-1] not in ("*", "*extra"):
            msg = f"'{ipath[-1]}' is no longer allowed"
        b = Break(level, code, where, msg)
        self.out.append((b, list(ipath), o, n, delete))
        return b

    def run(self) -> None:
        self.sub(self.old, self.new, [])

    # o and n are schemas (already dereferenced by the caller or here)
    def sub(self, o: Any, n: Any, ip: list) -> None:
        o = _deref(self.old, o)
        n = _deref(self.new, n)
        key = (id(o), id(n))
        if key in self._active:
            return
        if self.depth > 60:
            self.add("unknown", "too-deep", ip, "the schemas nest too deeply (a recursive $ref?); the rest is not compared", o, n)
            return
        self._active.add(key)
        self.depth += 1
        try:
            self._sub(o, n, ip)
        finally:
            self.depth -= 1
            self._active.discard(key)

    def _sub(self, o: Any, n: Any, ip: list) -> None:
        if n is True or n == {}:
            return
        if o is False or o == n:
            return
        if isinstance(o, dict):
            o = self._sanitize(o, ip, False)
        if isinstance(n, dict):
            n = self._sanitize(n, ip, True)
        if not isinstance(o, (dict, bool)) or not isinstance(n, (dict, bool)):
            raise SchemaError("a schema must be an object or a boolean")
        if n is False:
            self.add("break", "nothing-allowed", ip, "the new schema accepts nothing here", o, n)
            return
        if o is True:
            o = {}
        # union on the old side: every branch has to fit
        for key in ("anyOf", "oneOf"):
            if o.get(key):
                rest = {k: v for k, v in o.items() if k != key}
                for br in o[key]:
                    self.sub({"allOf": [rest, br]} if rest else br, n, ip)
                return
        # intersection on the new side: all parts must hold
        if n.get("allOf"):
            rest = {k: v for k, v in n.items() if k != "allOf"}
            for part in n["allOf"]:
                self.sub(o, part, ip)
            if rest:
                self.sub(o, rest, ip)
            return
        # intersection on the old side: any one member that fits is enough
        if o.get("allOf"):
            rest = {k: v for k, v in o.items() if k != "allOf"}
            members = [rest] + list(o["allOf"]) if rest else list(o["allOf"])
            best = None
            for m in members:
                trial = _Cmp(self.old, self.new)
                trial._active, trial.depth = self._active, self.depth
                trial.sub(m, n, ip)
                if not any(x[0].level == "break" for x in trial.out):
                    self.out += trial.out
                    return
                if best is None or len(trial.out) < len(best):
                    best = trial.out
            self.out += best or []
            return
        if n.get("anyOf") or n.get("oneOf"):
            self._branches(o, n, ip)
            return
        for kw in ("exclusiveMinimum", "exclusiveMaximum"):
            if isinstance(n.get(kw), bool) or isinstance(o.get(kw), bool):
                self.add("unknown", "draft4-exclusive", ip, f"'{kw}' is a boolean (draft 4 style); not compared", o, n)
        for kw in n:
            if kw not in HANDLED and kw not in ANNOTATIONS and n.get(kw) != o.get(kw):
                self.add("unknown", "unsupported-keyword", ip, f"the new schema uses '{kw}', which this tool cannot compare", o, n)
        if self._finite(o, n, ip):
            return
        self._types(o, n, ip)
        self._values(o, n, ip)
        ot, nt = _types(o), _types(n)
        common = [t for t in ot if t in nt]
        if "object" in common:
            self._object(o, n, ip)
        if "array" in common:
            self._array(o, n, ip)
        if "integer" in common or "number" in common:
            self._number(o, n, ip, ot, nt)
        if "string" in common:
            self._string(o, n, ip)

    _SHAPES = {"required": list, "enum": list, "allOf": list, "anyOf": list, "oneOf": list, "properties": dict,
               "minItems": int, "maxItems": int, "minLength": int, "maxLength": int, "minProperties": int,
               "maxProperties": int, "uniqueItems": bool, "pattern": str, "minimum": (int, float),
               "maximum": (int, float), "multipleOf": (int, float), "exclusiveMinimum": (int, float, bool),
               "exclusiveMaximum": (int, float, bool), "prefixItems": list, "dependentRequired": dict}

    def _sanitize(self, s: dict, ip: list, report: bool) -> dict:
        """Drop keywords whose value has the wrong shape (older drafts, typos); say so for the new schema."""
        bad = [k for k, t in self._SHAPES.items() if k in s and (not isinstance(s[k], t) or (t is int and isinstance(s[k], bool)))]
        if not bad:
            return s
        if report:
            for k in bad:
                self.add("unknown", "malformed-keyword", ip, f"the new schema has an unexpected value for '{k}'", s, s)
        return {k: v for k, v in s.items() if k not in bad}

    def _branches(self, o, n, ip):
        key = "anyOf" if n.get("anyOf") else "oneOf"
        rest = {k: v for k, v in n.items() if k != key}
        if len(n[key]) == 1:
            self.sub(o, {"allOf": [rest, n[key][0]]} if rest else n[key][0], ip)
            return
        for br in n[key]:  # old fits if one branch (plus the rest) holds it completely
            trial = _Cmp(self.old, self.new)
            trial._active, trial.depth = self._active, self.depth
            trial.sub(o, {"allOf": [rest, br]} if rest else br, ip)
            if not any(b.level == "break" for b, *_ in trial.out):
                self.out += trial.out
                if key == "oneOf" and len(n[key]) > 1:
                    self.add("unknown", "oneof-overlap", ip, "the new schema uses oneOf; a document matching two branches would be rejected, which this tool does not check", o, n)
                return
        self.add("unknown", f"new-{key}", ip,
                 f"the new schema uses {key}; no single branch covers everything the old schema accepts, "
                 "and a combination of branches is not checked", o, n)

    def _types(self, o, n, ip):
        ot, nt = _types(o), _types(n)
        removed = []
        for t in ot:
            if t in nt:
                continue
            if t == "number" and "integer" in nt:
                self.add("break", "type-narrowed", ip, "numbers are now limited to integers", o, n)
            elif t == "integer" and "number" in ot:
                continue  # reported once, as "number"
            else:
                removed.append(t)
        if removed:
            if len(removed) == 1:
                msg = f"type '{removed[0]}' is no longer accepted"
            elif len(nt) == 1:
                msg = f"only '{nt[0]}' is accepted now"
            else:
                msg = "types no longer accepted: " + ", ".join(removed)
            self.add("break", "type-removed", ip, msg, o, n)

    def _values(self, o, n, ip):
        if "const" in n or "enum" in n:
            if not ("const" in o or "enum" in o):
                self.add("break", "enum-added", ip, "the new schema limits this to a fixed set of values", o, n)

    def _finite(self, o, n, ip) -> bool:
        """Old schema lists its values: check each one against the new schema exactly."""
        if "const" not in o and "enum" not in o:
            return False
        vals = [o["const"]] if "const" in o else o["enum"]
        old_s, new_s = self._standalone(self.old, o), self._standalone(self.new, n)
        for v in vals:
            if _valid(old_s, v) and not _valid(new_s, v):
                self.add("break", "enum-removed", ip, f"value {json.dumps(v)} is no longer allowed", {"const": v}, n)
        return True

    @staticmethod
    def _standalone(root: Any, sub: Any) -> Any:
        """A sub-schema that still resolves its local $refs."""
        if isinstance(sub, dict) and isinstance(root, dict):
            extra = {k: root[k] for k in ("$defs", "definitions") if k in root and k not in sub}
            return {**sub, **extra} if extra else sub
        return sub

    def _object(self, o, n, ip):
        op, np_ = o.get("properties", {}), n.get("properties", {})
        if "patternProperties" in n and n.get("patternProperties") != o.get("patternProperties"):
            self.add("unknown", "unsupported-keyword", ip, "the new schema uses patternProperties, which this tool cannot compare", o, n)
        o_add = o.get("additionalProperties", True)
        n_add = n.get("additionalProperties", True)
        for name in list(dict.fromkeys(list(op) + list(np_))):
            os_ = op.get(name, o_add)
            ns_ = np_.get(name, n_add)
            before = len(self.out)
            self.sub(os_, ns_, ip + [name])
            if n_add is False and name not in np_ and len(self.out) > before:
                pass
        if "patternProperties" not in o and "patternProperties" not in n:
            self.sub(o_add, n_add, ip + ["*extra"])
        for name in n.get("required", []):
            if name not in o.get("required", []):
                self.add("break", "required-added", ip + [name], f"property '{name}' is now required", o, n, delete=True)
        od, req_o = _deps(o), set(o.get("required", []))
        for trigger, needed in n.get("dependentRequired", {}).items():
            if op.get(trigger) is False or (trigger not in op and o_add is False and "patternProperties" not in o):
                continue  # the old schema never lets the trigger appear
            for name in needed if isinstance(needed, list) else []:
                if name == trigger or name in req_o or name in od.get(trigger, set()):
                    continue
                if name in n.get("required", []):
                    continue  # already reported as required-added
                b = self.add("break", "dependent-required", ip,
                             f"when '{trigger}' is present, '{name}' is now required", o, n)
                b.detail = (trigger, name)
        lo_o, lo_n = o.get("minProperties", 0), n.get("minProperties", 0)
        if lo_n > lo_o:
            self.add("break", "min-properties", ip, f"minProperties went from {lo_o} to {lo_n}", o, n)
        if "maxProperties" in n and ("maxProperties" not in o or n["maxProperties"] < o["maxProperties"]):
            self.add("break", "max-properties", ip, f"maxProperties is now {n['maxProperties']}", o, n)

    def _array(self, o, n, ip):
        for kw in ("contains", "unevaluatedItems"):
            if kw in n and n.get(kw) != o.get(kw):
                self.add("unknown", "unsupported-keyword", ip, f"the new schema uses '{kw}', which this tool cannot compare", o, n)
        oi, ni = o.get("items", True), n.get("items", True)
        op_, np2 = o.get("prefixItems"), n.get("prefixItems")
        if isinstance(oi, list) or isinstance(ni, list):
            if oi != ni:
                self.add("unknown", "tuple-items", ip, "tuple-style 'items' arrays (before 2020-12) are not compared", o, n)
        elif isinstance(op_, list) or isinstance(np2, list):
            k = max(len(op_) if isinstance(op_, list) else 0, len(np2) if isinstance(np2, list) else 0)
            for i in range(k):  # position by position, then everything after the longer prefix
                self.sub(_position(o, i), _position(n, i), ip + [i])
            self.sub(_position(o, k), _position(n, k), ip + [-k - 1])
        else:
            self.sub(oi, ni, ip + ["*"])
        if n.get("minItems", 0) > o.get("minItems", 0):
            self.add("break", "min-items", ip, f"minItems went from {o.get('minItems', 0)} to {n['minItems']}", o, n)
        if "maxItems" in n and ("maxItems" not in o or n["maxItems"] < o["maxItems"]):
            self.add("break", "max-items", ip, f"maxItems is now {n['maxItems']}", o, n)
        if n.get("uniqueItems") and not o.get("uniqueItems"):
            self.add("break", "unique-items", ip, "items must now be unique", o, n)

    def _number(self, o, n, ip, ot, nt):
        olo, olc, ohi, ohc = _bounds(o)
        nlo, nlc, nhi, nhc = _bounds(n)
        if nlo is not None and (olo is None or nlo > olo or (nlo == olo and olc and not nlc)):
            self.add("break", "min-raised", ip, "the lower bound is higher or stricter", o, n)
        if nhi is not None and (ohi is None or nhi < ohi or (nhi == ohi and ohc and not nhc)):
            self.add("break", "max-lowered", ip, "the upper bound is lower or stricter", o, n)
        if n.get("multipleOf"):
            mn = _num(n["multipleOf"])
            mo = _num(o["multipleOf"]) if o.get("multipleOf") else (Fraction(1) if ot == ["integer"] else None)
            if mo is None or (mo / mn).denominator != 1:
                self.add("break", "multiple-of", ip, f"values must now be a multiple of {n['multipleOf']}", o, n)

    def _string(self, o, n, ip):
        if n.get("minLength", 0) > o.get("minLength", 0):
            self.add("break", "min-length", ip, f"minLength went from {o.get('minLength', 0)} to {n['minLength']}", o, n)
        if "maxLength" in n and ("maxLength" not in o or n["maxLength"] < o["maxLength"]):
            self.add("break", "max-length", ip, f"maxLength is now {n['maxLength']}", o, n)
        if "pattern" in n and n["pattern"] != o.get("pattern"):
            self.add("break", "pattern", ip, "the new schema has a different or new pattern", o, n)
        if "format" in n and n["format"] != o.get("format"):
            self.add("unknown", "format", ip, f"the new schema sets format '{n['format']}'; formats are only checked by some validators", o, n)


def compare(old: Any, new: Any) -> Result:
    """Compare two parsed JSON Schemas. See the module docstring."""
    for name, s in (("old", old), ("new", new)):
        if not isinstance(s, (dict, bool)):
            raise SchemaError(f"the {name} schema must be a JSON object or a boolean")
    c = _Cmp(old, new)
    c.run()
    res = Result()
    seen = set()
    for b, ip, o, n, delete in c.out:
        k = (b.level, b.code, b.where, b.message)
        if k in seen:
            continue
        seen.add(k)
        if b.level == "break":
            _witness(b, old, new, ip, o, n, delete)
        res.breaks.append(b)
    return res


_EXPECT = {
    "type-removed": {"type"}, "type-narrowed": {"type"}, "enum-removed": {"enum", "const"},
    "enum-added": {"enum", "const"}, "required-added": {"required"},
    "nothing-allowed": {"additionalProperties", "false schema", "not", None},
    "additional-properties-closed": {"additionalProperties", None},
    "min-raised": {"minimum", "exclusiveMinimum"}, "max-lowered": {"maximum", "exclusiveMaximum"},
    "multiple-of": {"multipleOf"}, "min-length": {"minLength"}, "max-length": {"maxLength"},
    "pattern": {"pattern"}, "min-items": {"minItems"}, "max-items": {"maxItems"},
    "unique-items": {"uniqueItems"}, "dependent-required": {"dependentRequired"}, "min-properties": {"minProperties"}, "max-properties": {"maxProperties"},
}


def _flat(e):
    yield e
    for c in e.context or []:
        yield from _flat(c)


def _at(path: list, ip: list) -> bool:
    """Does an error at ``path`` sit where the break says (``*`` = any array index)?"""
    if len(path) != len(ip):
        return False
    return all(a == b or (b == "*" and isinstance(a, int)) for a, b in zip(path, ip))


def _fails_there(new: Any, doc: Any, code: str, ip: list) -> bool:
    want = _EXPECT.get(code)
    loc = ip[:-1] if code == "required-added" or (ip and ip[-1] == "zz_extra") else ip
    try:
        errors = list(Draft202012Validator(new).iter_errors(doc))
    except Exception:
        return False
    tail = code == "nothing-allowed" and ip and isinstance(ip[-1], int)  # items: false reports at the array
    for top in errors:
        for e in _flat(top):
            if _at(list(e.absolute_path), loc) and (want is None or e.validator in want):
                return True
            if tail and e.validator == "items" and _at(list(e.absolute_path), ip[:-1]):
                return True
    return False


def _witness(b: Break, old: Any, new: Any, ip: list, o: Any, n: Any, delete: bool) -> None:
    o = _deref(old, o) if isinstance(o, dict) else o
    n = _deref(new, n) if isinstance(n, dict) else n
    cands: list[Any] = []
    ip = ["zz_extra" if p == "*extra" else (-p - 1 if isinstance(p, int) and p < 0 else p) for p in ip]
    if delete:
        cands = [DELETE]
    else:
        osub = o if isinstance(o, dict) else {}
        nsub = n if isinstance(n, dict) else {}
        if b.code == "type-removed":
            for t in ALL_TYPES:
                if t not in _types(nsub):
                    cands.append(sample(old, osub, 0, t))
        if b.code == "dependent-required" and b.detail:
            trigger, name = b.detail
            base = sample(old, osub, 0, "object") if "object" in _types(osub) else None
            if isinstance(base, dict):
                props = osub.get("properties", {}) if isinstance(osub.get("properties"), dict) else {}
                base[trigger] = sample(old, props.get(trigger, True))
                for d in sorted(_deps(osub).get(trigger, ())):
                    base.setdefault(d, sample(old, props.get(d, True)))
                base.pop(name, None)
                cands.append(base)
        cands.append(sample(old, osub))
        cands += _pool(osub, nsub)
    for v in cands:
        doc = _embed(old, ip, v)
        if doc is None and ip:
            continue
        if _valid(old, doc) and _fails_there(new, doc, b.code, ip):
            b.witness, b.has_witness = doc, True
            return
