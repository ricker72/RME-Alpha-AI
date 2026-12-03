"""Tests unitarios para skill.mcp_server."""

from __future__ import annotations

import json
import sys
from pathlib import Path

TOOLS_SKILLS = Path(__file__).resolve().parents[2] / "tools" / "skills"
if str(TOOLS_SKILLS) not in sys.path:
    sys.path.insert(0, str(TOOLS_SKILLS))

from impl import run, MCP_TOOLS  # noqa: E402


def test_mcp_tools_minimum_three():
    names = [t["name"] for t in MCP_TOOLS]
    assert "repo_audit" in names
    assert "secrets_scan" in names
    assert "static_analysis" in names
    assert len(names) >= 3


def test_run_creates_server(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / ".ai").mkdir()
    (root / ".ai" / "skills").mkdir()
    (root / ".ai" / "reports").mkdir(parents=True, exist_ok=True)
    # Crear los 3 skills requeridos como directorios con manifest
    for skill_name in ["skill.repo_audit", "skill.secrets_scan", "skill.static_analysis"]:
        sd = root / ".ai" / "skills" / skill_name
        sd.mkdir(parents=True, exist_ok=True)
        (sd / "manifest.json").write_text(json.dumps({"name": skill_name, "version": "0.1.0"}), encoding="utf-8")

    rc = run(["--root", str(root)], skill_dir=Path(__file__).resolve().parent, workspace_root=root)
    assert rc == 0

    server_path = root / "tools" / "mcp_server" / "server.py"
    test_path = root / "tools" / "mcp_server" / "test_mcp_server.py"
    assert server_path.exists()
    assert test_path.exists()

    content = server_path.read_text(encoding="utf-8")
    assert "def list_tools" in content
    assert "def call_tool" in content
    assert "repo_audit" in content
    assert "secrets_scan" in content
    assert "static_analysis" in content

    report_dirs = [d for d in (root / ".ai" / "reports").iterdir() if d.is_dir()]
    assert len(report_dirs) == 1
    json_path = report_dirs[0] / "mcp_server.json"
    assert json_path.exists()
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["skill"] == "skill.mcp_server"
    assert data["summary"]["server_created"] is True
    assert len(data["summary"]["tools_exposed"]) == 3


def test_run_fails_with_less_than_three_skills(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / ".ai").mkdir()
    (root / ".ai" / "skills").mkdir()
    (root / ".ai" / "reports").mkdir(parents=True, exist_ok=True)
    # Solo 2 skills
    (root / ".ai" / "skills" / "skill.repo_audit").mkdir(parents=True, exist_ok=True)
    (root / ".ai" / "skills" / "skill.secrets_scan").mkdir(parents=True, exist_ok=True)

    rc = run(["--root", str(root)], skill_dir=Path(__file__).resolve().parent, workspace_root=root)
    assert rc == 1


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main([__file__, "-v"]))
