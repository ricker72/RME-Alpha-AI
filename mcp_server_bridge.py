"""mcp_server_bridge.py

Ensamblador que conecta el mcp_server.py existente (punto de entrada STDIO,
proxy hacia RME Alpha AI por IPC autenticado) con la arquitectura modular
de mcp_server_core/.

Responsabilidades:
- Instanciar McpServerCore (mcp_server_core.server)
- Conectar ICoreProjectAdapter con WorkspaceServices del proyecto
- Registrar handlers de las 24 herramientas nuevas del registro modular
- Exponer una API unificada que mcp_server.py puede usar para:
    * tools/list  (originales + nuevas)
    * tools/call  (despachar nuevas herramientas vía modular core)
    * get_status  (estado combinado)
- Mantener 100% de compatibilidad con las 14 herramientas originales de mcp_server.py

Diseño:
- mcp_server.py sigue siendo el owner del protocolo STDIO y del proxy IPC.
- Este bridge solo extiende el despacho de herramientas y el estado.
- No se modifica el comportamiento de ninguna herramienta original.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Optional

from mcp_server_core.server import McpServerCore, PROTOCOL_VERSION, SERVER_NAME, SERVER_VERSION
from mcp_server_core.interfaces import ICoreProjectAdapter, CommandResult
from workspace_core.interfaces import CoreOperationResult
from mcp_server_core.response_management import success, failure, mcp_tool_response
from mcp_server_core.validation_engine import ValidationEngine
from mcp_server_core.security_layer import SecurityLayer
from mcp_server_core.logging_system import LoggingSystem
from mcp_server_core.diagnostics_engine import DiagnosticsEngine
from mcp_server_core.command_execution_engine import CommandExecutionEngine
from mcp_server_core.tool_registry import ToolRegistry, ToolDefinition
from mcp_server_core.interfaces import (
    PERMISSION_READ, PERMISSION_WRITE, PERMISSION_EXECUTE, PERMISSION_ADMIN,
)
from mcp_server_core.project_adapter.rme_adapter import RmeProjectAdapter

from mcp_notifications import NotificationManager, McpNotification
from mcp_event_bus import ProjectEventBus, ProjectEvent

from mcp_build_system import BuildSystem
from rme_alpha.dsl_executor import DSLExecutor, execute_dsl
from rme_alpha.context_injection import create_context_injector



class McpServerBridge:
    """Conecta mcp_server.py con la arquitectura modular de mcp_server_core/."""

    def __init__(
        self,
        services: Any,
        *,
        workspace_root: str,
        enable_write: bool = True,
        enable_execute: bool = True,
        enable_admin: bool = True,
    ) -> None:
        # --- Capa modular ---
        self.adapter = RmeProjectAdapter(services)
        self.server_core = McpServerCore(self.adapter, _ResponseManagerAdapter())
        self.validation_engine = ValidationEngine()
        self.security_layer = SecurityLayer(
            workspace_root=workspace_root,
            enable_write=enable_write,
            enable_execute=enable_execute,
            enable_admin=enable_admin,
        )
        self.logging_system = LoggingSystem()
        self.diagnostics_engine = DiagnosticsEngine(self.adapter)
        self.command_engine = CommandExecutionEngine(self.adapter)
        self.tool_registry = ToolRegistry()

        # --- Sistema de comunicación bidireccional (Flujo B: Proyecto → Agente) ---
        self.notification_manager = NotificationManager()
        self.event_bus = ProjectEventBus()
        # Suscribir el event bus al notification manager: cuando el proyecto
        # publica un evento, se reenvía como notificación MCP a clientes suscritos.
        self.event_bus.subscribe(self._on_project_event)
        # ----------------------------------------------------------------

        # --- Sistema de construcción inteligente (Fase 6) ---
        self.build_system = BuildSystem(
            workspace_root=workspace_root,
            services=services,
            adapter=self.adapter,
            operation_tracker=None,  # usa el propio del BuildSystem o el del bridge si existe
            security=self.security_layer,
        )
        # ----------------------------------------------------------------

        # --- Registro de handlers de las herramientas nuevas ---
        self._handlers: dict[str, Callable] = {}
        self._lock = threading.RLock()
        self._services = services

        # Métricas del bridge
        self.diagnostics_engine.set_metric("bridge_version", "0.2.0")
        self.diagnostics_engine.set_metric("tools_registered", 0)

        self._register_dsl_translation_tool()

    # ------------------------------------------------------------------
    # Registro de herramientas nuevas
    # ------------------------------------------------------------------

    def register_tool(
        self,
        name: str,
        description: str,
        input_schema: dict[str, Any],
        output_schema: dict[str, Any],
        category: str,
        permission_level: str,
        handler: Callable[[dict[str, Any], Optional[str]], Any],
        *,
        destructive: bool = False,
        requires_open_map: bool = False,
    ) -> None:
        """Registra una herramienta nueva en el registro modular y en el core."""
        tool = ToolDefinition(
            name=name,
            description=description,
            input_schema=input_schema,
            output_schema=output_schema,
            category=category,
            permission_level=permission_level,
            destructive=destructive,
            requires_open_map=requires_open_map,
        )
        self.tool_registry.register(tool)
        self.server_core.register_tool_handler(name, handler)
        self.command_engine.register_handler(name, handler)
        self._handlers[name] = handler
        with self._lock:
            self.diagnostics_engine.set_metric("tools_registered", self.tool_registry.count())

    def get_registered_tools(self) -> list[dict[str, Any]]:
        """Devuelve las herramientas nuevas en formato MCP tools/list."""
        return self.tool_registry.to_mcp_list()

    # ------------------------------------------------------------------
    # Despacho unificado de herramientas (llamado desde mcp_server.py)
    # ------------------------------------------------------------------

    def dispatch_tool_call(
        self,
        name: str,
        args: dict[str, Any],
        client_name: Optional[str] = None,
    ) -> Any:
        """Despacha una llamada a una herramienta.

        Si la herramienta es una de las originales de mcp_server.py, devuelve
        None para que mcp_server.py la maneje como siempre.
        Si es una herramienta nueva del registro modular, la ejecuta vía
        command_engine y devuelve el resultado estructurado.
        """
        # Las herramientas originales las maneja mcp_server.py directamente.
        # Este bridge solo intercepta las nuevas herramientas registradas.
        if name not in self._handlers:
            return None  # mcp_server.py manejará la herramienta original

        # --- Validación de parámetros ---
        v_decision = self.validation_engine.validate_tool_args(name, args)
        if not v_decision.valid:
            self.logging_system.log_error(name, v_decision.reason, v_decision.blocker)
            return failure(v_decision.reason, v_decision.blocker)

        # --- Validación de seguridad (permiso) ---
        required_level = self.security_layer.permission_for_tool(name)
        s_decision = self.security_layer.can_execute(name, required_level)
        if not s_decision.allowed:
            self.logging_system.log_error(name, s_decision.reason, s_decision.blocker)
            return failure(s_decision.reason, s_decision.blocker)

        # --- Ejecución directa del handler ---
        handler = self._handlers.get(name)
        if handler is None:
            return None
        import uuid as _uuid
        raw_result = handler(args, client_name=client_name)
        # Normalizar el resultado a CommandResult
        if isinstance(raw_result, CommandResult):
            result = raw_result
        elif isinstance(raw_result, CoreOperationResult):
            result = CommandResult(
                ok=bool(raw_result.ok),
                message=str(getattr(raw_result, "message", "")),
                blocker=getattr(raw_result, "blocker", None),
                payload=getattr(raw_result, "payload", None),
                operation_id=str(_uuid.uuid4()),
            )
        elif isinstance(raw_result, dict):
            result = CommandResult(
                ok=bool(raw_result.get("ok", True)),
                message=str(raw_result.get("message", "")),
                blocker=raw_result.get("blocker"),
                payload=raw_result.get("payload"),
                operation_id=raw_result.get("operation_id") or str(_uuid.uuid4()),
            )
        else:
            result = CommandResult(ok=True, message=str(raw_result), payload=raw_result, operation_id=str(_uuid.uuid4()))

        # --- Logging ---
        self.logging_system.log_operation(
            result.operation_id or name,
            "tool_call",
            {"tool": name, "client": client_name, "ok": result.ok, "blocker": result.blocker},
        )

        return mcp_tool_response(result)

    def get_tools_list_extension(self) -> list[dict[str, Any]]:
        """Devuelve la lista de herramientas nuevas para anexar a tools/list de mcp_server.py."""
        return self.get_registered_tools()

    # ------------------------------------------------------------------
    # Estado del servidor modular
    # ------------------------------------------------------------------

    def get_modular_status(self) -> dict[str, Any]:
        """Devuelve el estado del servidor modular para combinar con el de mcp_server.py."""
        core_status = self.server_core.get_status()
        diag_status = self.diagnostics_engine.get_status()
        return {
            "modular_server": {
                "version": SERVER_VERSION,
                "protocol_version": PROTOCOL_VERSION,
                "session_id": self.server_core.session_id,
                "tools_count": self.tool_registry.count(),
                "core_ready": core_status.get("core_ready", False),
                "map_loaded": core_status.get("map_loaded", False),
            },
            "diagnostics": diag_status,
            "notifications": {
                "connected_clients": len(self.notification_manager.get_connected_clients()),
                "total_sent": self.notification_manager.total_sent(),
                "event_bus_count": self.event_bus.count(),
            },
        }

    # ------------------------------------------------------------------
    # Comunicación bidireccional: Flujo B (Proyecto → Agente IA)
    # ------------------------------------------------------------------

    def register_mcp_client(self, client_name: str) -> None:
        """Registra un cliente MCP conectado para recibir notificaciones."""
        self.notification_manager.register_client(client_name)

    def unregister_mcp_client(self, client_name: str) -> None:
        """Elimina un cliente MCP y sus notificaciones pendientes."""
        self.notification_manager.unregister_client(client_name)

    def subscribe_mcp_client(self, client_name: str, events: tuple[str, ...]) -> None:
        """Actualiza las suscripciones de eventos de un cliente MCP."""
        self.notification_manager.subscribe_events(client_name, events)

    def update_client_ping(self, client_name: str) -> None:
        """Actualiza el último ping de un cliente MCP."""
        self.notification_manager.update_ping(client_name)

    def publish_notification(
        self,
        method: str,
        params: dict[str, Any],
        *,
        client_names: Optional[tuple[str, ...]] = None,
        event_type: Optional[str] = None,
    ) -> int:
        """Publica una notificación MCP a clientes suscritos (Flujo B).

        Devuelve el número de clientes a los que se encoló.
        """
        return self.notification_manager.publish(
            method=method,
            params=params,
            client_names=client_names,
            event_type=event_type,
        )

    def pop_notifications(self, client_name: str, limit: int = 100):
        """Devuelve y elimina las notificaciones pendientes para un cliente."""
        return self.notification_manager.pop_pending(client_name, limit=limit)

    def pending_notification_count(self, client_name: str) -> int:
        """Devuelve el número de notificaciones pendientes para un cliente."""
        return self.notification_manager.pending_count(client_name)

    def _on_project_event(self, event: ProjectEvent) -> None:
        """Callback interno: cuando el proyecto publica un evento, se reenvía
        como notificación MCP a los clientes suscritos."""
        self.publish_notification(
            method="notifications/message",
            params={
                "event_id": event.event_id,
                "event_type": event.event_type,
                "source": event.source,
                "severity": event.severity,
                "payload": event.payload,
                "timestamp": event.timestamp,
            },
            event_type=event.event_type,
        )

    # ------------------------------------------------------------------
    # API para publicar eventos desde el proyecto (llamado por WorkspaceServices)
    # ------------------------------------------------------------------

    def publish_project_event(
        self,
        event_type: str,
        source: str,
        payload: dict[str, Any],
        severity: str = "info",
    ) -> str:
        """Publica un evento del proyecto en el bus. El evento se reenvía
        automáticamente como notificación MCP a clientes suscritos.

        Devuelve el event_id del evento publicado.
        """
        return self.event_bus.publish(
            event_type=event_type,
            source=source,
            payload=payload,
            severity=severity,
        )

    def get_project_events(self, limit: int = 100) -> list[dict[str, Any]]:
        """Devuelve el historial de eventos del proyecto."""
        return self.event_bus.get_history(limit=limit)

    def get_project_events_by_type(self, event_type: str, limit: int = 100) -> list[dict[str, Any]]:
        """Devuelve eventos del proyecto de un tipo concreto."""
        return self.event_bus.get_events_by_type(event_type, limit=limit)

    # ------------------------------------------------------------------
    # Sistema de construcción inteligente (Fase 6)
    # ------------------------------------------------------------------

    def execute_build_instruction(
        self,
        *,
        instruction: str,
        client_name: Optional[str] = None,
        auto_apply: bool = False,
    ) -> dict[str, Any]:
        """Ejecuta el flujo de 12 pasos del sistema de construcción inteligente.

        Delegado a BuildSystem. Devuelve el resultado completo de la operación.
        """
        return self.build_system.execute_instruction(
            instruction=instruction,
            client_name=client_name,
            tool="rme_execute_build_instruction",
            auto_apply=auto_apply,
        )

    def get_build_operation(self, operation_id: str) -> Optional[dict[str, Any]]:
        """Devuelve el registro de una operación de construcción."""
        return self.build_system.get_operation(operation_id)

    def get_recent_build_operations(self, limit: int = 50) -> list[dict[str, Any]]:
        """Devuelve las operaciones de construcción más recientes."""
        return self.build_system.get_recent_operations(limit=limit)

    def get_build_operations_by_status(self, status: str, limit: int = 50) -> list[dict[str, Any]]:
        """Devuelve operaciones de construcción filtradas por estado."""
        return self.build_system.get_operations_by_status(status=status, limit=limit)

    def get_build_operation_count(self) -> int:
        """Devuelve el número total de operaciones de construcción registradas."""
        return self.build_system.count()

    # ------------------------------------------------------------------
    # Integración con WorkspaceServices para las herramientas nuevas
    # ------------------------------------------------------------------

    def _wrap_handler(self, method_name: str) -> Callable:
        """Crea un handler que delega en un método de WorkspaceServices."""
        def handler(args: dict[str, Any], client_name: Optional[str] = None) -> Any:
            service = getattr(self.services, method_name.split("_")[-1], None)
            # Se implementa por herramienta específica en el registro de herramientas.
            raise KeyError(f"No wrapper for {method_name}")
        return handler



    # ------------------------------------------------------------------
    # Hook: Traducción DSL para RME-DSL-1.0
    # ------------------------------------------------------------------

    def _register_dsl_translation_tool(self) -> None:
        """Registra la herramienta de traducción DSL en el bridge."""
        self.register_tool(
            name='rme_dsl_translate',
            description='Traduce un prompt de usuario a DSL RME-DSL-1.0',
            input_schema={
                'type': 'object',
                'properties': {
                    'prompt': {'type': 'string', 'description': 'Prompt del usuario en lenguaje natural'},
                    'biome': {'type': 'string', 'description': 'Bioma objetivo', 'default': 'default'},
                },
                'required': ['prompt'],
            },
            output_schema={
                'type': 'object',
                'properties': {
                    'status': {'type': 'string'},
                    'biome': {'type': 'string'},
                    'prompt': {'type': 'string'},
                },
            },
            category='dsl',
            permission_level=PERMISSION_READ,
            handler=self._handle_dsl_translate,
        )

    def _handle_dsl_translate(self, args: dict[str, Any],
                              client_name: Optional[str] = None) -> Any:
        """Maneja la traducción de prompt de usuario a DSL.

        Recibe un prompt en lenguaje natural y devuelve información
        para que el modelo genere el DSL RME-DSL-1.0 correspondiente.
        """
        user_prompt = args.get('prompt', '')
        biome = args.get('biome', 'default')

        # Inyectar contexto de brushes disponibles para el bioma
        try:
            injector = create_context_injector()
            brushes = injector.get_available_brushes(biome)
            brush_names = [b['name'] for b in brushes[:50]]
        except Exception:
            brush_names = []

        return {
            'status': 'ready',
            'biome': biome,
            'prompt': user_prompt,
            'available_brushes': brush_names,
            'note': 'Use estos brushes para construir el DSL RME-DSL-1.0',
        }


class _ResponseManagerAdapter:
    """Adapta la interfaz de response_management a lo que McpServerCore espera."""
    def mcp_tool_response(self, result: Any) -> dict[str, Any]:
        from mcp_server_core.response_management import mcp_tool_response as _mtr
        return _mtr(result)


__all__ = ["McpServerBridge"]
