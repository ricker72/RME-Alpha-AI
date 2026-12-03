import json


def test_monster_balance_loader_is_explicit_and_provenance_bearing(tmp_path):
    from workspace_core.monster_balance import load_monster_balance

    path = tmp_path / "balance.json"
    path.write_text(json.dumps({"monsters": [
        {"name": "Rotworm", "min_level": 20, "max_level": 60, "source": "server-balance-v1"},
        {"name": "Dragon", "min_level": 80, "max_level": 150},
    ]}), encoding="utf-8")
    snapshot = load_monster_balance(path)
    assert snapshot.source == str(path)
    assert snapshot.entries[0].matches(40)
    assert not snapshot.entries[0].matches(100)
    assert snapshot.entries[0].source == "server-balance-v1"


def test_monster_balance_loader_rejects_invalid_ranges(tmp_path):
    from workspace_core.monster_balance import load_monster_balance

    path = tmp_path / "invalid.json"
    path.write_text(json.dumps([{"name": "Bad", "min_level": 50, "max_level": 10}]), encoding="utf-8")
    snapshot = load_monster_balance(path)
    assert snapshot.entries == ()
    assert snapshot.diagnostics
