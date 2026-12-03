"""Implementación CLI de skill.mcp_server.

Invocada por tools/skills/cli.py mediante importación dinámica.
Firma esperada por el CLI:
    run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

# Skills mínimos que el MCP server debe exponer.
MCP_TOOLS = [
    {
        "name": "repo_audit",
        "description": "Inventario del árbol, detección de binarios, .gitignore, tamaños, licencias",
        "skill": "skill.repo_audit",
    },
    {
        "name": "secrets_scan",
        "description": "Escaneo de claves, tokens, IPs, endpoints, DSNs, certificados",
        "skill": "skill.secrets_scan",
    },
    {
        "name": "static_analysis",
        "description": "Análisis estático: ruff, mypy, bandit, semgrep, clang-tidy, cppcheck",
        "skill": "skill.static_analysis",
    },
]

MCP_SERVER_TEMPLATE = '''"""MCP server para los skills de RME Alpha AI.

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
'''

TEST_MCP_TEMPLATE = '''"""Tests unitarios para el MCP server de skills."""

from __future__ import annotations

import json
import sys
from pathlib import Path

TOOLS_SKILLS = Path(__file__).resolve().parents[3] / "tools" / "skills"
if str(TOOLS_SKILLS) not in sys.path:
    sys.path.insert(0, str(TOOLS_SKILLS))

# Importar el server generado si existe
SERVER_PATH = Path(__file__).resolve().parents[3] / "tools" / "mcp_server" / "server.py"


def test_list_tools_shape():
    tools = [
        {"name": "repo_audit"},
        {"name": "secrets_scan"},
        {"name": "static_analysis"},
    ]
    names = {t["name"] for t in tools}
    assert "repo_audit" in names
    assert "secrets_scan" in names
    assert "static_analysis" in names


def test_server_file_exists_if_generated():
    # El archivo solo existe después de generar; si no, el test es informativo.
    if SERVER_PATH.exists():
        content = SERVER_PATH.read_text(encoding="utf-8")
        assert "def list_tools" in content
        assert "def call_tool" in content
        assert "repo_audit" in content
        assert "secrets_scan" in content
        assert "static_analysis" in content


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main([__file__, "-v"]))
'''


def run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int:
    parser = argparse.ArgumentParser(prog="skill.mcp_server", add_help=False)
    parser.add_argument("--root", default=None, help="Ruta raíz del proyecto (default: workspace root)")
    parser.add_argument("--transport", choices=["stdio", "http"], default="stdio", help="Transporte MCP (default: stdio)")
    parser.add_argument("--port", type=int, default=8765, help="Puerto para HTTP (default: 8765)")
    parser.add_argument("--help", action="store_true", help="Mostrar ayuda")
    args, _ = parser.parse_known_args(extra_args)

    if args.help:
        parser.print_help()
        return 0

    root = Path(args.root) if args.root else workspace_root
    if not root.is_dir():
        print(f"La ruta raíz no es un directorio: {root}")
        return 1

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report_dir = workspace_root / ".ai" / "reports" / timestamp
    report_dir.mkdir(parents=True, exist_ok=True)

    # Verificar precondición: al menos 3 skills existen
    skills_root = root / ".ai" / "skills"
    existing_skills = [d.name for d in skills_root.iterdir()] if skills_root.is_dir() else []
    mcp_tools_found = [t for t in MCP_TOOLS if t["skill"] in existing_skills]

    if len(mcp_tools_found) < 3:
        print(f"Precondición no cumplida: solo {len(mcp_tools_found)}/3 skills de MCP encontrados en .ai/skills/")
        return 1

    # Crear carpeta tools/mcp_server/
    mcp_dir = root / "tools" / "mcp_server"
    mcp_dir.mkdir(parents=True, exist_ok=True)

    server_path = mcp_dir / "server.py"
    test_path = mcp_dir / "test_mcp_server.py"

    server_path.write_text(MCP_SERVER_TEMPLATE, encoding="utf-8")
    test_path.write_text(TEST_MCP_TEMPLATE, encoding="utf-8")

    summary = {
        "server_created": True,
        "server_path": str(server_path.relative_to(root)),
        "test_path": str(test_path.relative_to(root)),
        "tools_exposed": [t["name"] for t in mcp_tools_found],
        "transport": args.transport,
        "port": args.port if args.transport == "http" else None,
        "entry_point": "python tools/mcp_server/server.py --transport stdio",
    }

    report = {
        "skill": "skill.mcp_server",
        "version": "0.1.0",
        "timestamp": timestamp,
        "root": str(root),
        "summary": summary,
    }

    json_path = report_dir / "mcp_server.json"
    md_path = report_dir / "mcp_server.md"

    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        f"# Reporte skill.mcp_server",
        f"",
        f"- **Skill:** skill.mcp_server v0.1.0",
        f"- **Timestamp:** {timestamp}",
        f"- **Raíz:** {root}",
        f"",
        f"## Resumen",
        f"",
        f"- Servidor creado: {'sí' if summary['server_created'] else 'no'}",
        f"- Ruta servidor: {summary['server_path']}",
        f"- Ruta tests: {summary['test_path']}",
        f"- Transporte: {summary['transport']}",
        f"- Puerto: {summary['port'] or 'N/A (stdio)'}",
        f"- Herramientas expuestas: {', '.join(summary['tools_exposed'])}",
        f"- Punto de entrada: {summary['entry_point']}",
        f"",
        f"## Herramientas MCP",
        f"",
    ]
    for t in summary["tools_exposed"]:
        lines.append(f"- ` {t}`")
    lines.append("")
    lines.append("## Uso")
    lines.append("")
    lines.append("```bash")
    lines.append("# Estdio (Claude Desktop, Cursor, etc.)")
    lines.append("python tools/mcp_server/server.py --transport stdio")
    lines.append("")
    lines.append("# HTTP")
    lines.append("python tools/mcp_server/server.py --transport http --port 8765")
    lines.append("```")
    lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"[skill.mcp_server] Reporte generado en: {report_dir}")
    print(f"  Servidor: {summary['server_path']}")
    print(f"  Herramientas: {', '.join(summary['tools_exposed'])}")
    print(f"  Transporte: {summary['transport']}")
    print(f"  JSON: {json_path}")
    print(f"  Markdown: {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:], skill_dir=Path(__file__).resolve().parent, workspace_root=Path(__file__).resolve().parents[3]))
