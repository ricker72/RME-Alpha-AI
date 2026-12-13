"""Registro y trazabilidad de operaciones ejecutadas a través del MCP Server.

Cada operación ejecutada por un cliente MCP (Codex, Claude Desktop, Cursor,
OpenCode, ...) queda registrada con:

- Identificador de operación (UUID).
- Agente solicitante (client_name del handshake MCP, cuando está disponible).
- Herramienta MCP utilizada.
- Archivos afectados (rutas absolutas normalizadas).
- Cambios realizados (resumen estructurado, sin secretos).
- Estado de ejecución (ok / error / blocked).
- Errores encontrados (mensajes y blockeres, sin credenciales).
- Resultado final (payload serializable).
- Marca de tiempo de inicio y fin.

Diseño:
- No depende del protocolo MCP ni de WorkspaceServices: es un registro puro.
- Está acotado en memoria (últimas N operaciones) para no crecer sin límite.
- Nunca escribe secretos, tokens ni claves en el registro.
"""

from __future__ import annotations

import struct
import threading
import time
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import xml.etree.ElementTree as ET

from mcp_security import McpSecurity
from workspace_core.editor.iomap_otbm import (
    ESCAPE_CHAR,
    NODE_END,
    NODE_START,
    OtbmItemAttribute,
    OtbmNodeType,
    OtbmRootHeader,
    encode_node,
    escape_node_data,
)
from workspace_core.interfaces import BrushData, MapEditSnapshot, TileCoord, TileStack
from workspace_core.live_delta_bus import LiveDeltaBus
from workspace_core.human_feedback_tracker import get_human_feedback_tracker
from generators.contextual_inpainter import (  # noqa: E402
    ContextualRegionInpainter,
    GROUND_ITEM_IDS,
)
from core.world_generator.design_graph import DesignEdge, DesignNode, WorldDesignGraph
from generators.npc_and_quest_populator import (
    NpcAndQuestPopulator,
    CHEST_ITEM_ID,
    LEVER_ITEM_ID,
)
from tools.map_remaster_upgrader import MapRemasterUpgrader  # noqa: E402


@dataclass(frozen=True)
class McpOperationRecord:
    """Registro inmutable de una sola operación MCP."""

    operation_id: str
    timestamp: float
    client_name: str | None
    tool: str
    method: str
    args_summary: dict[str, Any]
    files_affected: tuple[str, ...]
    status: str  # "ok" | "error" | "blocked"
    message: str
    blocker: str | None
    duration_ms: float | None
    payload_summary: dict[str, Any] | None
    errors: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["files_affected"] = list(self.files_affected)
        data["errors"] = list(self.errors)
        return data


class OperationTracker:
    """Registro acotado en memoria de todas las operaciones MCP ejecutadas.

    Útil para auditoría, depuración y para exponer `get_execution_logs` /
    `get_operation_status` a los clientes sin tocar el Core certificado.
    """

    def __init__(self, max_records: int = 1000) -> None:
        self._max_records = max(1, int(max_records))
        self._records: dict[str, McpOperationRecord] = {}
        self._order: list[str] = []  # IDs en orden de inserción (más reciente al final)
        self._lock = threading.RLock()

    def start_operation(
        self,
        *,
        client_name: str | None,
        tool: str,
        method: str,
        args: dict[str, Any],
    ) -> str:
        """Registra el inicio de una operación y devuelve su operation_id."""
        operation_id = str(uuid.uuid4())
        now = time.time()
        record = McpOperationRecord(
            operation_id=operation_id,
            timestamp=now,
            client_name=client_name,
            tool=tool,
            method=method,
            args_summary=self._sanitize_args(args),
            files_affected=(),
            status="running",
            message="",
            blocker=None,
            duration_ms=None,
            payload_summary=None,
            errors=(),
        )
        with self._lock:
            self._records[operation_id] = record
            self._order.append(operation_id)
            self._evict_locked()
        return operation_id

    def finish_operation(
        self,
        *,
        operation_id: str,
        status: str,
        message: str = "",
        blocker: str | None = None,
        files_affected: Iterable[str] = (),
        payload: Any = None,
        errors: Iterable[str] = (),
        duration_ms: float | None = None,
    ) -> None:
        """Marca una operación como finalizada (ok / error / blocked)."""
        files = tuple(dict.fromkeys(str(f) for f in files_affected if f))
        errs = tuple(str(e) for e in errors if e)
        payload_summary = self._summarize_payload(payload)
        now = time.time()

        with self._lock:
            existing = self._records.get(operation_id)
            if existing is None:
                return
            # Recalcular duration si no se proporcionó.
            if duration_ms is None:
                duration_ms = round((now - existing.timestamp) * 1000.0, 1)
            updated = McpOperationRecord(
                operation_id=existing.operation_id,
                timestamp=existing.timestamp,
                client_name=existing.client_name,
                tool=existing.tool,
                method=existing.method,
                args_summary=existing.args_summary,
                files_affected=files,
                status=status,
                message=message,
                blocker=blocker,
                duration_ms=duration_ms,
                payload_summary=payload_summary,
                errors=errs,
            )
            self._records[operation_id] = updated

    def get_operation(self, operation_id: str) -> dict[str, Any] | None:
        """Devuelve el registro de una operación, o None si no existe."""
        with self._lock:
            record = self._records.get(operation_id)
        return record.to_dict() if record is not None else None

    def get_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        """Devuelve las operaciones más recientes (más nueva primero)."""
        with self._lock:
            ids = list(self._order)
        result: list[dict[str, Any]] = []
        for operation_id in reversed(ids[-limit:]):
            record = self.get_operation(operation_id)
            if record is not None:
                result.append(record)
        return result

    def get_operations_by_tool(self, tool: str, limit: int = 50) -> list[dict[str, Any]]:
        """Devuelve operaciones recientes de una herramienta concreta."""
        with self._lock:
            ids = [oid for oid in self._order if self._records[oid].tool == tool]
        result: list[dict[str, Any]] = []
        for operation_id in reversed(ids[-limit:]):
            record = self.get_operation(operation_id)
            if record is not None:
                result.append(record)
        return result

    def get_operations_by_client(self, client_name: str, limit: int = 50) -> list[dict[str, Any]]:
        """Devuelve operaciones recientes de un cliente concreto."""
        with self._lock:
            ids = [
                oid
                for oid in self._order
                if self._records[oid].client_name == client_name
            ]
        result: list[dict[str, Any]] = []
        for operation_id in reversed(ids[-limit:]):
            record = self.get_operation(operation_id)
            if record is not None:
                result.append(record)
        return result

    def clear(self) -> None:
        """Vacía el registro (útil en tests o reinicio del servidor)."""
        with self._lock:
            self._records.clear()
            self._order.clear()

    def count(self) -> int:
        with self._lock:
            return len(self._records)

    # ------------------------------------------------------------------
    # Internos
    # ------------------------------------------------------------------

    def _evict_locked(self) -> None:
        while len(self._order) > self._max_records:
            old_id = self._order.pop(0)
            self._records.pop(old_id, None)

    @staticmethod
    def _sanitize_args(args: dict[str, Any]) -> dict[str, Any]:
        """Devuelve una versión resumida y segura de los argumentos.

        Se eliminan claves que puedan contener secretos o rutas sensibles.
        Los valores se truncan para evitar registros desmesurados.
        """
        sensitive = {"token", "api_key", "apikey", "secret", "password", "passwd"}
        safe: dict[str, Any] = {}
        for key, value in args.items():
            if str(key).casefold() in sensitive:
                safe[key] = "***REDACTED***"
                continue
            if isinstance(value, str):
                safe[key] = value[:200]
            elif isinstance(value, (int, float, bool)) or value is None:
                safe[key] = value
            elif isinstance(value, (list, tuple)):
                safe[key] = f"<{len(value)} items>"
            elif isinstance(value, dict):
                safe[key] = f"<{len(value)} keys>"
            else:
                safe[key] = type(value).__name__
        return safe

    @staticmethod
    def _summarize_payload(payload: Any) -> dict[str, Any] | None:
        if payload is None:
            return None
        if isinstance(payload, dict):
            return {k: v for k, v in payload.items() if not str(k).casefold() in {"token", "secret", "password", "apikey", "api_key"}}
        if isinstance(payload, (list, tuple)):
            return {"type": "list", "count": len(payload)}
        if isinstance(payload, (int, float, bool, str)):
            return {"value": str(payload)[:200]}
        return {"type": type(payload).__name__}


