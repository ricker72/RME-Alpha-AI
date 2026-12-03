"""Tests unitarios para skill.secrets_scan."""

from __future__ import annotations

import json
import sys
from pathlib import Path

TOOLS_SKILLS = Path(__file__).resolve().parents[2] / "tools" / "skills"
if str(TOOLS_SKILLS) not in sys.path:
    sys.path.insert(0, str(TOOLS_SKILLS))

from impl import run, _is_text, _scan_file  # noqa: E402


def test_is_text():
    assert _is_text(Path("main.py")) is True
    assert _is_text(Path("config.json")) is True
    assert _is_text(Path(".env")) is True
    assert _is_text(Path("app.exe")) is False
    assert _is_text(Path("image.png")) is False
    assert _is_text(Path("id_rsa")) is True


def test_scan_file_detects_secrets(tmp_path):
    f = tmp_path / "config.py"
    f.write_text('API_KEY = "sk-1234567890abcdef"\npassword = "supersecret"\n', encoding="utf-8")
    findings = _scan_file(f)
    assert len(findings) >= 2
    patterns = {x["pattern"] for x in findings}
    assert "api_key" in patterns
    assert "password" in patterns


def test_run_generates_reports(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "main.py").write_text('token = "sk-abc1234567890def"\n', encoding="utf-8")
    (root / "app.exe").write_bytes(b"\x00\x01")

    rc = run(["--root", str(root)], skill_dir=Path(__file__).resolve().parent, workspace_root=root)
    assert rc == 0

    report_dirs = [d for d in (root / ".ai" / "reports").iterdir() if d.is_dir()]
    assert len(report_dirs) == 1

    json_path = report_dirs[0] / "secrets_scan.json"
    md_path = report_dirs[0] / "secrets_scan.md"
    assert json_path.exists()
    assert md_path.exists()

    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["skill"] == "skill.secrets_scan"
    assert data["summary"]["findings"] >= 1
    assert data["summary"]["files_scanned"] >= 1

    md = md_path.read_text(encoding="utf-8")
    assert "skill.secrets_scan" in md
    assert "Hallazgos" in md


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main([__file__, "-v"]))
