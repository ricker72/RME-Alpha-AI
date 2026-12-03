"""Tests unitarios para skill.edit_guard."""

from __future__ import annotations

import json
import sys
from pathlib import Path

TOOLS_SKILLS = Path(__file__).resolve().parents[2] / "tools" / "skills"
if str(TOOLS_SKILLS) not in sys.path:
    sys.path.insert(0, str(TOOLS_SKILLS))

from impl import run, _evaluate_security  # noqa: E402


def test_evaluate_security_secrets_scan_critical():
    report = {"summary": {"critical": 1, "high": 0}}
    passed, reason = _evaluate_security("skill.secrets_scan", report)
    assert passed is False
    assert "críticos=1" in reason


def test_evaluate_security_secrets_scan_clean():
    report = {"summary": {"critical": 0, "high": 0}}
    passed, reason = _evaluate_security("skill.secrets_scan", report)
    assert passed is True


def test_evaluate_security_no_report():
    passed, reason = _evaluate_security("skill.secrets_scan", None)
    assert passed is False


def test_run_generates_reports(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / ".ai").mkdir()
    (root / ".ai" / "skills").mkdir()
    (root / ".ai" / "reports").mkdir(parents=True, exist_ok=True)

    rc = run(["--root", str(root)], skill_dir=Path(__file__).resolve().parent, workspace_root=root)
    # Los skills de seguridad no existen en este workspace de prueba, así que fallan
    assert rc == 1

    report_dirs = [d for d in (root / ".ai" / "reports").iterdir() if d.is_dir()]
    # Puede haber múltiples carpetas de reports; verificar que al menos una sea edit_guard
    edit_guard_jsons = []
    for d in report_dirs:
        j = d / "edit_guard.json"
        if j.exists():
            edit_guard_jsons.append(j)
    assert len(edit_guard_jsons) >= 1

    data = json.loads(edit_guard_jsons[0].read_text(encoding="utf-8"))
    assert data["skill"] == "skill.edit_guard"
    assert data["summary"]["guard_passed"] is False
    assert data["summary"]["exit_code"] == 1


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main([__file__, "-v"]))
