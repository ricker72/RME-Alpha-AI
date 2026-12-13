"""MCP server para los skills de RME Alpha AI.

Expone repo_audit, secrets_scan y static_analysis como herramientas MCP.
Transporte: stdio (default) o HTTP.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

# Ruta al workspace (se ajusta al instalar el paquete).
WORKSPACE_ROOT = Path(__file__).resolve().parents[2]


def list_tools() -> list[dict]:
    return [
        {
            "name": "repo_audit",
            "description": "Inventario del árbol, detección de binarios, .gitignore, tamaños, licencias",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "root": {"type": "string", "description": "Ruta raíz a auditar"}
                },
            },
        },
        {
            "name": "secrets_scan",
            "description": "Escaneo de claves, tokens, IPs, endpoints, DSNs, certificados",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "root": {"type": "string", "description": "Ruta raíz a escanear"}
                },
            },
        },
        {
            "name": "static_analysis",
            "description": "Análisis estático: ruff, mypy, bandit, semgrep, clang-tidy, cppcheck",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "root": {"type": "string", "description": "Ruta raíz a analizar"}
                },
            },
        },
    ]


async def call_tool(name: str, arguments: dict) -> dict:
    root = arguments.get("root", str(WORKSPACE_ROOT))
    if name == "repo_audit":
        from tools.skills import cli as skills_cli
        return {"ok": True, "tool": name, "root": root, "note": "Ejecutar: python -m tools.skills run skill.repo_audit --root <root>"}
    if name == "secrets_scan":
        return {"ok": True, "tool": name, "root": root, "note": "Ejecutar: python -m tools.skills run skill.secrets_scan --root <root>"}
    if name == "static_analysis":
        return {"ok": True, "tool": name, "root": root, "note": "Ejecutar: python -m tools.skills run skill.static_analysis --root <root>"}
    return {"ok": False, "error": f"Herramienta desconocida: {name}"}


def main_stdio() -> int:
    print("MCP server RME Alpha AI listo (stdio). Herramientas: repo_audit, secrets_scan, static_analysis", file=sys.stderr)
    # Bucle stdio simple: leer líneas JSON, responder líneas JSON.
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            print(json.dumps({"jsonrpc": "2.0", "error": {"code": -32700, "message": "Parse error"}}))
            continue
        method = msg.get("method")
        if method == "initialize":
            print(json.dumps({
                "jsonrpc": "2.0",
                "id": msg.get("id"),
                "result": {"capabilities": {"tools": {}}},
            }))
        elif method == "tools/list":
            print(json.dumps({
                "jsonrpc": "2.0",
                "id": msg.get("id"),
                "result": {"tools": list_tools()},
            }))
        elif method == "tools/call":
            params = msg.get("params", {}) or {}
            result = call_tool(params.get("name", ""), params.get("arguments", {}))
            print(json.dumps({
                "jsonrpc": "2.0",
                "id": msg.get("id"),
                "result": result,
            }))
        else:
            print(json.dumps({
                "jsonrpc": "2.0",
                "error": {"code": -32601, "message": f"Método no encontrado: {method}"},
            }))
        sys.stdout.flush()
    return 0


def main_http(port: int) -> int:
    try:
        from http.server import HTTPServer, BaseHTTPRequestHandler
    except ImportError:
        print("http.server no disponible", file=sys.stderr)
        return 1

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length)
            try:
                msg = json.loads(body)
            except json.JSONDecodeError:
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b'{"error":"parse error"}')
                return
            method = msg.get("method")
            if method == "tools/list":
                resp = {"jsonrpc": "2.0", "id": msg.get("id"), "result": {"tools": list_tools()}}
            elif method == "tools/call":
                params = msg.get("params", {}) or {}
                resp = {"jsonrpc": "2.0", "id": msg.get("id"), "result": call_tool(params.get("name", ""), params.get("arguments", {}))}
            else:
                resp = {"jsonrpc": "2.0", "error": {"code": -32601, "message": f"Método no encontrado: {method}"}}
            data = json.dumps(resp).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format, *args):
            return  # silenciar logs HTTP

    server = HTTPServer(("127.0.0.1", port), Handler)
    print(f"MCP server RME Alpha AI escuchando en http://127.0.0.1:{port}", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="mcp_server", description="MCP server para skills RME Alpha AI")
    parser.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.transport == "http":
        sys.exit(main_http(args.port))
    else:
        sys.exit(main_stdio())
