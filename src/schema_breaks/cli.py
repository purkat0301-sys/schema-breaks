from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .core import SchemaError, compare


def _load(path: str):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        raise SchemaError(f"{path}: {exc}") from exc


def _short(v, n=40):
    if isinstance(v, str) and len(v) > n:
        return f"{v[:12]}... ({len(v)} characters)"
    if isinstance(v, list):
        return [_short(x) for x in v[:5]] + (["..."] if len(v) > 5 else [])
    if isinstance(v, dict):
        return {k: _short(x) for k, x in v.items()}
    return v


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="schema-breaks", description="Does the new JSON Schema still accept everything the old one accepted?")
    p.add_argument("old", help="old schema (JSON file)")
    p.add_argument("new", help="new schema (JSON file)")
    p.add_argument("--format", choices=("text", "json"), default="text")
    p.add_argument("--strict", action="store_true", help="exit 1 also when something could not be checked")
    p.add_argument("--version", action="version", version=f"schema-breaks {__version__}")
    args = p.parse_args(argv)
    try:
        res = compare(_load(args.old), _load(args.new))
    except SchemaError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps([b.as_dict() for b in res.breaks], indent=2))
    else:
        for b in res.breaks:
            tag = "BREAK  " if b.level == "break" else "UNKNOWN"
            print(f"{tag} {b.where or '/'}  {b.message}  [{b.code}]")
            if b.has_witness:
                print(f"        old accepts, new rejects: {json.dumps(_short(b.witness))}")
        nb, nu = len(res.errors), len(res.unknown)
        if nb or nu:
            print(f"{nb} breaking change(s), {nu} thing(s) that could not be checked")
        else:
            print("compatible: the new schema accepts everything the old one accepts")
    if res.errors or (args.strict and res.unknown):
        return 1
    return 0
