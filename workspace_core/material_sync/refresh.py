"""Fase 5: recarga del árbol sincronizado con los loaders certificados.

Los catálogos viven en cachés (`_load_material_catalog` lru-4,
`_load_material_rule_set` lru-2, cachés de versión). `refresh_materials`
las invalida y recarga el árbol destino con los mismos loaders que usa el
editor, así cada Confirm queda verificado de extremo a extremo sin reinicio.

Límite honesto: esto NO reconstruye las paletas en pantalla
(`BrushDatabase`/`TilesetManager` fotografían el catálogo al construirse y
ningún panel tiene reload; el precedente `locate_assets` exige reinicio).
La HUD lo dice claro: "reinicia para ver paletas".
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .source import MaterialSyncError


@dataclass
class RefreshReport:
    root: Path
    brushes: int = 0
    pages: int = 0
    border_groups: int = 0
    catalog_diagnostics: list[str] = field(default_factory=list)
    rule_diagnostics: list[str] = field(default_factory=list)

    def summary(self) -> str:
        return (
            f"{self.root}: {self.brushes} brushes, {self.pages} páginas, "
            f"{self.border_groups} grupos de borde."
        )


def refresh_materials(material_root: str | Path) -> RefreshReport:
    """Invalida cachés y recarga el árbol con los loaders certificados.

    Solo lectura sobre el árbol (verifica, no escribe). Falla si el árbol no
    produce ningún brush (árbol roto: los packs desconocidos siempre dan
    cobertura RAW, así que cero es imposible en un árbol válido).
    """
    from workspace_core.asset_versions import clear_version_caches
    from workspace_core.editor.material_rule_engine import (
        MaterialRuleEngine,
        RmeMaterialRuleLoader,
        _load_material_rule_set,
    )
    from workspace_core.editor.rme_material_loader import (
        RmeMaterialLoader,
        _load_material_catalog,
    )

    root = Path(material_root)
    if not root.is_dir():
        raise MaterialSyncError(f"Árbol inexistente: {root}")
    _load_material_catalog.cache_clear()
    _load_material_rule_set.cache_clear()
    clear_version_caches()
    catalog = RmeMaterialLoader(root).load()
    brushes = list(getattr(catalog, "brushes", ()) or ())
    if not brushes:
        raise MaterialSyncError(
            f"{root} no produjo ningún brush tras recargar: revisa el diff."
        )
    rule_set = RmeMaterialRuleLoader(material_roots=(root,)).load(catalog)
    engine = MaterialRuleEngine(rule_set)  # valida construcción de índices
    tables = getattr(engine, "_tables", {}) or {}
    return RefreshReport(
        root=root,
        brushes=len(brushes),
        pages=len(list(getattr(catalog, "pages", ()) or ())),
        border_groups=len(tables),
        catalog_diagnostics=list(getattr(catalog, "diagnostics", ()) or [])[:20],
        rule_diagnostics=list(getattr(rule_set, "diagnostics", ()) or [])[:20],
    )
