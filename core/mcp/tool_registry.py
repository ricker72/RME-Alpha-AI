"""MCP tool/resource/prompt contracts, verbatim from the desktop server.

Source of truth: ``mcp_server.py::tools()`` (names, descriptions, schemas)
plus ``rme://workspace/*`` resources and the ``rme_safe_map_change``
prompt. Any change here must mirror the desktop table; models interact
only with these semantic operations.
"""

from __future__ import annotations

from typing import Any

PROTOCOL_VERSION = "2025-06-18"
SERVER_NAME = "rme-alpha-ai"
SERVER_VERSION = "0.1.0"

TOOLS: tuple[dict[str, Any], ...] = (
    {"name": "rme_open_map", "description": "Open an OTBM through the certified importer.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "rme_planner_query", "description": "Query certified Planner knowledge; returns no mutation.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string", "minLength": 1}}, "required": ["query"]}},
    {"name": "rme_create_proposal", "description": "Create a semantic map proposal. Planner may require coordinates, town or other constraints.",
     "inputSchema": {"type": "object", "properties": {"request": {"type": "string", "minLength": 1}}, "required": ["request"]}},
    {"name": "rme_get_status", "description": "Read live RME Alpha AI, Core, world and audit status.", "inputSchema": {"type": "object"}},
    {"name": "rme_approve_proposal", "description": "Apply a previously previewed proposal only after explicit user confirmation.",
     "inputSchema": {"type": "object", "properties": {"proposal_id": {"type": "string"}, "confirm": {"type": "boolean"}}, "required": ["proposal_id", "confirm"]}},
    {"name": "rme_reject_proposal", "description": "Reject a pending proposal without changing the map.",
     "inputSchema": {"type": "object", "properties": {"proposal_id": {"type": "string"}}, "required": ["proposal_id"]}},
    {"name": "rme_list_proposal_blocks", "description": "List blocks from the current certified visual diff; read-only.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "rme_prepare_proposal_preview", "description": "Materialize the current proposal preview through the certified Core; non-committing.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "rme_prepare_proposal_preview_region", "description": "Request a bounded certified regional preview. Requires a Core implementation of materialize_ai_preview_region; never falls back to full-map generation.",
     "inputSchema": {"type": "object", "required": ["proposal_id", "coordinates", "max_tiles"], "properties": {
         "proposal_id": {"type": "string"},
         "coordinates": {"type": "array", "items": {"type": "object"}},
         "max_tiles": {"type": "integer", "minimum": 1}
     }}},
    {"name": "rme_preview_proposal_block", "description": "Preview one block from the current certified visual diff; read-only.",
     "inputSchema": {"type": "object", "properties": {"block_id": {"type": "string"}}, "required": ["block_id"]}},
    {"name": "rme_approve_proposal_block", "description": "Approve one certified diff block after explicit confirmation.",
     "inputSchema": {"type": "object", "properties": {"block_id": {"type": "string"}, "confirm": {"type": "boolean"}}, "required": ["block_id", "confirm"]}},
    {"name": "rme_cli_validate_request", "description": "Validate a bounded CLI request without writing or executing files.",
     "inputSchema": {"type": "object", "properties": {"operation": {"type": "string"}, "path": {"type": "string"}, "query": {"type": "string"}, "request": {"type": "string"}}, "required": ["operation"]}},
    {"name": "rme_cli_generate_batch", "description": "Generate a validated RME Alpha AI JSON spec and safe BAT file.",
     "inputSchema": {"type": "object", "properties": {"operation": {"type": "string"}, "path": {"type": "string"}, "query": {"type": "string"}, "request": {"type": "string"}, "spec_path": {"type": "string"}, "bat_path": {"type": "string"}}, "required": ["operation", "spec_path", "bat_path"]}},
    {"name": "rme_cli_execute_request", "description": "Execute one validated CLI operation through this authenticated MCP session.",
     "inputSchema": {"type": "object", "properties": {"operation": {"type": "string"}, "path": {"type": "string"}, "query": {"type": "string"}, "request": {"type": "string"}}, "required": ["operation"]}},
)

RESOURCES: tuple[dict[str, str], ...] = (
    {"uri": "rme://workspace/status", "name": "RME live status", "mimeType": "application/json"},
    {"uri": "rme://workspace/audit", "name": "RME audit events", "mimeType": "application/json"},
)

PROMPT: dict[str, str] = {
    "name": "rme_safe_map_change",
    "description": "Ask for a Planner-constrained map change with explicit scope.",
}

TOOL_NAMES: frozenset[str] = frozenset(tool["name"] for tool in TOOLS)

CLI_TOOLS: dict[str, str] = {
    "open_map": "rme_open_map",
    "planner_query": "rme_planner_query",
    "create_proposal": "rme_create_proposal",
}

__all__ = [
    "CLI_TOOLS",
    "PROMPT",
    "PROTOCOL_VERSION",
    "RESOURCES",
    "SERVER_NAME",
    "SERVER_VERSION",
    "TOOL_NAMES",
    "TOOLS",
]
