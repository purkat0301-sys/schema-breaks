# Roadmap

Ideas, not promises.

- Done in 0.2.0: `prefixItems`, `dependentRequired`.
- Compare `patternProperties`, `not`, `if`/`then`/`else`, `dependentSchemas`.
- Compare two regular expressions for common simple cases instead of always reporting a break.
- Search harder for witnesses (duplicates for `uniqueItems`, negative multiples for `multipleOf`).
- Satisfiability check of the old schema, to drop false alarms on schemas that accept nothing.
- Remote `$ref` and anchors; OpenAPI documents.
- Evaluate on real API schemas.
