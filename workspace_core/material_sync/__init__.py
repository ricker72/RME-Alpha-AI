"""Sincronizador de materiales desde el client folder (Fase 0: cimientos).

Lee el pack de Tibia activo de Preferencias y lo compara contra el árbol
``resources/data-<tag>/`` para detectar IDs muertos, IDs nuevos sin cobertura
y atributos desactualizados, XML por XML.

Reglas de seguridad (no negociables):
- Solo lectura sobre el client folder; nunca se escribe fuera de data-<tag>.
- ``resources/materials`` (base 15.24) es intocable.
- Sin diff confirmado no hay escritura; cada escritura deja backup ``.bak``.
- La API key de Zen solo vive en memoria o en ``OPENCODE_ZEN_API_KEY``.
"""
from __future__ import annotations

TARGETS = ("items_xml", "tilesets", "brushs", "borders")

TARGET_DESCRIPTIONS = {
    "items_xml": "items.xml (nombres y roles desde appearances)",
    "tilesets": "tilesets/ (~100 ficheros de paleta)",
    "brushs": "brushs/ (16 ficheros de brushes)",
    "borders": "borders/ (grupos de borde editoriales)",
}

DEFAULT_VERSION_TAG = "15.30"

__all__ = ["TARGETS", "TARGET_DESCRIPTIONS", "DEFAULT_VERSION_TAG"]
