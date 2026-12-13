"""mcp_server_core/prompt_registry.py

Registro de prompts MCP (plantillas de interacción guiada). Los clientes pueden
descubrirlos y usarlos para generar solicitudes estructuradas al servidor.
"""

from __future__ import annotations

import threading
from typing import Any, Optional

from mcp_server_core.interfaces import PromptDefinition


class PromptRegistry:
    """Registro central de prompts MCP."""

    def __init__(self) -> None:
        self._prompts: dict[str, PromptDefinition] = {}
        self._lock = threading.RLock()

    def register(self, prompt: PromptDefinition) -> None:
        with self._lock:
            self._prompts[prompt.name] = prompt

    def unregister(self, name: str) -> bool:
        with self._lock:
            return self._prompts.pop(name, None) is not None

    def get(self, name: str) -> Optional[PromptDefinition]:
        with self._lock:
            return self._prompts.get(name)

    def list_prompts(self) -> list[PromptDefinition]:
        with self._lock:
            return list(self._prompts.values())

    def to_mcp_list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    "name": p.name,
                    "description": p.description,
                    "inputSchema": p.input_schema,
                }
                for p in self._prompts.values()
            ]

    def contains(self, name: str) -> bool:
        with self._lock:
            return name in self._prompts

    def clear(self) -> None:
        with self._lock:
            self._prompts.clear()


__all__ = ["PromptRegistry"]
