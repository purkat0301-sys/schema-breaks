import json

from schema_breaks.cli import main


def write(tmp_path, name, obj):
    p = tmp_path / name
    p.write_text(json.dumps(obj))
    return str(p)


def test_exit_codes(tmp_path, capsys):
    a = write(tmp_path, "a.json", {"type": "integer"})
    b = write(tmp_path, "b.json", {"type": "string"})
    assert main([a, a]) == 0
    assert "compatible" in capsys.readouterr().out
    assert main([a, b]) == 1
    out = capsys.readouterr().out
    assert "BREAK" in out and "type-removed" in out and "old accepts, new rejects: 0" in out
    assert main([a, str(tmp_path / "missing.json")]) == 2


def test_strict_and_json(tmp_path, capsys):
    a = write(tmp_path, "a.json", {"type": "string"})
    b = write(tmp_path, "b.json", {"type": "string", "format": "email"})
    assert main([a, b]) == 0
    capsys.readouterr()
    assert main([a, b, "--strict"]) == 1
    capsys.readouterr()
    assert main([a, b, "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data[0]["level"] == "unknown" and data[0]["code"] == "format"


def test_invalid_json_is_exit_2(tmp_path, capsys):
    p = tmp_path / "bad.json"
    p.write_text("{")
    assert main([str(p), str(p)]) == 2
    assert "error" in capsys.readouterr().err