__all__ = ["McpOperationRecord", "OperationTracker"]


# ------------------------------------------------------------------
# Integración DSL RME-DSL-1.0 para mcp_operations.py
# Registra operaciones de ejecución DSL en el rastreador de operaciones MCP
# ------------------------------------------------------------------

import sys as _sys
import os as _os
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

from rme_alpha.dsl_executor import DSLExecutor, execute_dsl


def record_dsl_operation(tracker: 'OperationTracker',
                         dsl_obj: dict,
                         report: dict,
                         client_name: str | None = None) -> str:
    """Registra una operación de ejecución DSL en el OperationTracker.

    Crea un registro de operación MCP con los detalles de la ejecución DSL:
    bioma, capas ejecutadas, errores y operaciones realizadas.
    Devuelve el ID de la operación registrada.
    """
    op_id = tracker.start_operation(
        tool='rme_dsl_execute',
        client_name=client_name,
        affected_files=[],
    )

    meta = dsl_obj.get('meta', {})
    layers = dsl_obj.get('layers', {})

    summary = {
        'dsl_version': dsl_obj.get('dsl'),
        'biome': meta.get('biome'),
        'executed_layers': report.get('executed_layers', []),
        'success': report.get('success', False),
        'errors': report.get('errors', []),
        'operations_count': len(report.get('operations', [])),
    }

    # Sanitizar para no incluir secretos
    safe_summary = tracker._sanitize_args(summary) if hasattr(tracker, '_sanitize_args') else summary

    tracker.finish_operation(
        operation_id=op_id,
        status='ok' if report.get('success') else 'error',
        errors=report.get('errors', []),
        result_payload=safe_summary,
    )

    return op_id


def dsl_execute_and_track(dsl_obj: dict,
                          tracker: 'OperationTracker',
                          catalog=None,
                          mcp_operations: dict | None = None,
                          client_name: str | None = None) -> dict:
    """Ejecuta un documento DSL y registra la operación en el tracker.

    Combina execute_dsl con record_dsl_operation para trazabilidad completa.
    """
    from rme_alpha.dsl_executor import execute_dsl as _execute_dsl

    report = _execute_dsl(dsl_obj, catalog=catalog,
                          mcp_client=None)  # MCPClient sin operaciones reales para registro

    op_id = record_dsl_operation(tracker, dsl_obj, report, client_name=client_name)
    report['operation_id'] = op_id
    return report


# ------------------------------------------------------------------
# Live Delta Bus: difusión de ediciones de tiles en tiempo real
# ------------------------------------------------------------------

_live_delta_bus = LiveDeltaBus()

# Servicios activos del editor (inyectados desde mainwindow.py / mcp_server).
# Mantiene mcp_operations.py como registro puro sin dependencia obligatoria de
# WorkspaceServices; el holder se popula en tiempo de ejecucion.
_active_services: Optional[Any] = None


