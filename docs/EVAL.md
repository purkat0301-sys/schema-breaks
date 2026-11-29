# How schema-breaks was checked

The numbers are copied from [eval-output.txt](eval-output.txt), the saved output of [`eval/suite_eval.py`](../eval/suite_eval.py) and [`eval/synth_eval.py`](../eval/synth_eval.py). The judge for validity is Ajv 8.20 (draft 2020-12, formats off); the tool itself uses `jsonschema` to verify witnesses, so Ajv is the independent one.

## 1. JSON-Schema-Test-Suite labels

The suite (MIT, kept outside this repo) has 613 schema groups, each with test documents the suite's authors marked valid or invalid. Those labels were not written by this project.

| comparison | expectation | result |
|---|---|---|
| `compare(S, S)` | nothing reported | 494 of 494 non-refused groups report nothing |
| `compare(S, true)` | no break (nothing is narrower than `true`) | 0 breaks |
| `compare(true, S)` where the suite has a document S rejects | a break or an `unknown`, never silence | 372 groups: 195 break, 177 `unknown`, **0 silent** |
| witnesses from `compare(true, S)` | `true` accepts, S rejects (Ajv) | 280 of 283 |

119 groups were refused (a `$ref` to another document or an anchor). 0 crashes. The 3 witnesses Ajv does not confirm are all the suite's `required` group with `__proto__`, `toString` and `constructor`: the witness is `{}`, and Ajv counts inherited JavaScript properties as present. It is a judge quirk.

177 `unknown` is a large share: many suite groups test keywords this tool does not compare (`not`, `if`, `contains`, `unevaluated*`, `$dynamicRef`, formats). That is the intended behaviour, not a result to be proud of.

## 2. Random schema pairs

`synth_eval.py` generates a random base schema (objects, arrays, strings, numbers, enums, `allOf`/`anyOf`, sometimes a `$ref`), edits it at a random place (type, bounds, enum, required, properties, `additionalProperties`, lengths, items, `multipleOf`, pattern, uniqueness, wrapping in `anyOf`/`allOf`; sometimes twice), generates 220 documents from both schemas and perturbed copies, and asks Ajv which are valid under each. A *counterexample* is a document valid for the old schema and invalid for the new.

| | seed 20261129 | seed 7 |
|---|---|---|
| pairs judged (Ajv could not compile 33 and 27) | 3,967 | 3,973 |
| pairs with a counterexample | 1,068 | 1,121 |
| pairs where `compare` reports a break | 1,039 | 1,083 |
| counterexample but **nothing** reported | **0** | **0** |
| counterexample, only `unknown` reported | 134 | 134 |
| break confirmed by a generated document | 934 | 987 |
| break confirmed only by its witness | 18 | 21 |
| break **not** confirmed by either | 87 | 75 |
| witnesses valid for old and invalid for new (Ajv) | 1,143 of 1,143 | 1,135 of 1,135 |

"0 silent" means the generator found no counterexample the tool missed. It does not prove there is none: a generator can be weak.

The unconfirmed breaks are false alarms or breaks the generator and witness builder did not reach, and this run cannot tell them apart. I read 11 of the 15 unconfirmed pairs in an earlier 800-pair run: 8 were false alarms (old schemas that accept nothing, such as an `allOf` of an object and a string, or `type: integer` with `enum: [1.5]`; one case where a sibling `allOf` member excludes the type the tool assumed) and 2 were real breaks that neither the generator nor the witness builder found (`uniqueItems` added to an untyped schema; a `multipleOf` schema given an enum). The other 4 I did not read.

## What this does not cover

- Only the keywords listed in the README. Everything else is `unknown`, and I did not measure how often real-world schemas hit that.
- The generator is mine and small: no `patternProperties`, `not`, `if`, `format`, `dependent*`, tuple `items`.
- No real-world API schemas were evaluated, so the false-alarm rate on real schemas is not known.
- Draft-04 style booleans for `exclusiveMinimum`, remote `$ref` and anchors are not supported.
- The old schema is not checked for being satisfiable.

## First-run failures and what changed

1. The first suite run had 10 groups where `compare(true, S)` was **silent** (nested `anyOf`/`oneOf`, `$recursiveRef`, `unevaluatedItems`): an `unknown` found inside a trial comparison was dropped when the trial found no break. Fixed so trial results are passed up.
2. That fix made identical schemas report `unknown` for their own nested keywords (`compare(S, S)` reporting nothing fell from 477 to 434 groups). Fixed with a "same schema, nothing to compare" shortcut (back to 494).
3. 3 crashes on draft-3 style `required: true`. Keywords with a value of the wrong shape are now dropped and reported as `malformed-keyword`; my first fix missed the case where the old schema was `true`.
4. Early witnesses were accepted if the new schema rejected them for *any* reason (a `maxLength` witness was rejected because another property had the wrong type). A witness now counts only if the new schema rejects it at the break's own location with the matching keyword.
5. A `required` break inside `items` had no witness because the embedded item lacked its own required property. The builder now fills ancestors from the old sub-schema.
6. `{}` to `{type: string}` printed five separate "type removed" lines; they are now one.
7. The random run showed old schemas with a finite `enum` being compared by type. The old values are now checked one by one against the new schema, and values the old schema never allowed are ignored.
8. `$ref` siblings were overriding the target's keywords. In 2019+ they are and-ed. Fixed.
9. The pool of witness candidates still misses some real breaks (see above); not fixed.
