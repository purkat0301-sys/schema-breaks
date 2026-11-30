> **You rename a field's type, add a `required`, or shrink an enum in your API's JSON Schema. Which of your existing clients' payloads will the new schema reject?**
> schema-breaks compares the old and new schema and lists each change that makes the new one narrower, with a real JSON document the old schema accepts and the new one rejects.

<div align="center">

# schema-breaks

**Is this JSON Schema change backward compatible? Here is the document that breaks.**

[![CI](https://github.com/purkat0301-sys/schema-breaks/actions/workflows/ci.yml/badge.svg)](https://github.com/purkat0301-sys/schema-breaks/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](pyproject.toml)

<img src="docs/check.svg" alt="schema-breaks on two versions of an order schema: type change, maxLength, enum value removed, integer-only total, required qty, minItems, new required currency, closed additionalProperties, each with a witness document" width="900">

<sub>Real output on the two made-up schemas in <a href="examples">examples/</a>. Made with <a href="https://github.com/purkat0301-sys/readme-shots">readme-shots</a>.</sub>

</div>

---

## Why

A schema change is "backward compatible" when every document the old schema accepted is still accepted. Reading a diff by eye misses things (`minimum` that went from 0 to 1 deep inside `items`). schema-breaks walks both schemas, reports where the new one is narrower, and tries to build a **witness**: a JSON document valid under the old schema and invalid under the new one, checked with `jsonschema` before it is printed.

## Quick start

```bash
pip install git+https://github.com/purkat0301-sys/schema-breaks

schema-breaks old.schema.json new.schema.json            # exit 1 if any breaking change
schema-breaks old.schema.json new.schema.json --strict   # exit 1 also for things it could not check
schema-breaks old.schema.json new.schema.json --format json
```

```python
import json
from schema_breaks import compare

result = compare(json.load(open("old.json")), json.load(open("new.json")))
for b in result.errors:                  # level "break"
    print(b.code, b.where, b.message, b.witness if b.has_witness else None)
print(len(result.unknown), "things could not be checked")
```

Exit codes: 0 compatible, 1 breaking changes (or, with `--strict`, unknowns), 2 unreadable input.

## What it checks

`type`, `enum` / `const`, `properties`, `required`, `additionalProperties`, `items`, `minItems` / `maxItems`, `uniqueItems`, `minimum` / `maximum` and the exclusive forms, `multipleOf`, `minLength` / `maxLength`, `pattern`, `minProperties` / `maxProperties`, `allOf` / `anyOf` / `oneOf`, and local `$ref` (recursive ones too).

New in 0.2.0:

- **`prefixItems`** (tuples): compared position by position, then everything after the longer prefix. A closed tail is reported as `items from position 2 on are no longer allowed`, at `/2..`.
- **`dependentRequired`**: `when 'a' is present, 'b' is now required`, unless the old schema already brought `b` along (through `required` or a chain of its own dependencies), or never allowed `a`.

**It does not guess.** Keywords it cannot compare (`not`, `if` / `then`, `patternProperties`, `contains`, `dependentSchemas`, `unevaluated*`, pre-2020 tuple `items` arrays), `format`, an `anyOf` in the new schema that no single branch covers, and malformed values come back as level `unknown`, never as "compatible". A changed `pattern` is always reported as a break, because comparing two regular expressions is not attempted.

Semantics are JSON Schema 2020-12 (`$ref` siblings are and-ed with the target). Constraints in the *old* schema that this tool ignores can only make it report an extra break, never miss one. It does not check whether the old schema is satisfiable: if the old schema accepts nothing, any change is compatible, and this tool may still report breaks.

## How it was checked

Two checks, judged by [Ajv](https://github.com/ajv-validator/ajv) (a different validator from the one used inside the tool) and by the JSON-Schema-Test-Suite's own valid/invalid labels.

<div align="center">
<img src="docs/eval.svg" alt="Evaluation excerpt: 613 suite groups, 0 silent, 0 crashes; 4000 random pairs with 0 counterexamples missed and 1143 of 1143 witnesses confirmed by Ajv" width="760">
</div>

- **Test suite labels (613 schema groups).** For every group, comparing the schema with `true` ("accept everything") must report no break, and comparing `true` with the schema must report a break or an `unknown` whenever the suite has a document the schema rejects. Result in 0.2.0: 209 breaks, 163 `unknown` (0.1.0: 195 and 177), **0 silent**, 0 crashes. 119 groups were refused (remote or anchor `$ref`). 341 of 344 witnesses were confirmed by Ajv; the other 3 are one group about property names like `toString`, where Ajv treats inherited JavaScript properties as present.
- **Random schema pairs (4,000 at seed 20261129, 4,000 at seed 7).** A random schema is edited at a random place and 220 documents are generated per pair. **0 pairs had a counterexample with nothing reported** (134 and 134 had only `unknown`). Every witness (1,143 and 1,135) was valid for the old and invalid for the new schema in Ajv.
- **Tuples and dependencies (0.2.0, 4,000 new pairs at seed 20261130, run once).** The generator and editor also produce `prefixItems` and `dependentRequired`. 0 pairs with a counterexample and nothing reported (119 had only `unknown`); 1,064 of 1,064 witnesses confirmed by Ajv; 89 of 986 pairs with a break had no confirmation. The two 0.1.0 runs above give the same numbers with 0.2.0.
- **False alarms are not zero.** About 7 to 8% of the pairs with a reported break (87 of 1,039; 75 of 1,083) had no counterexample from the generator and no confirmed witness. In the sample I read, most were old schemas that accept nothing. Limits and the first-run failures: [docs/EVAL.md](docs/EVAL.md).

## Other tools

Found by GitHub search on 2026-11-29, not run: [getsentry/json-schema-diff](https://github.com/getsentry/json-schema-diff) ("Diff changes between JSON schemas"). I did not compare behaviour; schema-breaks differs in that it prints a witness document for each break and says "unknown" instead of guessing.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). MIT licensed.