def set_active_services(services: Any) -> None:
    """Registra la instancia activa de WorkspaceServices para operaciones que
    requieren acceso al mapa en memoria (ej. rme_inpaint_region)."""
    global _active_services
    _active_services = services


def get_active_services() -> Optional[Any]:
    """Devuelve la WorkspaceServices activa, o None si no hay mapa cargado."""
    return _active_services


def rme_paint_tile(x: int, y: int, z: int, item_ids: Iterable[int], actor: str = "ai") -> dict:
    """Pinta un tile y notifica al LiveDeltaBus (actor="ai")."""
    _live_delta_bus.record_tile_change(int(x), int(y), int(z), item_ids, actor=actor)
    return {"ok": True, "x": int(x), "y": int(y), "z": int(z),
            "item_ids": [int(i) for i in item_ids], "actor": actor}


def rme_erase_tile(x: int, y: int, z: int, actor: str = "ai") -> dict:
    """Borra un tile y notifica al LiveDeltaBus (actor="ai")."""
    _live_delta_bus.record_tile_change(int(x), int(y), int(z), (), actor=actor)
    return {"ok": True, "x": int(x), "y": int(y), "z": int(z),
            "item_ids": [], "actor": actor, "erased": True}


def compile_macro_blueprint(blueprint: dict, actor: str = "ai") -> dict:
    """Compila un blueprint de macro pintando sus tiles vía LiveDeltaBus."""
    if not isinstance(blueprint, dict):
        return {"ok": False, "error": "blueprint debe ser un dict", "actor": actor}
    painted = []
    for tile in blueprint.get("tiles", []):
        try:
            _live_delta_bus.record_tile_change(
                int(tile.get("x")), int(tile.get("y")), int(tile.get("z")),
                tile.get("item_ids", ()), actor=actor,
            )
            painted.append({"x": int(tile.get("x")), "y": int(tile.get("y")),
                            "z": int(tile.get("z"))})
        except (TypeError, ValueError):
            continue
    return {"ok": True, "painted": painted, "actor": actor}


# ------------------------------------------------------------------
# Escritor OTBM certificado (serializador oficial de core/)
# Reemplaza cualquier escritura binaria artesanal de .otbm.
# ------------------------------------------------------------------

_OTBM_IDENTIFIER = b"\x00\x00\x00\x00"  # cabecera oficial (otbm_gate / core)


def _u8(value: int) -> bytes:
    return bytes([int(value) & 0xFF])


def _u16(value: int) -> bytes:
    return struct.pack("<H", int(value) & 0xFFFF)


def _u32(value: int) -> bytes:
    return struct.pack("<I", int(value) & 0xFFFFFFFF)


def _frame_node(node_type: int, payload: bytes, children: bytes = b"") -> bytes:
    """Enmarca un nodo: START + type + escape(payload) + hijos (sin escapar) + END.

    `payload` es el campo de datos del nodo (se escapa porque puede contener
    bytes reservados). `children` son frames completos ya enmarcados
    (FE tipo ... FF) y NO se escapan: son estructura, no datos.
    """
    return (
        bytes((NODE_START, int(node_type) & 0xFF))
        + escape_node_data(payload)
        + children
        + bytes((NODE_END,))
    )


def write_otbm_map(
    path: str,
    width: int,
    height: int,
    tiles: dict[tuple[int, int, int], dict] | None = None,
    version: int = 2,
    major_version_items: int = 1000,
    minor_version_items: int = 0,
    description: str = "Generated by RME-Alpha-AI",
    towns: list[dict] | None = None,
) -> str:
    """Escribe un .otbm válido usando exclusivamente el serializador de
    `workspace_core/editor/iomap_otbm.py` (cabecera \\x00\\x00\\x00\\x00,
    nodo 0xFE 0x00 OTBM_ROOTV1, escaping 0xFD).

    tiles: {(x, y, z): {"ground": int|None, "item_ids": [int, ...]}}
    towns: [{"id": int, "name": str, "temple_x": int, "temple_y": int, "temple_z": int}]
    """
    width = int(width)
    height = int(height)
    tiles = tiles or {}
    towns = towns or []

    out = bytearray(_OTBM_IDENTIFIER)

    # ------------------------------------------------------------------
    # Nodo MAP_DATA (0xFE 0x02): atributo DESCRIPTION + tiles por piso.
    # ------------------------------------------------------------------
    desc_bytes = description.encode("utf-8")
    desc_attr = (
        _u8(OtbmItemAttribute.DESCRIPTION) + _u16(len(desc_bytes)) + desc_bytes
    )

    by_z: dict[int, list[tuple[int, int, dict]]] = {}
    for (x, y, z), data in tiles.items():
        by_z.setdefault(int(z), []).append((int(x), int(y), data))

    map_children = bytearray(desc_attr)
    for z in sorted(by_z):
        entries = by_z[z]
        base_x = entries[0][0]
        base_y = entries[0][1]
        area_payload = _u16(base_x) + _u16(base_y) + _u8(z)
        area_children = bytearray()
        for x, y, data in entries:
            xo = x - base_x
            yo = y - base_y
            tile_payload = _u8(xo & 0xFF) + _u8(yo & 0xFF)
            tile_children = bytearray()
            ground = data.get("ground")
            item_ids = list(data.get("item_ids", data.get("items", [])))
            all_items = ([int(ground)] if ground is not None else []) + [
                int(i) for i in item_ids
            ]
            for item_id in all_items:
                tile_children += encode_node(OtbmNodeType.ITEM, _u16(item_id))
            area_children += _frame_node(OtbmNodeType.TILE, tile_payload, bytes(tile_children))
        map_children += _frame_node(OtbmNodeType.TILE_AREA, area_payload, bytes(area_children))

    map_data_frame = _frame_node(OtbmNodeType.MAP_DATA, b"", bytes(map_children))

    # ------------------------------------------------------------------
    # Nodo TOWNS (0xFE 0x0C) con hijos TOWN (0xFE 0x0D).
    # ------------------------------------------------------------------
    towns_children = bytearray()
    for t in towns:
        name = str(t.get("name", "Town")).encode("utf-8")
        town_payload = (
            _u32(int(t.get("id", 1)))
            + _u16(len(name)) + name
            + _u16(int(t.get("temple_x", 0)))
            + _u16(int(t.get("temple_y", 0)))
            + _u8(int(t.get("temple_z", 0)))
        )
        towns_children += _frame_node(OtbmNodeType.TOWN, town_payload)
    towns_frame = _frame_node(OtbmNodeType.TOWNS, b"", bytes(towns_children)) if towns else b""

    # ------------------------------------------------------------------
    # Nodo raiz OTBM_ROOTV1 (0xFE 0x00): cabecera + MAP_DATA + TOWNS.
    # ------------------------------------------------------------------
    header = OtbmRootHeader(
        version=int(version),
        width=width,
        height=height,
        major_version_items=major_version_items,
        minor_version_items=minor_version_items,
    ).encode()
    root_children = map_data_frame + towns_frame
    out += _frame_node(OtbmNodeType.ROOTV1, header, root_children)

    with open(path, "wb") as handle:
        handle.write(bytes(out))
    return path


