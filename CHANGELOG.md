# Changelog

## 0.2.0 - 2026-11-30

- `prefixItems` is compared position by position, then the tail after the longer prefix (`items`). Breaks inside a tuple point at the position (`/1`) or at the tail (`/2..`), with witnesses.
- `dependentRequired` is compared: a new dependency is a break (`dependent-required`) unless the old schema already implies it through `required` or a chain of its own dependencies, or never allows the trigger property. The witness has the trigger and lacks the dependency.
- Samples of the old schema now respect its `dependentRequired` and `prefixItems`.
- Measured: JSON-Schema-Test-Suite re-run (0 silent; 209 breaks, 163 unknown) and 4,000 new random pairs with both keywords, seed 20261130 run once (0 silent, 1,064 of 1,064 witnesses confirmed by Ajv). See docs/EVAL.md section 3.
- 18 new tests (46 in total).

## 0.1.0 - 2026-11-29

- `compare(old, new)` and the `schema-breaks OLD NEW` command: list the changes that make a JSON Schema narrower, each with a witness document checked by `jsonschema`.
- Supported: type, enum/const, properties, required, additionalProperties, items, array and string and number bounds, multipleOf, pattern, min/maxProperties, allOf/anyOf/oneOf, local $ref.
- Anything else is reported as `unknown`; `--strict` turns that into exit 1.
- Checked against the JSON-Schema-Test-Suite labels and 8,000 random schema pairs judged by Ajv. See docs/EVAL.md.
