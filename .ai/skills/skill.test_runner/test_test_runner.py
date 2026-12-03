"""Tests unitarios para skill.test_runner."""

from __future__ import annotations

import json
import sys
from pathlib import Path

TOOLS_SKILLS = Path(__file__).resolve().parents[2] / "tools" / "skills"
if str(TOOLS_SKILLS) not in sys.path:
    sys.path.insert(0, str(TOOLS_SKILLS))

from impl import run, _detect_test_framework  # noqa: E402


def test_detect_test_framework(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "pyproject.toml").write_text("[project]\nname = \"x\"\n", encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "test_foo.py").write_text("def test_foo(): assert True\n", encoding="utf-8")

    fw = _detect_test_framework(root)
    assert fw == "pytest"


def test_run_generates_reports(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "pyproject.toml").write_text("[project]\nname = \"x\"\n", encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "test_foo.py").write_text("def test_foo(): assert True\n", encoding="utf-8")

    rc = run(["--root", str(root)], skill_dir=Path(__file__).resolve().parent, workspace_root=root)
    assert rc == 0

    report_dirs = [d for d in (root / ".ai" / "reports").iterdir() if d.is_dir()]
    assert len(report_dirs) == 1

    json_path = report_dirs[0] / "test_runner.json"
    md_path = report_dirs[0] / "test_runner.md"
    assert json_path.exists()
    assert md_path.exists()

    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["skill"] == "skill.test_runner"
    assert data["summary"]["framework"] == "pytest"

    md = md_path.read_text(encoding="utf-8")
    assert "skill.test_runner" in md
    assert "Resumen" in md


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main([__file__, "-v"]))