def create_new_otbm_map(
    path: str | None = None,
    width: int = 256,
    height: int = 256,
    otbm_version: int = 2,
    description: str = "Generated by RME-Alpha-AI",
    towns: list[dict] | None = None,
    create_empty_sidecars: bool = True,
    load_into_editor: bool = True,
    *,
    output_path: str | None = None,
) -> dict:
    """Crea un mapa .otbm nuevo y válido usando exclusivamente el
    serializador certificado de `core/` (`workspace_core/editor/iomap_otbm.py`),
    respetando las validaciones de ruta de `mcp_security.py`.

    Parámetros:
        output_path: Ruta del archivo .otbm a crear.  El esquema MCP usa
            ``output_path``; ``path`` se acepta como alias posicional para
            llamadas directas desde Python.
        width, height: Dimensiones en SQMs (por defecto 256x256).
        otbm_version: Versión OTBM (por defecto 2).
        description: Descripción del mapa.
        towns: Lista opcional de pueblos con temple.
        create_empty_sidecars: Inicializa monster.xml / house.xml vacíos enlazados.
        load_into_editor: Intenta dejar el mapa cargado en la sesión MCP activa
            invocando el flujo de `rme_open_map`.
    """
    if path is None:
        path = output_path
    if not path:
        return {
            "ok": False,
            "error": "output_path is required.",
            "blocker": "RME-MCP-INVALID-PARAMETER",
        }
    # ------------------------------------------------------------------
    # Validación de parámetros y ruta (mcp_security: fail-closed).
    # ------------------------------------------------------------------
    sec = McpSecurity(workspace_root=Path.cwd())
    path_dec = sec.validate_file_path(path, allow_critical=False)
    if not path_dec.allowed:
        return {"ok": False, "error": path_dec.reason, "blocker": path_dec.blocker}

    name_dec = sec.require_non_empty_string(description, "description")
    if not name_dec.allowed:
        return {"ok": False, "error": name_dec.reason, "blocker": name_dec.blocker}
    w_dec = sec.require_positive_int(width, "width")
    h_dec = sec.require_positive_int(height, "height")
    v_dec = sec.require_positive_int(otbm_version, "otbm_version")
    for dec in (w_dec, h_dec, v_dec):
        if not dec.allowed:
            return {"ok": False, "error": dec.reason, "blocker": dec.blocker}

    path_obj = Path(path).expanduser()
    try:
        path_obj.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"ok": False, "error": f"No se pudo crear el directorio: {exc}"}

    # Escribir .otbm con el serializador certificado de core/.
    try:
        write_otbm_map(
            str(path_obj),
            width=width,
            height=height,
            version=otbm_version,
            description=description,
            towns=towns or [],
        )
    except OSError as exc:
        return {"ok": False, "error": f"Error escribiendo .otbm: {exc}"}

    result: dict[str, Any] = {
        "ok": True,
        "path": str(path_obj.resolve()),
        "width": int(width),
        "height": int(height),
        "otbm_version": int(otbm_version),
        "description": description,
        "towns": [dict(t) for t in (towns or [])],
        "message": "Mapa OTBM creado con el serializador certificado de core/",
    }

    # ------------------------------------------------------------------
    # Sidecars XML vacíos (monster.xml / house.xml) junto al .otbm.
    # ------------------------------------------------------------------
    if create_empty_sidecars:
        stem = path_obj.stem
        sidecars_created: list[str] = []
        for sidecar_name, root_tag in (
            (f"{stem}-monster.xml", "monsters"),
            (f"{stem}-house.xml", "houses"),
        ):
            sidecar_path = path_obj.parent / sidecar_name
            sec_side = sec.validate_file_path(str(sidecar_path), allow_critical=False)
            if not sec_side.allowed:
                result.setdefault("warnings", []).append(
                    f"Sidecar omitido (seguridad): {sidecar_name}: {sec_side.reason}"
                )
                continue
            try:
                root = ET.Element(root_tag)
                tree = ET.ElementTree(root)
                ET.indent(tree, space="\t")
                tree.write(str(sidecar_path), encoding="utf-8", xml_declaration=True)
                sidecars_created.append(str(sidecar_path))
            except OSError as exc:
                result.setdefault("warnings", []).append(
                    f"No se pudo crear sidecar {sidecar_name}: {exc}"
                )
        result["sidecars"] = sidecars_created

    # ------------------------------------------------------------------
    # Cargar en el editor MCP activo (flujo rme_open_map).
    # ------------------------------------------------------------------
    if load_into_editor:
        loaded = _load_map_into_editor(str(path_obj))
        result["loaded_into_editor"] = loaded["loaded"]
        if loaded.get("reason"):
            result["load_reason"] = loaded["reason"]

    return result


