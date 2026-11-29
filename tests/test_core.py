import pytest

from schema_breaks import SchemaError, compare


def codes(old, new):
    return sorted((b.code, b.where) for b in compare(old, new).errors)


def test_identical_schemas_are_compatible():
    s = {"type": "object", "required": ["a"], "properties": {"a": {"type": "integer", "minimum": 1}}}
    assert compare(s, s).breaks == []


def test_widening_is_compatible():
    old = {"type": "object", "required": ["a", "b"], "properties": {"a": {"type": "integer", "minimum": 5}}}
    new = {"type": "object", "required": ["a"], "properties": {"a": {"type": "number", "minimum": 0}}}
    assert compare(old, new).breaks == []


def test_required_added_with_witness():
    old = {"type": "object", "properties": {"a": {"type": "string"}}}
    new = {**old, "required": ["a"]}
    r = compare(old, new)
    assert [(b.code, b.where) for b in r.errors] == [("required-added", "/a")]
    assert r.errors[0].witness == {}


def test_type_changes():
    assert codes({"type": "integer"}, {"type": "string"}) == [("type-removed", "")]
    assert codes({"type": "number"}, {"type": "integer"}) == [("type-narrowed", "")]
    assert codes({"type": "integer"}, {"type": "number"}) == []
    assert codes({"type": "string"}, {"type": ["string", "null"]}) == []
    assert codes({}, {"type": "string"}) == [("type-removed", "")]


def test_enum():
    assert codes({"enum": ["a", "b"]}, {"enum": ["a", "b", "c"]}) == []
    r = compare({"enum": ["a", "b"]}, {"enum": ["a"]})
    assert [(b.code, b.witness) for b in r.errors] == [("enum-removed", "b")]
    assert codes({"type": "string"}, {"enum": ["a"]}) == [("enum-added", "")]


def test_enum_values_the_old_schema_never_allowed_are_ignored():
    assert codes({"type": "integer", "enum": [1, 1.5]}, {"enum": [1]}) == []


def test_bounds_and_lengths():
    base = {"type": "number", "minimum": 0, "maximum": 10}
    assert codes(base, {**base, "minimum": 1}) == [("min-raised", "")]
    assert codes(base, {**base, "maximum": 9}) == [("max-lowered", "")]
    assert codes(base, {**base, "minimum": -1, "maximum": 11}) == []
    assert codes(base, {**base, "minimum": None, "exclusiveMinimum": 0}) == [("min-raised", "")]
    s = {"type": "string", "minLength": 1, "maxLength": 5}
    assert codes(s, {**s, "maxLength": 4}) == [("max-length", "")]
    assert codes(s, {**s, "minLength": 2}) == [("min-length", "")]


def test_multiple_of():
    assert codes({"type": "number"}, {"type": "number", "multipleOf": 2}) == [("multiple-of", "")]
    assert codes({"type": "integer", "multipleOf": 6}, {"type": "integer", "multipleOf": 3}) == []
    assert codes({"type": "integer", "multipleOf": 3}, {"type": "integer", "multipleOf": 6}) == [("multiple-of", "")]
    assert codes({"type": "integer"}, {"type": "integer", "multipleOf": 1}) == []


def test_objects():
    old = {"type": "object", "properties": {"a": {"type": "string"}}}
    assert codes(old, {**old, "additionalProperties": False}) == [("additional-properties-closed", "/<any other property>")]
    assert codes(old, {"type": "object", "properties": {"a": {"type": "string"}, "b": {"type": "string"}}}) == [("type-removed", "/b")]
    assert codes({"type": "object", "properties": {"b": {"type": "string"}}}, {"type": "object", "properties": {}, "additionalProperties": False}) == [
        ("additional-properties-closed", "/<any other property>"), ("nothing-allowed", "/b")]


def test_arrays():
    old = {"type": "array", "items": {"type": "integer"}}
    assert codes(old, {**old, "minItems": 1}) == [("min-items", "")]
    assert codes(old, {**old, "maxItems": 3}) == [("max-items", "")]
    assert codes(old, {**old, "uniqueItems": True}) == [("unique-items", "")]
    assert codes(old, {"type": "array", "items": {"type": "string"}}) == [("type-removed", "/*")]
    r = compare(old, {"type": "array", "items": {"type": "string"}})
    assert r.errors[0].witness == [0]


