"""mcp_server_core — MCP Server modular y extensible para RME Alpha AI.

Este paquete contiene la arquitectura modular del servidor MCP, diseñada para
mantenerse independientemente del código principal del proyecto. Toda la
comunicación con RME Alpha AI se realiza a través del Project Adapter Layer
(rme_adapter), que usa WorkspaceServices / ICoreEngine sin importar el Core
certificado directamente.

Módulos:
- server.py           MCP Server Core (despacho, inicialización, capacidades)
- tool_registry.py    Registro de herramientas MCP
- resource_registry.py Registro de resources MCP
- prompt_registry.py  Registro de prompts MCP
- command_execution_engine.py  Ejecución controlada de operaciones
- project_context_manager.py   Contexto del proyecto (mapa, selección, metadatos)
- file_system_manager.py       Operaciones de archivos con protecciones
- build_integration.py         Integración con build/testing del proyecto
- diagnostics_engine.py        Diagnósticos y métricas
- validation_engine.py         Validación de parámetros
- security_layer.py            Niveles de permiso y control de acceso
- logging_system.py            Registro estructurado de operaciones
- error_handling.py            Gestión centralizada de errores
- response_management.py       Respuestas MCP estructuradas
- project_adapter/rme_adapter.py  Puente a RME Alpha AI (WorkspaceServices)

No importa workspace_core.adapter ni el Core certificado directamente.
"""

from __future__ import annotations

__version__ = "0.2.0"
__all__ = [
    "server",
    "tool_registry",
    "resource_registry",
    "prompt_registry",
    "command_execution_engine",
    "project_context_manager",
    "file_system_manager",
    "build_integration",
    "diagnostics_engine",
    "validation_engine",
    "security_layer",
    "logging_system",
    "error_handling",
    "response_management",
    "project_adapter",
]