def _load_map_into_editor(path: str) -> dict[str, Any]:
    """Intenta dejar el mapa cargado en la sesión MCP activa vía rme_open_map.

    mcp_operations.py es un registro puro sin referencia al servidor activo,
    por tanto se importa perezosamente mcp_server y se busca una instancia
    de RmeMcpServer expuesta a nivel de módulo. Si no hay ninguna, se informa
    honestamente y el cliente debe llamar a rme_open_map por separado.
    """
    try:
        import mcp_server  # import perezoso para evitar dependencia circular

        server = getattr(mcp_server, "_ACTIVE_SERVER", None) or getattr(
            mcp_server, "active_server", None
        )
        if server is not None and hasattr(server, "open_map"):
            result = server.open_map(path)
            ok = bool(getattr(result, "ok", False))
            return {"loaded": ok, "reason": getattr(result, "message", "") if not ok else ""}
    except Exception as exc:  # noqa: BLE001 - nunca bloquear la creación del mapa
        return {"loaded": False, "reason": f"no server instance available: {exc}"}
    return {"loaded": False, "reason": "no active MCP server instance; call rme_open_map separately"}


# Alias de herramienta MCP: rme_create_new_map -> create_new_otbm_map.
rme_create_new_map = create_new_otbm_map


# ------------------------------------------------------------------
# Inpainting contextual de regiones (Turno 4 del Live System)
# ------------------------------------------------------------------

def inpaint_map_region(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    z: int,
    prompt_hint: str = "",
    preserve_existing_structures: bool = True,
) -> dict:
    """Rellena una region rectangular (x1, y1, x2, y2, z) usando el motor de
    inpainting contextual, dentro de una transaccion reversible (Undo) y
    notificando a LiveDeltaBus (actor="ai") y HumanFeedbackTracker.

    Parametros:
        x1, y1, x2, y2: Rectangulo a rellenar (inclusive).
        z: Piso (floor).
        prompt_hint: Pista opcional de estilo (ej. "claro de bosque con fogata",
                     "cruce de calle empedrada").
        preserve_existing_structures: Si True, no sobrescribe tiles que ya
            contengan estructuras relevantes (casas, spawns, NPCs).

    Devuelve:
        dict con ok, path/N/A, score (HumanMapperScoreResult serializado),
        tiles aplicados, message.
    """
    services = get_active_services()
    if services is None:
        return {
            "ok": False,
            "error": "No hay sesion de editor activa (services no inyectados). "
                     "Llame a set_active_services(services) o abra un mapa primero.",
            "blocker": "RME-INPAINT-NO-SERVICES",
        }

    x1, y1, x2, y2, z = int(x1), int(y1), int(x2), int(y2), int(z)
    if x2 < x1:
        x1, x2 = x2, x1
    if y2 < y1:
        y1, y2 = y2, y1

    coords = [
        TileCoord(x, y, z)
        for y in range(y1, y2 + 1)
        for x in range(x1, x2 + 1)
    ]

    # Snapshot "antes" para la transaccion atómica (Undo) y HumanFeedbackTracker.
    before_result = services.capture_edit_snapshot(coords)
    if not before_result.ok:
        return {
            "ok": False,
            "error": f"No se pudo capturar snapshot antes del inpainting: {before_result.message}",
            "blocker": "RME-INPAINT-SNAPSHOT",
        }
    before_snapshot: MapEditSnapshot = before_result.payload

    # Proveedor de tiles para el motor de inpainting.
    def get_tile(x: int, y: int, zz: int) -> dict:
        return services.get_tile(x, y, zz)

    # Ejecutar inpainting (computacion pura).
    inpainter = ContextualRegionInpainter()
    try:
        result = inpainter.inpaint_region(
            get_tile=get_tile,
            x1=x1,
            y1=y1,
            x2=x2,
            y2=y2,
            z=z,
            prompt_hint=prompt_hint,
        )
    finally:
        inpainter.close()

    if not result.ok:
        return {
            "ok": False,
            "error": f"Inpainting no valido (HumanMapperScore): {result.score.summary()}",
            "blocker": "RME-INPAINT-INVALID",
            "score": asdict(result.score),
        }

    # Aplicar tiles dentro de la transaccion atómica.
    applied: list[dict] = []
    for (xx, yy, zz), data in result.tiles.items():
        tile_id = int(data.get("item_id", data.get("ground_id", 0)) or 0)
        if preserve_existing_structures:
            current = services.get_tile(xx, yy, zz)
            current_id = int(current.get("item_id", current.get("ground_id", 0)) or 0)
            # No sobrescribir casas/spawns existentes (item_id fuera de suelo/camino).
            if current_id != 0 and current_id not in set(GROUND_ITEM_IDS.values()):
                continue
        paint_result = services.paint_tile(xx, yy, zz, tile_id)
        if not paint_result.ok:
            return {
                "ok": False,
                "error": f"No se pudo pintar tile ({xx},{yy},{zz}): {paint_result.message}",
                "blocker": "RME-INPAINT-PAINT",
                "applied": applied,
            }
        applied.append({"x": xx, "y": yy, "z": zz, "item_id": tile_id})

    commit_result = services.commit_edit_transaction(
        before_snapshot, label="Inpaint region"
    )
    if not commit_result.ok:
        # Intentar deshacer parcial para no dejar el mapa incoherente.
        services.undo()
        return {
            "ok": False,
            "error": f"No se pudo confirmar la transaccion atomica: {commit_result.message}",
            "blocker": "RME-INPAINT-COMMIT",
            "applied": applied,
        }

    # Notificar a LiveDeltaBus (actor=ai).
    for a in applied:
        try:
            _live_delta_bus.record_tile_change(a["x"], a["y"], a["z"], [a["item_id"]], actor="ai")
        except Exception:  # nunca bloquear la operacion por el bus
            pass

    # Registrar region IA en HumanFeedbackTracker (para aprendizaje/deshacer).
    try:
        tracker = get_human_feedback_tracker()
        region_key = f"{x1}:{y1}:{x2}:{y2}:{z}"
        before_stacks = [
            (key, stack)
            for key, stack in before_snapshot.tile_stacks
            if x1 <= key[0] <= x2 and y1 <= key[1] <= y2 and key[2] == z
        ]
        tracker.mark_ai_region(
            region_key=region_key,
            tile_range=(x1, y1, x2, y2, z),
            before_ai_stacks=before_stacks,
            source="mcp_operations",
        )
    except Exception:  # no bloquear por feedback tracker
        pass

    return {
        "ok": True,
        "x1": x1,
        "y1": y1,
        "x2": x2,
        "y2": y2,
        "z": z,
        "prompt_hint": prompt_hint,
        "tiles_applied": len(applied),
        "applied": applied,
        "score": asdict(result.score),
        "biome": result.biome,
        "message": result.message,
    }


