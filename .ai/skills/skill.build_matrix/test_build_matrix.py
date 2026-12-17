"""Tests unitarios para skill.build_matrix."""

from __future__ import annotations

import json
import sys
from pathlib import Path

TOOLS_SKILLS = Path(__file__).resolve().parents[2] / "tools" / "skills"
if str(TOOLS_SKILLS) not in sys.path:
    sys.path.insert(0, str(TOOLS_SKILLS))

from impl import run  # noqa: E402


def test_run_generates_reports(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "pyproject.toml").write_text('[project]\ndependencies = ["PySide6>=6.8"]\n', encoding="utf-8")
    (root / "requirements.txt").write_text("PySide6>=6.8\n", encoding="utf-8")
    (root / "rme_workspace.spec").write_text("a = Analysis([\"main.py\"])\n", encoding="utf-8")

    rc = run(["--root", str(root)], skill_dir=Path(__file__).resolve().parent, workspace_root=root)
    assert rc == 0

    report_dirs = [d for d in (root / ".ai" / "reports").iterdir() if d.is_dir()]
    assert len(report_dirs) == 1

    json_path = report_dirs[0] / "build_matrix.json"
    md_path = report_dirs[0] / "build_matrix.md"
    assert json_path.exists()
    assert md_path.exists()

    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["skill"] == "skill.build_matrix"
    assert data["summary"]["artifacts_verified"]["pyproject_toml"] is True
    assert data["summary"]["artifacts_verified"]["spec_valid"] is True

    md = md_path.read_text(encoding="utf-8")
    assert "skill.build_matrix" in md
    assert "Herramientas de build" in md


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main([__file__, "-v"]))
