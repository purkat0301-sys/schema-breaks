# Changelog

## 0.1.0 - 2026-11-29

- `compare(old, new)` and the `schema-breaks OLD NEW` command: list the changes that make a JSON Schema narrower, each with a witness document checked by `jsonschema`.
- Supported: type, enum/const, properties, required, additionalProperties, items, array and string and number bounds, multipleOf, pattern, min/maxProperties, allOf/anyOf/oneOf, local $ref.
- Anything else is reported as `unknown`; `--strict` turns that into exit 1.
- Checked against the JSON-Schema-Test-Suite labels and 8,000 random schema pairs judged by Ajv. See docs/EVAL.md.
