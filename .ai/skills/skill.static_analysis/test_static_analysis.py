"""Tests unitarios para skill.static_analysis."""

from __future__ import annotations

import json
import sys
from pathlib import Path

TOOLS_SKILLS = Path(__file__).resolve().parents[2] / "tools" / "skills"
if str(TOOLS_SKILLS) not in sys.path:
    sys.path.insert(0, str(TOOLS_SKILLS))

from impl import run, _detect_languages  # noqa: E402


def test_detect_languages(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    (root / "b.py").write_text("y = 2\n", encoding="utf-8")
    (root / "c.cpp").write_text("int main(){}\n", encoding="utf-8")
    (root / ".ai").mkdir()
    (root / ".ai" / "skip.py").write_text("skip\n", encoding="utf-8")

    langs = _detect_languages(root)
    assert langs.get("python", 0) == 2
    assert langs.get("cpp", 0) == 1
    assert "skip" not in str(langs)


def test_run_generates_reports(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "main.py").write_text("x = 1\n", encoding="utf-8")

    rc = run(["--root", str(root)], skill_dir=Path(__file__).resolve().parent, workspace_root=root)
    assert rc == 0

    report_dirs = [d for d in (root / ".ai" / "reports").iterdir() if d.is_dir()]
    assert len(report_dirs) == 1

    json_path = report_dirs[0] / "static_analysis.json"
    md_path = report_dirs[0] / "static_analysis.md"
    assert json_path.exists()
    assert md_path.exists()

    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["skill"] == "skill.static_analysis"
    assert data["summary"]["files_analyzed"] >= 1

    md = md_path.read_text(encoding="utf-8")
    assert "skill.static_analysis" in md
    assert "Hallazgos" in md


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main([__file__, "-v"]))
