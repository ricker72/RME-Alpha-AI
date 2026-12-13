"""GL compat — parity con source/gl_renderer.h + gl_compat.h.

Upstream GLRenderer hace batching OpenGL (drawTexturedQuad,
drawColoredQuad, drawRect, drawLine, drawPolygon, flush, setOrtho,
FBO). Etapa 3: version Qt honesta que registra comandos sin fingir
GL real; sirve para tests y para enchufar QOpenGLWidget despues.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class GLColor:
    r: int
    g: int
    b: int
    a: int = 255


@dataclass
class _DrawCommand:
    kind: str
    args: tuple


class GLRendererQt:
    """Espejo Qt de GLRenderer (source/gl_renderer.h)."""

    UPSTREAM = "source/gl_renderer.h"

    def __init__(self) -> None:
        self._commands: list[_DrawCommand] = []
        self._ortho: tuple[float, float, float, float] | None = None
        self._initialized = False

    def init(self) -> None:
        self._initialized = True

    def shutdown(self) -> None:
        self._initialized = False
        self._commands.clear()

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    def setOrtho(self, left: float, right: float, bottom: float, top: float) -> None:
        self._ortho = (left, right, bottom, top)

    def drawTexturedQuad(self, x, y, w, h, texture_id, color: GLColor) -> None:
        self._commands.append(_DrawCommand("textured_quad", (x, y, w, h, texture_id, color)))

    def drawColoredQuad(self, x, float_y, w, h, color: GLColor) -> None:
        self._commands.append(_DrawCommand("colored_quad", (x, float_y, w, h, color)))

    def drawRect(self, x, y, w, h, color: GLColor, line_width: float = 1.0) -> None:
        self._commands.append(_DrawCommand("rect", (x, y, w, h, color, line_width)))

    def drawLine(self, x1, y1, x2, y2, color: GLColor, width: float = 1.0) -> None:
        self._commands.append(_DrawCommand("line", (x1, y1, x2, y2, color, width)))

    def drawPolygon(self, vertices: tuple, color: GLColor) -> None:
        self._commands.append(_DrawCommand("polygon", (tuple(vertices), color)))

    def flush(self) -> int:
        count = len(self._commands)
        self._commands.clear()
        return count

    def pending(self) -> int:
        return len(self._commands)
