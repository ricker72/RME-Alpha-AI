"""mcp_server_core/build_integration.py

Build Integration: integra el servidor MCP con las herramientas de compilación
y testing del proyecto (pyproject.toml, rme_batch_cli.py, pytest, PyInstaller).

Solo permite operaciones ya autorizadas por rme_batch_cli.py:
- open_map, planner_query, create_proposal

No ejecuta comandos del sistema arbitrarios.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Optional

from mcp_server_core.interfaces import CommandResult

from rme_batch_cli import ALLOWED_OPERATIONS, load_spec, write_bat, MAX_REQUEST_CHARS


class BuildIntegration:
    """Integración con build y testing del proyecto."""

    def __init__(self, workspace_root: str | Path) -> None:
        self.workspace_root = Path(workspace_root).resolve(strict=False)

    # ------------------------------------------------------------------
    # Build
    # ------------------------------------------------------------------

    def run_build(self, spec: dict[str, Any]) -> CommandResult:
        """Genera un .bat seguro y lo ejecuta mediante el proxy MCP.

        spec debe contener: operation, y los campos correspondientes.
        """
        operation = str(spec.get("operation", "")).strip()
        if operation not in ALLOWED_OPERATIONS:
            return CommandResult(
                ok=False,
                message=f"operation must be one of {sorted(ALLOWED_OPERATIONS)}",
                blocker="RME-MCP-INVALID-PARAMETER",
            )

        # Validar longitud de petición
        text = spec.get("query", spec.get("request", ""))
        if operation != "open_map" and isinstance(text, str) and len(text) > MAX_REQUEST_CHARS:
            return CommandResult(
                ok=False,
                message=f"request exceeds {MAX_REQUEST_CHARS} characters",
                blocker="RME-MCP-INVALID-PARAMETER",
            )

        # Escribir spec en temp y generar .bat
        try:
            with tempfile.TemporaryDirectory(prefix="rme-mcp-build-") as folder:
                spec_path = Path(folder) / "request.json"
                bat_path = Path(folder) / "build.bat"
                spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                validated = load_spec(spec_path)
                write_bat(spec_path, bat_path)

                # Ejecutar el .bat
                result = subprocess.run(
                    [str(bat_path)],
                    capture_output=True,
                    text=True,
                    timeout=120,
                    cwd=str(self.workspace_root),
                )
                output = result.stdout or ""
                if result.stderr:
                    output += "\nSTDERR:\n" + result.stderr
                ok = result.returncode == 0
                return CommandResult(
                    ok=ok,
                    message=f"Build executed (exit {result.returncode}).",
                    payload={"output": output[-5000:], "exit_code": result.returncode, "spec": validated},
                )
        except subprocess.TimeoutExpired:
            return CommandResult(ok=False, message="Build timed out.", blocker="RME-MCP-BUILD-TIMEOUT")
        except Exception as exc:  # noqa: BLE001
            return CommandResult(ok=False, message=f"Build failed: {exc}", blocker="RME-MCP-BUILD-ERROR")

    # ------------------------------------------------------------------
    # Tests
    # ------------------------------------------------------------------

    def run_tests(self, path: Optional[str] = None) -> CommandResult:
        """Ejecuta pytest sobre tests/ o la ruta indicada."""
        test_path = Path(path) if path else (self.workspace_root / "tests")
        if not test_path.exists():
            return CommandResult(ok=False, message=f"Test path not found: {test_path}", blocker="RME-MCP-TESTS-NOT-FOUND")

        try:
            result = subprocess.run(
                [sys.executable, "-m", "pytest", str(test_path), "-v"],
                capture_output=True,
                text=True,
                timeout=300,
                cwd=str(self.workspace_root),
            )
            output = result.stdout or ""
            if result.stderr:
                output += "\nSTDERR:\n" + result.stderr
            ok = result.returncode == 0
            return CommandResult(
                ok=ok,
                message=f"Tests executed (exit {result.returncode}).",
                payload={"output": output[-10000:], "exit_code": result.returncode},
            )
        except subprocess.TimeoutExpired:
            return CommandResult(ok=False, message="Tests timed out.", blocker="RME-MCP-TESTS-TIMEOUT")
        except Exception as exc:  # noqa: BLE001
            return CommandResult(ok=False, message=f"Tests failed: {exc}", blocker="RME-MCP-TESTS-ERROR")

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def validate_spec(self, spec: dict[str, Any]) -> CommandResult:
        """Valida una especificación JSON sin ejecutarla."""
        operation = str(spec.get("operation", "")).strip()
        if operation not in ALLOWED_OPERATIONS:
            return CommandResult(
                ok=False,
                message=f"operation must be one of {sorted(ALLOWED_OPERATIONS)}",
                blocker="RME-MCP-INVALID-PARAMETER",
            )
        try:
            with tempfile.TemporaryDirectory(prefix="rme-mcp-validate-") as folder:
                spec_path = Path(folder) / "request.json"
                spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
                validated = load_spec(spec_path)
            return CommandResult(
                ok=True,
                message="Specification is valid.",
                payload={"spec": validated, "allowed_operations": sorted(ALLOWED_OPERATIONS)},
            )
        except Exception as exc:  # noqa: BLE001
            return CommandResult(ok=False, message=f"Invalid specification: {exc}", blocker="RME-MCP-INVALID-SPEC")


__all__ = ["BuildIntegration"]
