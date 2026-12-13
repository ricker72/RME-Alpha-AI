"""Origen de verdad: client folder activo + appearances + catálogo (solo lectura)."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class MaterialSyncError(RuntimeError):
    """Error controlado del sincronizador (mostrable en la HUD)."""


@dataclass(frozen=True)
class ClientSource:
    """Pack de Tibia detectado en Preferencias, listo para comparar."""

    root: Path
    appearances_dat: Path
    appearances_sha256: str
    version: str | None
    label: str
    sprite_sheets: int
    objects: int


def active_client_source() -> ClientSource:
    """Resuelve el client folder activo y su appearances-*.dat. Solo lectura.

    Lanza ``MaterialSyncError`` si no hay carpeta válida o no hay exactamente
    un appearances-*.dat (misma exigencia que el detector de versiones).
    """
    from workspace_core.asset_versions import detect_asset_version
    from workspace_core.client_assets import find_appearances_files, resolve_asset_root

    root = resolve_asset_root()
    if root is None or not root.is_dir():
        raise MaterialSyncError("Sin carpeta de cliente: configúrala en Preferencias.")
    matches = find_appearances_files(root)
    if len(matches) != 1:
        raise MaterialSyncError(
            f"Se esperaba exactamente un appearances-*.dat en {root} "
            f"(encontrados: {len(matches)})."
        )
    dat = matches[0]
    info = detect_asset_version(root)
    digest = hashlib.sha256(dat.read_bytes()).hexdigest()
    return ClientSource(
        root=root,
        appearances_dat=dat,
        appearances_sha256=digest,
        version=info.get("version"),
        label=str(info.get("label") or root.name),
        sprite_sheets=int(info.get("sprite_sheets") or 0),
        objects=int(info.get("objects") or 0),
    )


def catalog_sprite_count(client_root: Path) -> int:
    """Nº de entradas sprite en catalog-content.json (0 si falta/ilegible)."""
    return catalog_summary(client_root)["sheets"]


def catalog_summary(client_root: Path) -> dict[str, Any]:
    """Lee catalog-content.json como el resolvedor de sprites de RME.

    Claves por entrada: type, file, firstspriteid (+lastspriteid/spritetype
    cuando existen). Devuelve {sheets, first_sprite, last_sprite}.
    """
    summary: dict[str, Any] = {"sheets": 0, "first_sprite": None, "last_sprite": None}
    catalog = Path(client_root) / "catalog-content.json"
    try:
        entries = json.loads(catalog.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return summary
    firsts: list[int] = []
    lasts: list[int] = []
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("type") != "sprite":
            continue
        summary["sheets"] += 1
        try:
            first = int(entry.get("firstspriteid", 0))
        except (TypeError, ValueError):
            continue
        firsts.append(first)
        try:
            lasts.append(int(entry.get("lastspriteid", first)))
        except (TypeError, ValueError):
            lasts.append(first)
    if firsts:
        summary["first_sprite"] = min(firsts)
    if lasts:
        summary["last_sprite"] = max(lasts)
    return summary


def make_provider(appearances_dat: Path):
    """AppearanceProvider sobre el .dat del cliente (caché interna incluida)."""
    from workspace_core.rendering.appearance_provider import AppearanceProvider

    return AppearanceProvider(appearances_dat)


def target_root(version_tag: str) -> Path:
    """Raíz ``resources/data-<tag>/`` validada como destino de escritura.

    Falla si no existe, si no es un árbol de materiales válido, o si resuelve
    a la base 15.24 (``resources/materials`` es intocable).
    """
    from workspace_core.asset_versions import _workspace_resources
    from workspace_core.runtime import _valid_material_root

    candidate = _workspace_resources() / f"data-{version_tag}"
    try:
        resolved = candidate.resolve()
    except OSError as exc:
        raise MaterialSyncError(f"No se puede resolver {candidate}: {exc}") from exc
    base = (_workspace_resources() / "materials").resolve()
    if resolved == base:
        raise MaterialSyncError("El árbol base 15.24 (resources/materials) es intocable.")
    try:
        if not _valid_material_root(candidate):
            raise MaterialSyncError(f"{candidate} no es un árbol de materiales válido.")
    except OSError as exc:
        raise MaterialSyncError(f"No se puede validar {candidate}: {exc}") from exc
    return candidate


def assert_inside_tree(path: Path, tree: Path) -> Path:
    """Resuelve y exige que ``path`` viva dentro de ``tree`` (fail-closed)."""
    resolved = Path(path).resolve()
    root = Path(tree).resolve()
    if resolved != root and root not in resolved.parents:
        raise MaterialSyncError(f"Fuera del árbol destino: {path}")
    return resolved
