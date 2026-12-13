"""mcp_server_core/project_adapter — Project Adapter Layer.

Este paquete contiene el único puente entre el MCP Server Core y el proyecto
RME Alpha AI. Toda la comunicación con el proyecto se realiza a través de
WorkspaceServices / ICoreEngine, nunca importando el Core certificado
directamente.

Módulos:
- rme_adapter.py: implementación de ICoreProjectAdapter para RME Alpha AI.
"""

from __future__ import annotations

__all__ = ["rme_adapter"]
