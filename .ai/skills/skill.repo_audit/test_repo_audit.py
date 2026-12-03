"""Tests unitarios para skill.repo_audit."""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Asegurar que tools/skills sea importable cuando se ejecute el test directamente.
TOOLS_SKILLS = Path(__file__).resolve().parents[2] / "tools" / "skills"
if str(TOOLS_SKILLS) not in sys.path:
    sys.path.insert(0, str(TOOLS_SKILLS))

from impl import run, _is_binary, _human_size  # noqa: E402


def test_is_binary_detects_extensions():
    assert _is_binary(Path("app.exe")) is True
    assert _is_binary(Path("lib.dll")) is True
    assert _is_binary(Path("script.py")) is False
    assert _is_binary(Path("readme.md")) is False
    assert _is_binary(Path("image.png")) is True


def test_human_size_formatting():
    assert _human_size(0) == "0 B"
    assert _human_size(1024) == "1.00 KiB"
    assert _human_size(1048576) == "1.00 MiB"


def test_run_generates_reports(tmp_path, monkeypatch):
    # Crear una estructura falsa de workspace.
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (root / "app.exe").write_bytes(b"\x00\x01\x02\x03")
    (root / ".gitignore").write_text("*.pyc\n", encoding="utf-8")
    (root / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (root / "sub").mkdir()
    (root / "sub" / "mod.py").write_text("x = 1\n", encoding="utf-8")

    # Simular reports dir bajo .ai/reports del tmp workspace.
    reports_root = root / ".ai" / "reports"
    reports_root.mkdir(parents=True, exist_ok=True)

    rc = run(["--root", str(root)], skill_dir=Path(__file__).resolve().parent, workspace_root=root)
    assert rc == 0

    report_dirs = [d for d in reports_root.iterdir() if d.is_dir()]
    assert len(report_dirs) == 1

    report_dir = report_dirs[0]
    json_path = report_dir / "repo_audit.json"
    md_path = report_dir / "repo_audit.md"
    assert json_path.exists()
    assert md_path.exists()

    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["skill"] == "skill.repo_audit"
    assert data["summary"]["files"] == 5  # main.py, app.exe, .gitignore, LICENSE, sub/mod.py
    assert data["summary"]["binaries"] == 1
    assert data["summary"]["gitignore_exists"] is True
    assert "LICENSE" in data["summary"]["licenses"]

    md = md_path.read_text(encoding="utf-8")
    assert "skill.repo_audit" in md
    assert "Binarios detectados" in md


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main([__file__, "-v"]))