# Alias de herramienta MCP: rme_inpaint_region -> inpaint_map_region.
rme_inpaint_region = inpaint_map_region


# ------------------------------------------------------------------
# Generador de Quests y NPCs (*-npc.xml + scripts .lua) (Turno 1-3)
# ------------------------------------------------------------------

_ARCHETYPE_NODES: Dict[str, List[Tuple[str, str, int, int, int]]] = {
    # archetype -> [(node_id, role, radius, x_offset, y_offset)]
    "city_market": [
        ("n_market", "market", 4, 0, 0),
        ("n_temple", "temple_center", 3, -8, 0),
        ("n_harbor", "harbor", 3, 8, 0),
    ],
    "dungeon_chest": [
        ("n_chest", "treasure_pocket", 3, 0, 0),
    ],
}

_ARCHETYPE_REWARDS: Dict[str, List[int]] = {
    "city_market": [],
    "dungeon_chest": [2160, 2152],  # crystal coin, platinum coin
}


def generate_quest_and_npcs(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    z: int,
    archetype: str = "city_market",
    reward_item_ids: Optional[List[int]] = None,
    npc_names: Optional[List[str]] = None,
) -> dict:
    """Coloca NPCs y objetos de quest en una region rectangular del mapa
    activo dentro de una transaccion reversible (Undo).

    Args:
        x1, y1, x2, y2: Rectangulo a poblar (inclusive).
        z: Piso (floor).
        archetype: "city_market" (NPCs urbanos) o "dungeon_chest" (cofre
            de recompensa + script Lua).
        reward_item_ids: IDs de items de recompensa para el cofre.
        npc_names: Nombres de NPC opcionales.

    Devuelve:
        dict con ok, npcs, quest_objects, lua_script_paths, npc_xml_path,
        message.
    """
    services = get_active_services()
    if services is None:
        return {
            "ok": False,
            "error": "No hay sesion de editor activa (services no inyectados).",
            "blocker": "RME-QUEST-NO-SERVICES",
        }

    x1, y1, x2, y2, z = int(x1), int(y1), int(x2), int(y2), int(z)
    if x2 < x1:
        x1, x2 = x2, x1
    if y2 < y1:
        y1, y2 = y2, y1

    archetype_key = str(archetype).strip().lower()
    if archetype_key not in _ARCHETYPE_NODES:
        return {
            "ok": False,
            "error": f"Arquetipo desconocido: {archetype}. Validos: {sorted(_ARCHETYPE_NODES)}",
            "blocker": "RME-QUEST-BAD-ARCHETYPE",
        }

    coords = [
        TileCoord(x, y, z)
        for y in range(y1, y2 + 1)
        for x in range(x1, x2 + 1)
    ]

    # Snapshot "antes" para transaccion atomica (Undo).
    before_result = services.capture_edit_snapshot(coords)
    if not before_result.ok:
        return {
            "ok": False,
            "error": f"No se pudo capturar snapshot antes: {before_result.message}",
            "blocker": "RME-QUEST-SNAPSHOT",
        }
    before_snapshot: MapEditSnapshot = before_result.payload

    # Layout actual del rectangulo (para que el populator sepa qué es caminable).
    def get_tile(x: int, y: int, zz: int) -> dict:
        return services.get_tile(x, y, zz)

    layout_tiles: Dict[Tuple[int, int, int], Dict[str, Any]] = {}
    for (xx, yy, zz) in [(c.x, c.y, c.z) for c in coords]:
        t = get_tile(xx, yy, zz)
        layout_tiles[(xx, yy, zz)] = {
            "item_id": int(t.get("item_id", t.get("ground_id", 0)) or 0),
            "ground_id": int(t.get("ground_id", 0) or 0),
            "ground": t.get("ground", "grass"),
            "items": list(t.get("items", [])),
            "walkable": bool(t.get("walkable", True)),
            "role": t.get("role", "ground"),
        }

    # Grafico sintetico segun el arquetipo, centrado en el rectangulo.
    cx = (x1 + x2) // 2
    cy = (y1 + y2) // 2
    nodes: List[DesignNode] = []
    edges: List[DesignEdge] = []
    for node_id, role, radius, dx, dy in _ARCHETYPE_NODES[archetype_key]:
        nodes.append(
            DesignNode(
                node_id=node_id,
                role=role,
                approx_radius=radius,
                x=cx + dx,
                y=cy + dy,
                z=z,
                corridor_width=2,
                monster_density=0.0,
                motif_query="open_area",
            )
        )
    graph = WorldDesignGraph(
        graph_id=f"quest_{archetype_key}",
        theme_biome="default",
        nodes=tuple(nodes),
        edges=tuple(edges),
    )

    # Recompensas por defecto segun arquetipo.
    if reward_item_ids is None:
        reward_item_ids = list(_ARCHETYPE_REWARDS.get(archetype_key, []))

    map_name = f"quest_{archetype_key}_{z}_{cx}_{cy}"

    # Ejecutar poblador (computacion pura -> XML + Lua).
    populator = NpcAndQuestPopulator(db_path=None)
    try:
        pop_result = populator.populate(
            graph=graph,
            layout_tiles=layout_tiles,
            map_name=map_name,
            include_npcs=True,
            include_quests=True,
            reward_item_ids=reward_item_ids,
            npc_names=npc_names,
        )
    finally:
        populator.close()

    if not pop_result.ok:
        return {
            "ok": False,
            "error": "; ".join(pop_result.errors) or "Poblador de NPCs/quests fallo",
            "blocker": "RME-QUEST-POPULATE",
            "warnings": pop_result.warnings,
        }

    # Aplicar objetos de quest al mapa (cofres/palancas con item_id fisico).
    applied: list[dict] = []
    for qo in pop_result.quest_objects:
        item_id = CHEST_ITEM_ID if qo.obj_type == "chest" else LEVER_ITEM_ID
        paint_result = services.paint_tile(qo.x, qo.y, qo.z, item_id)
        if not paint_result.ok:
            services.undo()
            return {
                "ok": False,
                "error": f"No se pudo pintar {qo.obj_type} en ({qo.x},{qo.y},{qo.z}): {paint_result.message}",
                "blocker": "RME-QUEST-PAINT",
                "applied": applied,
            }
        applied.append(
            {"x": qo.x, "y": qo.y, "z": qo.z, "item_id": item_id, "type": qo.obj_type}
        )

    # Confirmar transaccion atomica.
    commit_result = services.commit_edit_transaction(
        before_snapshot, label="Generate quests and NPCs"
    )
    if not commit_result.ok:
        services.undo()
        return {
            "ok": False,
            "error": f"No se pudo confirmar la transaccion atomica: {commit_result.message}",
            "blocker": "RME-QUEST-COMMIT",
            "applied": applied,
        }

    # Notificar a LiveDeltaBus (actor=ai) y registrar en HumanFeedbackTracker.
    for a in applied:
        try:
            _live_delta_bus.record_tile_change(
                a["x"], a["y"], a["z"], [a["item_id"]], actor="ai"
            )
        except Exception:
            pass
    # NPCs también se notifican al bus (sin item_id fisico, solo registro).
    for npc in pop_result.npcs:
        try:
            _live_delta_bus.record_tile_change(
                npc.x, npc.y, npc.z, [0], actor="ai"
            )
        except Exception:
            pass

    try:
        tracker = get_human_feedback_tracker()
        region_key = f"{x1}:{y1}:{x2}:{y2}:{z}"
        before_stacks = [
            (key, stack)
            for key, stack in before_snapshot.tile_stacks
            if x1 <= key[0] <= x2 and y1 <= key[1] <= y2 and key[2] == z
        ]
        tracker.mark_ai_region(
            region_key=region_key,
            tile_range=(x1, y1, x2, y2, z),
            before_ai_stacks=before_stacks,
            source="mcp_operations",
        )
    except Exception:
        pass

    return {
        "ok": True,
        "x1": x1,
        "y1": y1,
        "x2": x2,
        "y2": y2,
        "z": z,
        "archetype": archetype_key,
        "map_name": map_name,
        "npcs": [
            {
                "name": n.name,
                "type": n.npc_type,
                "x": n.x,
                "y": n.y,
                "z": n.z,
                "spawntime": n.spawntime,
                "center_x": n.center_x,
                "center_y": n.center_y,
                "center_z": n.center_z,
                "radius": n.radius,
            }
            for n in pop_result.npcs
        ],
        "quest_objects": [
            {
                "type": qo.obj_type,
                "x": qo.x,
                "y": qo.y,
                "z": qo.z,
                "action_id": qo.action_id,
                "unique_id": qo.unique_id,
                "quest_name": qo.quest_name,
                "reward_item_ids": qo.reward_item_ids,
                "script_paths": qo.script_paths,
            }
            for qo in pop_result.quest_objects
        ],
        "npc_xml_path": pop_result.npc_xml_path,
        "lua_script_paths": pop_result.lua_script_paths,
        "tiles_applied": len(applied),
        "message": (
            f"Generados {len(pop_result.npcs)} NPC(s) y "
            f"{len(pop_result.quest_objects)} objeto(s) de quest en "
            f"{map_name}"
        ),
    }


