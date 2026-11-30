from schema_breaks import compare


def errs(old, new):
    return [(b.code, b.where) for b in compare(old, new).errors]


def witness(old, new):
    r = compare(old, new)
    assert r.errors and r.errors[0].has_witness
    return r.errors[0].witness


OBJ = {"type": "object", "properties": {"a": {"type": "string"}, "b": {"type": "string"}, "c": {}}}


# ---- dependentRequired

def test_new_dependency_is_a_break_with_witness():
    new = {**OBJ, "dependentRequired": {"a": ["b"]}}
    r = compare(OBJ, new)
    assert [(b.code, b.message) for b in r.errors] == [("dependent-required", "when 'a' is present, 'b' is now required")]
    assert witness(OBJ, new) == {"a": "a"}


def test_dependency_already_implied_by_old_chain():
    old = {**OBJ, "dependentRequired": {"a": ["b"], "b": ["c"]}}
    assert compare(old, {**OBJ, "dependentRequired": {"a": ["c"]}}).breaks == []


def test_dependency_on_an_always_required_property():
    old = {**OBJ, "required": ["b"]}
    assert compare(old, {**old, "dependentRequired": {"a": ["b"]}}).breaks == []


def test_dependency_removed_or_loosened_is_fine():
    old = {**OBJ, "dependentRequired": {"a": ["b", "c"]}}
    assert compare(old, {**OBJ, "dependentRequired": {"a": ["b"]}}).breaks == []
    assert compare(old, OBJ).breaks == []


def test_trigger_the_old_schema_never_allows():
    old = {"type": "object", "properties": {"x": {}}, "additionalProperties": False}
    assert compare(old, {**old, "dependentRequired": {"a": ["b"]}}).breaks == []
    old2 = {"type": "object", "properties": {"a": False}}
    assert compare(old2, {**old2, "dependentRequired": {"a": ["b"]}}).breaks == []


def test_new_required_is_reported_once():
    new = {**OBJ, "required": ["b"], "dependentRequired": {"a": ["b"]}}
    assert errs(OBJ, new) == [("required-added", "/b")]


def test_dependency_inside_an_untyped_tuple_position():
    old = {"type": "array", "prefixItems": [{"type": "null"}, {"minimum": 0}], "items": False}
    new = {"type": "array", "prefixItems": [{"type": "null"}, {"minimum": 0, "dependentRequired": {"a": ["d"]}}], "items": False}
    assert errs(old, new) == [("dependent-required", "/1")]
    assert witness(old, new) == [None, {"a": None}]


def test_malformed_dependent_required_is_unknown():
    r = compare(OBJ, {**OBJ, "dependentRequired": ["a"]})
    assert [b.code for b in r.unknown] == ["malformed-keyword"] and not r.errors


# ---- prefixItems

TUP = {"type": "array", "prefixItems": [{"type": "string"}, {"type": "integer"}]}


def test_position_narrowed():
    new = {"type": "array", "prefixItems": [{"type": "string"}, {"type": "integer", "minimum": 0}]}
    assert errs(TUP, new) == [("min-raised", "/1")]
    assert witness(TUP, new) == ["a", -1]


def test_position_type_changed():
    new = {"type": "array", "prefixItems": [{"type": "integer"}, {"type": "integer"}]}
    assert errs(TUP, new) == [("type-removed", "/0")]


def test_tail_closed():
    new = {**TUP, "items": False}
    r = compare(TUP, new)
    assert [(b.code, b.where, b.message) for b in r.errors] == [("nothing-allowed", "/2..", "items from position 2 on are no longer allowed")]
    assert r.errors[0].witness == ["a", 0, None]


def test_new_position_narrows_what_items_allowed():
    old = {"type": "array", "items": {"type": "string"}}
    new = {"type": "array", "prefixItems": [{"type": "string", "maxLength": 2}], "items": {"type": "string"}}
    assert errs(old, new) == [("max-length", "/0")]
    assert witness(old, new) == ["aaa"]


def test_tail_after_a_longer_prefix():
    old = {"type": "array", "prefixItems": [{"type": "string"}], "items": {"type": "integer"}}
    new = {"type": "array", "prefixItems": [{"type": "string"}, {"type": "integer"}], "items": {"type": "integer", "maximum": 3}}
    assert errs(old, new) == [("max-lowered", "/2..")]
    assert witness(old, new) == ["a", 0, 4]


def test_shorter_prefix_is_wider():
    assert compare(TUP, {"type": "array", "prefixItems": [{"type": "string"}]}).breaks == []
    assert compare(TUP, TUP).breaks == []
    assert compare({**TUP, "items": False}, TUP).breaks == []


def test_nested_object_in_a_position():
    old = {"type": "object", "properties": {"o": {"type": "array", "prefixItems": [{"type": "object", "properties": {"k": {}}}]}}}
    new = {"type": "object", "properties": {"o": {"type": "array", "prefixItems": [{"type": "object", "properties": {"k": {}}, "required": ["k"]}]}}}
    assert errs(old, new) == [("required-added", "/o/0/k")]
    assert witness(old, new) == {"o": [{}]}


def test_tail_path_inside_object():
    old = {"type": "array", "items": {"type": "object", "properties": {"c": {}}}}
    new = {"type": "array", "prefixItems": [{}], "items": {"type": "object", "properties": {"c": {"minimum": 1}}}}
    assert errs(old, new) == [("min-raised", "/1../c")]


def test_old_tuple_items_still_unknown():
    r = compare({"type": "array", "items": [{"type": "string"}]}, {"type": "array", "items": [{"type": "integer"}]})
    assert [b.code for b in r.unknown] == ["tuple-items"] and not r.errors


def test_contains_still_unknown():
    r = compare({"type": "array"}, {"type": "array", "contains": {"type": "string"}})
    assert [b.code for b in r.unknown] == ["unsupported-keyword"]
