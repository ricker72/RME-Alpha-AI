"""Tests unitarios para skill.dependency_audit."""

from __future__ import annotations

import json
import sys
from pathlib import Path

TOOLS_SKILLS = Path(__file__).resolve().parents[2] / "tools" / "skills"
if str(TOOLS_SKILLS) not in sys.path:
    sys.path.insert(0, str(TOOLS_SKILLS))

from impl import run, _detect_manifests, _generate_sbom  # noqa: E402


def test_detect_manifests(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "requirements.txt").write_text("PySide6>=6.8\n", encoding="utf-8")
    (root / "package.json").write_text('{"name":"test"}\n', encoding="utf-8")
    (root / "Cargo.toml").write_text('[package]\nname = "test"\n', encoding="utf-8")
    (root / ".ai").mkdir()
    (root / ".ai" / "requirements.txt").write_text("ignore\n", encoding="utf-8")

    found = _detect_manifests(root)
    assert "requirements.txt" in found["pip"]
    assert "package.json" in found["npm"]
    assert "Cargo.toml" in found["cargo"]
    # .ai debe ser ignorado
    assert not any(".ai" in f for v in found.values() for f in v)


def test_generate_sbom(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    manifests = {"pip": ["requirements.txt"], "npm": [], "cargo": []}
    ok, sbom_json = _generate_sbom(root, manifests)
    assert ok is True
    data = json.loads(sbom_json)
    assert data["bom-format"] == "CycloneDX"
    assert data["spec-version"] == "1.4"
    assert len(data["components"]) == 1


def test_run_generates_reports(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "requirements.txt").write_text("PySide6>=6.8\n", encoding="utf-8")

    rc = run(["--root", str(root)], skill_dir=Path(__file__).resolve().parent, workspace_root=root)
    assert rc == 0

    report_dirs = [d for d in (root / ".ai" / "reports").iterdir() if d.is_dir()]
    assert len(report_dirs) == 1

    json_path = report_dirs[0] / "dependency_audit.json"
    md_path = report_dirs[0] / "dependency_audit.md"
    sbom_path = report_dirs[0] / "sbom.cyclonedx.json"
    assert json_path.exists()
    assert md_path.exists()
    assert sbom_path.exists()

    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["skill"] == "skill.dependency_audit"
    assert data["summary"]["sbom_generated"] is True
    assert data["summary"]["files_scanned"] >= 1

    md = md_path.read_text(encoding="utf-8")
    assert "skill.dependency_audit" in md
    assert "SBOM" in md


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main([__file__, "-v"]))