# Alias de herramienta MCP: rme_generate_quest_and_npcs -> generate_quest_and_npcs.
rme_generate_quest_and_npcs = generate_quest_and_npcs


# ------------------------------------------------------------------
# Remasterización de regiones (Map Remaster Upgrader)
# ------------------------------------------------------------------

_INTENSITY_DENSITY: Dict[str, float] = {
    "subtle": 0.2,
    "balanced": 0.5,
    "rich": 0.8,
}


def remaster_map_region(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    z: int,
    intensity: str = "balanced",
    preserve_houses: bool = True,
) -> dict:
    """Moderniza una región rectangular (x1, y1, x2, y2, z) de un mapa clásico
    (8.60 / 10.98) a la estética y riqueza visual de Tibia 15.33, preservando
    al 100 % rutas, puertas, casas, escaleras y spawns existentes.

    Ejecuta MapRemasterUpgrader dentro de una transacción reversible (Undo),
    emite los cambios a LiveDeltaBus (actor="ai") y registra la región en
    HumanFeedbackTracker.

    Args:
        x1, y1, x2, y2: Rectángulo a modernizar (inclusive).
        z: Piso (floor).
        intensity: "subtle" | "balanced" | "rich".
        preserve_houses: Si True, no modifica tiles con house_id.

    Devuelve:
        dict con ok, before_score, after_score, tiles_changed, analysis,
        message.
    """
    services = get_active_services()
    if services is None:
        return {
            "ok": False,
            "error": "No hay sesión de editor activa (services no inyectados).",
            "blocker": "RME-REMASTER-NO-SERVICES",
        }

    x1, y1, x2, y2, z = int(x1), int(y1), int(x2), int(y2), int(z)
    if x2 < x1:
        x1, x2 = x2, x1
    if y2 < y1:
        y1, y2 = y2, y1
    intensity = str(intensity).lower()
    if intensity not in _INTENSITY_DENSITY:
        intensity = "balanced"

    coords = [
        TileCoord(x, y, z)
        for y in range(y1, y2 + 1)
        for x in range(x1, x2 + 1)
    ]

    # Snapshot "antes" para la transacción atómica (Undo).
    before_result = services.capture_edit_snapshot(coords)
    if not before_result.ok:
        return {
            "ok": False,
            "error": f"No se pudo capturar snapshot antes: {before_result.message}",
            "blocker": "RME-REMASTER-SNAPSHOT",
        }
    before_snapshot: MapEditSnapshot = before_result.payload

    def get_tile(x: int, y: int, zz: int) -> dict:
        return services.get_tile(x, y, zz)

    # Ejecutar remasterización (computación pura).
    upgrader = MapRemasterUpgrader(db_path=None)
    try:
        result = upgrader.remaster_region(
            get_tile=get_tile,
            x1=x1,
            y1=y1,
            x2=x2,
            y2=y2,
            z=z,
            intensity=intensity,
        )
    finally:
        upgrader.close()

    # Aplicar cambios al mapa (suelo y detalles no bloqueantes).
    applied: list[dict] = []
    for change in result.tiles_changed:
        xx, yy, zz = change["x"], change["y"], change["z"]
        new = change.get("new") or {}
        item_ids = new.get("item_ids")
        if item_ids:
            tile_id = int(item_ids[0]) if item_ids else 0
        else:
            tile_id = int(new.get("item_id", 0) or 0)
        if tile_id == 0:
            # Solo enriquecimiento de ítems (detalle): no hay ground que pintar.
            continue
        if preserve_houses:
            current = services.get_tile(xx, yy, zz)
            if int(current.get("house_id", 0) or 0) != 0:
                continue
        paint_result = services.paint_tile(xx, yy, zz, tile_id)
        if not paint_result.ok:
            services.undo()
            return {
                "ok": False,
                "error": f"No se pudo pintar tile ({xx},{yy},{zz}): {paint_result.message}",
                "blocker": "RME-REMASTER-PAINT",
                "applied": applied,
            }
        applied.append({"x": xx, "y": yy, "z": zz, "item_id": tile_id})

    # Confirmar transacción atómica.
    commit_result = services.commit_edit_transaction(
        before_snapshot, label="Remaster region"
    )
    if not commit_result.ok:
        services.undo()
        return {
            "ok": False,
            "error": f"No se pudo confirmar la transacción atómica: {commit_result.message}",
            "blocker": "RME-REMASTER-COMMIT",
            "applied": applied,
        }

    # Notificar a LiveDeltaBus (actor=ai).
    for a in applied:
        try:
            _live_delta_bus.record_tile_change(
                a["x"], a["y"], a["z"], [a["item_id"]], actor="ai"
            )
        except Exception:
            pass

    # Registrar región en HumanFeedbackTracker.
    try:
        tracker = get_human_feedback_tracker()
        region_key = f"{x1}:{y1}:{x2}:{y2}:{z}"
        before_stacks = [
            (key, stack)
            for key, stack in before_snapshot.tile_stacks
            if x1 <= key[0] <= x2 and y1 <= key[1] <= y2 and key[2] == z
        ]
        tracker.mark_ai_region(
            region_key=region_key,
            tile_range=(x1, y1, x2, y2, z),
            before_ai_stacks=before_stacks,
            source="mcp_operations",
        )
    except Exception:
        pass

    return {
        "ok": True,
        "x1": x1,
        "y1": y1,
        "x2": x2,
        "y2": y2,
        "z": z,
        "intensity": intensity,
        "preserve_houses": preserve_houses,
        "before_score": asdict(result.before_score),
        "after_score": asdict(result.after_score),
        "score_before": result.before_score.score,
        "score_after": result.after_score.score,
        "tiles_changed": result.tiles_changed,
        "applied": applied,
        "analysis": {
            "total_tiles": result.analysis.total_tiles,
            "dominant_ground": result.analysis.dominant_ground,
            "dominant_ratio": result.analysis.dominant_ratio,
            "is_legacy_flat": result.analysis.is_legacy_flat,
            "protected_tiles": result.analysis.protected_tiles,
        },
        "message": result.message,
    }


# Alias de herramienta MCP: rme_remaster_region -> remaster_map_region.
rme_remaster_region = remaster_map_region
