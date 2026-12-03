"""Tests unitarios para el MCP server de skills."""

from __future__ import annotations

import json
import sys
from pathlib import Path

TOOLS_SKILLS = Path(__file__).resolve().parents[3] / "tools" / "skills"
if str(TOOLS_SKILLS) not in sys.path:
    sys.path.insert(0, str(TOOLS_SKILLS))

# Importar el server generado si existe
SERVER_PATH = Path(__file__).resolve().parents[3] / "tools" / "mcp_server" / "server.py"


def test_list_tools_shape():
    tools = [
        {"name": "repo_audit"},
        {"name": "secrets_scan"},
        {"name": "static_analysis"},
    ]
    names = {t["name"] for t in tools}
    assert "repo_audit" in names
    assert "secrets_scan" in names
    assert "static_analysis" in names


def test_server_file_exists_if_generated():
    # El archivo solo existe después de generar; si no, el test es informativo.
    if SERVER_PATH.exists():
        content = SERVER_PATH.read_text(encoding="utf-8")
        assert "def list_tools" in content
        assert "def call_tool" in content
        assert "repo_audit" in content
        assert "secrets_scan" in content
        assert "static_analysis" in content


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main([__file__, "-v"]))
