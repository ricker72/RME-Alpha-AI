"""Escritor custodiado: backup .bak, escritura validada y restauración.

Solo escribe dentro del árbol ``data-<tag>`` previamente validado por
``source.target_root``. Cada escritura re-parsea el resultado con el mismo
saneado del loader; si el resultado no parsea, restaura el backup y falla.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .compare import parse_xml
from .source import MaterialSyncError, assert_inside_tree

BACKUP_SUFFIX = ".bak"


@dataclass
class WriteResult:
    path: Path
    backup: Path
    bytes_written: int


def backup(path: Path, tree: Path) -> Path:
    """Copia ``path`` a ``path.bak`` (sobrescribe el backup anterior)."""
    resolved = assert_inside_tree(path, tree)
    if not resolved.is_file():
        raise MaterialSyncError(f"No existe para respaldar: {path}")
    target = resolved.with_name(resolved.name + BACKUP_SUFFIX)
    try:
        target.write_bytes(resolved.read_bytes())
    except OSError as exc:
        raise MaterialSyncError(f"Backup fallido para {path}: {exc}") from exc
    return target


def restore(path: Path, tree: Path) -> Path:
    """Restaura ``path`` desde su ``.bak``. Falla si no hay backup."""
    resolved = assert_inside_tree(path, tree)
    source = resolved.with_name(resolved.name + BACKUP_SUFFIX)
    if not source.is_file():
        raise MaterialSyncError(f"Sin backup para restaurar: {path}")
    try:
        resolved.write_bytes(source.read_bytes())
    except OSError as exc:
        raise MaterialSyncError(f"Restauración fallida para {path}: {exc}") from exc
    return resolved


def _validate_file(path: Path, validator: str) -> list[str]:
    if validator == "canary":
        from .items_sync import validate_canary_items_text

        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return [f"lectura fallida: {exc}"]
        return validate_canary_items_text(text)
    diagnostics: list[str] = []
    valid = parse_xml(path, diagnostics) is not None
    return [] if valid else diagnostics


def write_validated(path: Path, tree: Path, new_text: str, validator: str = "rme") -> WriteResult:
    """Escribe ``new_text`` con backup previo y revalidación (fail-closed).

    Flujo: backup → escribir → revalidar. Si la revalidación falla, restaura
    el backup automáticamente y lanza ``MaterialSyncError`` sin dejar el árbol
    roto. ``validator``: "rme" (loader clásico) o "canary" (items.xml).
    """
    resolved = assert_inside_tree(path, tree)
    if not resolved.is_file():
        raise MaterialSyncError(f"No existe para sobrescribir: {path}")
    saved = backup(resolved, tree)
    try:
        resolved.write_text(new_text, encoding="utf-8")
    except OSError as exc:
        raise MaterialSyncError(f"Escritura fallida para {path}: {exc}") from exc
    return _finish_write(resolved, tree, saved, new_text, validator, created=False)


def upsert_validated(path: Path, tree: Path, new_text: str, validator: str = "rme") -> WriteResult:
    """Crea o sobrescribe con backup previo y revalidación (fail-closed).

    Si el fichero no existe lo crea; si la revalidación falla, restaura el
    backup o borra el fichero creado, sin dejar el árbol roto.
    """
    from pathlib import Path as _Path

    resolved = assert_inside_tree(path, tree)
    created = not resolved.is_file()
    saved = backup(resolved, tree) if not created else _Path(str(resolved) + BACKUP_SUFFIX)
    try:
        resolved.write_text(new_text, encoding="utf-8")
    except OSError as exc:
        raise MaterialSyncError(f"Escritura fallida para {path}: {exc}") from exc
    return _finish_write(resolved, tree, saved, new_text, validator, created=created)


def _finish_write(path: Path, tree: Path, saved: Path, new_text: str, validator: str, created: bool) -> WriteResult:
    problems = _validate_file(path, validator)
    if problems:
        try:
            if created:
                path.unlink()
            else:
                restore(path, tree)
        except (OSError, MaterialSyncError):
            pass
        action = "se borró el fichero creado" if created else "se restauró el backup"
        raise MaterialSyncError(
            f"El contenido generado para {path} no valida "
            f"({'; '.join(problems[:5])}); {action}."
        )
    return WriteResult(path=path, backup=saved, bytes_written=len(new_text.encode("utf-8")))
