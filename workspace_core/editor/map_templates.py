"""Map templates — parity con templatemap*.cpp + templates.h.

Upstream trae mapas plantilla (76-74, 81, 854, classic). Etapa 6:
registry honesto de nombres conocidos por el arbol (sin datos de mapa
falsos); la carga real sigue via Core/OTBM.
"""
from __future__ import annotations

UPSTREAM = "source/templates.h, source/templatemap76-74.cpp, source/templatemap81.cpp, source/templatemap854.cpp, source/templatemapclassic.cpp"

KNOWN_TEMPLATES = ("classic", "76-74", "81", "854")


def is_known_template(name: str) -> bool:
    return str(name).casefold() in KNOWN_TEMPLATES


def describe() -> dict[str, object]:
    return {"upstream": UPSTREAM, "known": list(KNOWN_TEMPLATES)}
