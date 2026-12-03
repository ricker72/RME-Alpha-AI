"""Tests unitarios para skill.otbm_validate."""

from __future__ import annotations

import json
import sys
from pathlib import Path

TOOLS_SKILLS = Path(__file__).resolve().parents[2] / "tools" / "skills"
if str(TOOLS_SKILLS) not in sys.path:
    sys.path.insert(0, str(TOOLS_SKILLS))

from impl import run, _parse_otbm_header  # noqa: E402


def test_parse_otbm_header_valid():
    data = b"OTBM" + (1).to_bytes(4, "little") + b"\x00" * 100
    info = _parse_otbm_header(data)
    assert info["magic_ok"] is True
    assert info["version"] == 1


def test_parse_otbm_header_invalid_magic():
    data = b"XXXX" + (1).to_bytes(4, "little") + b"\x00" * 100
    info = _parse_otbm_header(data)
    assert info["magic_ok"] is False


def test_run_no_otbm(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    rc = run([], skill_dir=Path(__file__).resolve().parent, workspace_root=root)
    assert rc == 1

    report_dirs = [d for d in (root / ".ai" / "reports").iterdir() if d.is_dir()]
    assert len(report_dirs) == 1
    json_path = report_dirs[0] / "otbm_validate.json"
    assert json_path.exists()
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["summary"]["file_valid"] is False


def test_run_valid_otbm(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    otbm = root / "test.otbm"
    otbm.write_bytes(b"OTBM" + (1).to_bytes(4, "little") + b"\x01\x02\x01\x02")
    rc = run(["--otbm", str(otbm)], skill_dir=Path(__file__).resolve().parent, workspace_root=root)
    assert rc == 0

    report_dirs = [d for d in (root / ".ai" / "reports").iterdir() if d.is_dir()]
    assert len(report_dirs) == 1
    json_path = report_dirs[0] / "otbm_validate.json"
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["summary"]["file_valid"] is True
    assert data["summary"]["items_count"] == 3


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main([__file__, "-v"]))