def test_refs_and_defs():
    old = {"$defs": {"n": {"type": "integer"}}, "type": "object", "properties": {"a": {"$ref": "#/$defs/n"}}}
    new = {"$defs": {"n": {"type": "string"}}, "type": "object", "properties": {"a": {"$ref": "#/$defs/n"}}}
    assert codes(old, new) == [("type-removed", "/a")]
    assert compare(old, old).breaks == []


def test_recursive_ref_terminates():
    s = {"$defs": {"t": {"type": "object", "properties": {"kids": {"type": "array", "items": {"$ref": "#/$defs/t"}}}}}, "$ref": "#/$defs/t"}
    assert compare(s, s).breaks == []
    t = {"$defs": {"t": {"type": "object", "properties": {"kids": {"type": "array", "items": {"$ref": "#/$defs/t"}}, "x": {"type": "string"}}}}, "$ref": "#/$defs/t"}
    assert compare(s, t).errors != []


def test_ref_siblings_are_and_ed():
    old = {"$defs": {"x": {"type": "array", "items": {"type": "boolean"}}}, "properties": {"a": {"$ref": "#/$defs/x"}}}
    new = {"$defs": {"x": {"type": "array", "items": {"type": "boolean"}}}, "properties": {"a": {"$ref": "#/$defs/x", "items": {"type": "number"}}}}
    assert compare(old, new).errors


def test_remote_ref_is_refused():
    with pytest.raises(SchemaError):
        compare({"$ref": "http://example.com/x.json"}, {})


def test_unsupported_keyword_is_unknown_not_compatible():
    r = compare({"type": "string"}, {"type": "string", "not": {"const": "x"}})
    assert not r.errors and [b.code for b in r.unknown] == ["unsupported-keyword"]
    r = compare({"type": "string", "not": {"const": "x"}}, {"type": "string", "not": {"const": "x"}})
    assert r.breaks == []


def test_format_is_unknown():
    r = compare({"type": "string"}, {"type": "string", "format": "email"})
    assert [b.code for b in r.unknown] == ["format"] and not r.errors


def test_pattern():
    assert codes({"type": "string"}, {"type": "string", "pattern": "^a"}) == [("pattern", "")]
    assert compare({"type": "string", "pattern": "^a"}, {"type": "string", "pattern": "^a"}).breaks == []


def test_union_in_old_every_branch_must_fit():
    old = {"anyOf": [{"type": "string"}, {"type": "integer"}]}
    assert codes(old, {"type": ["string", "integer"]}) == []
    assert codes(old, {"type": "string"}) == [("type-removed", "")]


def test_union_in_new_one_branch_covering_is_enough():
    new = {"anyOf": [{"type": "string"}, {"type": "integer"}]}
    assert compare({"type": "string"}, new).breaks == []
    r = compare({"type": "boolean"}, new)
    assert [b.code for b in r.breaks] == ["new-anyOf"] and r.breaks[0].level == "unknown"


def test_allof_in_new_needs_all_parts():
    new = {"allOf": [{"type": "integer"}, {"minimum": 3}]}
    assert codes({"type": "integer", "minimum": 5}, new) == []
    assert codes({"type": "integer", "minimum": 1}, new) == [("min-raised", "")]


def test_allof_in_old_any_member_may_cover():
    old = {"allOf": [{"type": "integer"}, {"minimum": 3}]}
    assert codes(old, {"type": "integer"}) == []
    assert codes(old, {"minimum": 2}) == []


def test_boolean_schemas():
    assert compare(False, {"type": "string"}).breaks == []
    assert compare({"type": "string"}, True).breaks == []
    assert [b.code for b in compare(True, False).errors] == ["nothing-allowed"]


def test_malformed_keyword_is_reported():
    r = compare({}, {"required": True})
    assert [b.code for b in r.unknown] == ["malformed-keyword"]


def test_witness_is_verified():
    from jsonschema import Draft202012Validator as V
    old = {"type": "object", "required": ["id"], "properties": {"id": {"type": "integer"}, "tags": {"type": "array", "items": {"type": "string"}}}}
    new = {"type": "object", "required": ["id"], "properties": {"id": {"type": "integer", "minimum": 1}, "tags": {"type": "array", "items": {"type": "string", "maxLength": 3}}}}
    for b in compare(old, new).errors:
        assert b.has_witness
        assert V(old).is_valid(b.witness) and not V(new).is_valid(b.witness)


def test_bad_schema_value():
    with pytest.raises(SchemaError):
        compare([], {})
