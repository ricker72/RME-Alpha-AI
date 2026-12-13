"""mcp_server_core/file_system_manager.py

File System Manager: operaciones de lectura/escritura de archivos dentro del
workspace, con estrictas protecciones contra path traversal, directorios no
autorizados y archivos críticos del proyecto.

Reutiliza mcp_security.py (capa de seguridad de la raíz) para las decisiones
de autorización de rutas.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from mcp_server_core.interfaces import (
    CommandResult,
    IFileSystemManager,
    PathDecision,
    PERMISSION_WRITE,
)

from mcp_security import McpSecurity


class FileSystemManager(IFileSystemManager):
    """Gestiona operaciones de archivos del workspace con protecciones de seguridad."""

    def __init__(
        self,
        workspace_root: str | Path,
        *,
        allowed_directories: Optional[list[str | Path]] = None,
        enable_write: bool = True,
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve(strict=False)
        self.security = McpSecurity(
            workspace_root=self.workspace_root,
            allowed_directories=allowed_directories or [self.workspace_root],
            enable_write=enable_write,
        )

    # ------------------------------------------------------------------
    # Lectura
    # ------------------------------------------------------------------

    def read_file(self, path: str) -> CommandResult:
        decision = self.security.validate_file_path(path, allow_critical=False)
        if not decision.allowed:
            return CommandResult(ok=False, message=decision.reason, blocker=decision.blocker)

        resolved = Path(path).expanduser().resolve()
        if not resolved.is_file():
            return CommandResult(ok=False, message=f"Not a file: {path}", blocker="RME-MCP-NOT-A-FILE")

        try:
            content = resolved.read_text(encoding="utf-8", errors="replace")
        except (OSError, UnicodeError) as exc:
            return CommandResult(ok=False, message=f"Cannot read file: {exc}", blocker="RME-MCP-READ-ERROR")

        return CommandResult(
            ok=True,
            message="File read.",
            payload={"path": str(resolved), "content": content[:500_000]},
        )

    # ------------------------------------------------------------------
    # Escritura
    # ------------------------------------------------------------------

    def create_file(self, path: str, content: str) -> CommandResult:
        if not isinstance(content, str):
            return CommandResult(
                ok=False,
                message="content must be a string.",
                blocker="RME-MCP-INVALID-PARAMETER",
            )
        decision = self.security.validate_file_path(path, allow_critical=False)
        if not decision.allowed:
            return CommandResult(ok=False, message=decision.reason, blocker=decision.blocker)

        resolved = Path(path).expanduser().resolve()
        try:
            resolved.parent.mkdir(parents=True, exist_ok=True)
            resolved.write_text(content, encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            return CommandResult(ok=False, message=f"Cannot create file: {exc}", blocker="RME-MCP-WRITE-ERROR")

        return CommandResult(ok=True, message="File created.", payload={"path": str(resolved)})

    def edit_file(self, path: str, old_string: str, new_string: str) -> CommandResult:
        if not isinstance(old_string, str) or not isinstance(new_string, str):
            return CommandResult(
                ok=False,
                message="old_string and new_string must be strings.",
                blocker="RME-MCP-INVALID-PARAMETER",
            )
        decision = self.security.validate_file_path(path, allow_critical=False)
        if not decision.allowed:
            return CommandResult(ok=False, message=decision.reason, blocker=decision.blocker)

        resolved = Path(path).expanduser().resolve()
        if not resolved.is_file():
            return CommandResult(ok=False, message=f"Not a file: {path}", blocker="RME-MCP-NOT-A-FILE")

        try:
            current = resolved.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            return CommandResult(ok=False, message=f"Cannot read file: {exc}", blocker="RME-MCP-READ-ERROR")

        if old_string not in current:
            return CommandResult(ok=False, message="old_string not found in file.", blocker="RME-MCP-STRING-NOT-FOUND")

        try:
            resolved.write_text(current.replace(old_string, new_string, 1), encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            return CommandResult(ok=False, message=f"Cannot write file: {exc}", blocker="RME-MCP-WRITE-ERROR")

        return CommandResult(ok=True, message="File edited.", payload={"path": str(resolved)})

    def delete_file(self, path: str) -> CommandResult:
        decision = self.security.validate_file_path(path, allow_critical=False)
        if not decision.allowed:
            return CommandResult(ok=False, message=decision.reason, blocker=decision.blocker)

        resolved = Path(path).expanduser().resolve()
        if not resolved.is_file():
            return CommandResult(ok=False, message=f"Not a file: {path}", blocker="RME-MCP-NOT-A-FILE")

        try:
            resolved.unlink()
        except OSError as exc:
            return CommandResult(ok=False, message=f"Cannot delete file: {exc}", blocker="RME-MCP-DELETE-ERROR")

        return CommandResult(ok=True, message="File deleted.", payload={"path": str(resolved)})

    def rename_file(self, old_path: str, new_path: str) -> CommandResult:
        dec_old = self.security.validate_file_path(old_path, allow_critical=False)
        if not dec_old.allowed:
            return CommandResult(ok=False, message=dec_old.reason, blocker=dec_old.blocker)
        dec_new = self.security.validate_file_path(new_path, allow_critical=False)
        if not dec_new.allowed:
            return CommandResult(ok=False, message=dec_new.reason, blocker=dec_new.blocker)

        resolved_old = Path(old_path).expanduser().resolve()
        resolved_new = Path(new_path).expanduser().resolve()
        if not resolved_old.is_file():
            return CommandResult(ok=False, message=f"Source not a file: {old_path}", blocker="RME-MCP-NOT-A-FILE")

        try:
            resolved_new.parent.mkdir(parents=True, exist_ok=True)
            resolved_old.rename(resolved_new)
        except OSError as exc:
            return CommandResult(ok=False, message=f"Cannot rename file: {exc}", blocker="RME-MCP-RENAME-ERROR")

        return CommandResult(
            ok=True,
            message="File renamed.",
            payload={"old_path": str(resolved_old), "new_path": str(resolved_new)},
        )

    # ------------------------------------------------------------------
    # Listado
    # ------------------------------------------------------------------

    def list_directory(self, path: str) -> CommandResult:
        decision = self.security.validate_file_path(path, allow_critical=False)
        if not decision.allowed:
            return CommandResult(ok=False, message=decision.reason, blocker=decision.blocker)

        resolved = Path(path).expanduser().resolve()
        if not resolved.is_dir():
            return CommandResult(ok=False, message=f"Not a directory: {path}", blocker="RME-MCP-NOT-A-DIRECTORY")

        entries: list[dict[str, Any]] = []
        try:
            for p in sorted(resolved.iterdir()):
                if any(part.startswith(".") for part in p.parts):
                    continue
                entries.append({
                    "name": p.name,
                    "type": "directory" if p.is_dir() else "file",
                    "size": p.stat().st_size if p.is_file() else None,
                })
        except OSError as exc:
            return CommandResult(ok=False, message=f"Cannot list directory: {exc}", blocker="RME-MCP-READ-ERROR")

        return CommandResult(
            ok=True,
            message="Directory listed.",
            payload={"path": str(resolved), "entries": entries[:1000]},
        )


__all__ = ["FileSystemManager"]
