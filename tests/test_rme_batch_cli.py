from __future__ import annotations

import json
from pathlib import Path

import pytest

from rme_batch_cli import load_spec, write_bat


def test_generate_safe_batch(tmp_path: Path):
    source = tmp_path / "request.json"
    source.write_text(json.dumps({"operation": "create_proposal", "request": "town Venore at coordinates 100,100,7; propose a safe wall change"}), encoding="utf-8")
    output = tmp_path / "generate.bat"
    write_bat(source, output)
    assert output.is_file()
    content = output.read_text(encoding="utf-8")
    assert "rme_batch_cli.py" in content
    assert "execute --spec" in content
    assert "cmd /c" not in content.lower()


def test_rejects_arbitrary_operation(tmp_path: Path):
    source = tmp_path / "bad.json"
    source.write_text(json.dumps({"operation": "run_command", "command": "format C:"}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_spec(source)
