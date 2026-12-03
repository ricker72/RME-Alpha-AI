"""Tests unitarios para skill.docs_sync."""

from __future__ import annotations

import json
import sys
from pathlib import Path

TOOLS_SKILLS = Path(__file__).resolve().parents[2] / "tools" / "skills"
if str(TOOLS_SKILLS) not in sys.path:
    sys.path.insert(0, str(TOOLS_SKILLS))

from impl import run, _find_readme, _missing_docs, _readme_sections  # noqa: E402


def test_find_readme(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "README.md").write_text("# Test\n", encoding="utf-8")
    assert _find_readme(root) is not None

    root2 = tmp_path / "workspace2"
    root2.mkdir()
    assert _find_readme(root2) is None


def test_missing_docs(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    docs = root / "docs"
    docs.mkdir()
    (docs / "ARCHITECTURE.md").write_text("# Arch\n", encoding="utf-8")
    # Falta SECURITY.md, SKILLS.md, CI.md, CROSS_PLATFORM.md
    missing = _missing_docs(root)
    assert "SECURITY.md" in missing
    assert "ARCHITECTURE.md" not in missing


def test_readme_sections(tmp_path):
    readme = tmp_path / "README.md"
    readme.write_text("# Install\n## Usage\n### License\n", encoding="utf-8")
    sections = _readme_sections(readme)
    assert sections["install"] is True
    assert sections["usage"] is True
    assert sections["license"] is True


def test_run_generates_reports(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "README.md").write_text("# Install\n## Usage\n### License\n", encoding="utf-8")
    (root / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")
    docs = root / "docs"
    docs.mkdir()
    (docs / "ARCHITECTURE.md").write_text("# Arch\n", encoding="utf-8")

    rc = run(["--root", str(root)], skill_dir=Path(__file__).resolve().parent, workspace_root=root)
    assert rc == 0

    report_dirs = [d for d in (root / ".ai" / "reports").iterdir() if d.is_dir()]
    assert len(report_dirs) == 1

    json_path = report_dirs[0] / "docs_sync.json"
    md_path = report_dirs[0] / "docs_sync.md"
    assert json_path.exists()
    assert md_path.exists()

    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["skill"] == "skill.docs_sync"
    assert data["summary"]["readme_exists"] is True
    assert data["summary"]["changelog_exists"] is True

    md = md_path.read_text(encoding="utf-8")
    assert "skill.docs_sync" in md
    assert "Resumen" in md


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main([__file__, "-v"]))
