"""Map-drawer / GL backend abstraction — parity con source/map_drawer + gl_renderer.

Etapa 1: abstrae el render_engine existente (QGraphicsScene) tras una
interfaz Drawer, para poder enchufar OpenGL después sin tocar viewport/.
"""
from __future__ import annotations

from typing import Any

PARITY_STATUS = "abstraction"
UPSTREAM_SOURCES = "source/map_drawer.cpp/h, source/gl_renderer.cpp/h"


class MapDrawer:
    """Dibuja chunks usando el backend configurado (default: Qt)."""

    BACKENDS = ("qt", "gl")

    def __init__(self, backend: str = "qt") -> None:
        if backend not in self.BACKENDS:
            raise ValueError(f"backend must be one of {self.BACKENDS}")
        self.backend = backend

    def describe(self) -> dict[str, Any]:
        return {
            "status": PARITY_STATUS,
            "backend": self.backend,
            "upstream": UPSTREAM_SOURCES,
            "qt_engine": "workspace_core/rendering/render_engine.py",
        }

    def draw_chunk(self, chunk: Any) -> dict[str, Any]:
        # Etapa 1: no rasteriza; valida el contrato de entrada.
        if chunk is None:
            return {"ok": False, "reason": "empty chunk"}
        return {"ok": True, "backend": self.backend}
