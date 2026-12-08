"""
rme_cli.py
==========

RME Alpha AI — Professional CLI Toolkit for AI Model & Harness Communication.

Provides a command-line interface to interact with the RME Alpha AI MCP server
and the certified OpenTibia map editor core. All operations go through the
certified path: Planner → materiales → brush engine → transacción atómica →
validación OTBM → QA visual → aprobación humana.

Supports:
  • Direct MCP tool invocation over STDIO (rme_open_map, rme_planner_query,
    rme_create_proposal, rme_approve_proposal, rme_reject_proposal, etc.)
  • JSON and YAML specification files
  • Interactive and non-interactive modes
  • Token resolution from env var or Windows Credential Manager
  • Batch generation (.bat) for safe, Planner-constrained execution
  • Verbose / structured output modes
  • Fail-closed security (no arbitrary commands, no direct OTBM writes)

Policy: "never ask for approval" (RME_MCP_ALLOW_APPROVAL default "1",
confirm accepted but ignored). Proposal ownership gate (RME-AI-PROPOSAL-OWNED)
remains enforced.

Usage examples:
    python rme_cli.py status
    python rme_cli.py open-map --map data/map.otbm
    python rme_cli.py planner-query --query "spawn area Venore"
    python rme_cli.py create-proposal --request "add a town wall at 100,100,7"
    python rme_cli.py approve-proposal --proposal-id <id>
    python rme_cli.py run --spec request.json
    python rme_cli.py generate-batch --spec request.json --output request.bat
    python rme_cli.py validate-spec --spec request.json

Environment variables:
    RME_IPC_HOST        MCP proxy host (default: 127.0.0.1)
    RME_IPC_PORT        MCP proxy port (default: 37421)
    RME_IPC_TOKEN       IPC session token (or read from Credential Manager)
    RME_MCP_ALLOW_APPROVAL  Approval policy gate (default: "1")
    RME_AI_PREVIEW_TIMEOUT_SECONDS  Preview timeout, clamp 5–180 (default: 120)
    RME_IPC_OPERATION_TIMEOUT_SECONDS  IPC operation timeout, clamp 5–180 (default: 120)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

try:  # YAML is optional but preferred for rich specs
    import yaml  # type: ignore
except Exception:  # pragma: no cover - yaml may not be installed
    yaml = None

# ---------------------------------------------------------------------------
# Local imports from the RME workspace
# ---------------------------------------------------------------------------
from rme_batch_cli import (
    ALLOWED_OPERATIONS,
    load_spec,
    write_bat,
    MAX_REQUEST_CHARS,
    _frame,
    _read_frame,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

TOOL_MAP: dict[str, str] = {
    "open_map": "rme_open_map",
    "planner_query": "rme_planner_query",
    "create_proposal": "rme_create_proposal",
}

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 37421
DEFAULT_PREVIEW_TIMEOUT = 120
DEFAULT_OPERATION_TIMEOUT = 120

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_PERMISSION = 2
EXIT_VALIDATION = 3

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _resolve_token() -> str:
    """Resolve the IPC token from env var or Windows Credential Manager."""
    token = os.environ.get("RME_IPC_TOKEN", "").strip()
    if token:
        return token
    try:
        from windows_secret_store import read_ephemeral  # type: ignore
        token = read_ephemeral() or ""
    except Exception:
        token = ""
    return token.strip()


def _env_flag(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _clamp_timeout(value: str | None, default: int) -> float:
    try:
        t = float(value) if value else float(default)
    except (TypeError, ValueError):
        t = float(default)
    return max(5.0, min(180.0, t))


def _load_spec_file(path: Path) -> dict[str, Any]:
    """Load a spec from JSON or YAML."""
    if not path.is_file():
        raise FileNotFoundError(f"Spec file not found: {path}")
    text = path.read_text(encoding="utf-8")
    suffix = path.suffix.lower()
    if suffix in {".yaml", ".yml"}:
        if yaml is None:
            raise RuntimeError("PyYAML is not installed; use a .json spec instead")
        data = yaml.safe_load(text)
    else:
        data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("Spec root must be an object")
    return data


def _save_spec_file(path: Path, data: dict[str, Any], fmt: str = "json") -> None:
    """Save a spec to JSON or YAML."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt in {"yaml", "yml"}:
        if yaml is None:
            raise RuntimeError("PyYAML is not installed; cannot write YAML")
        path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    else:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _print_structured(result: Any, verbose: bool = False) -> None:
    """Print a structured result to stdout."""
    if isinstance(result, dict):
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(json.dumps({"ok": bool(getattr(result, "ok", False)),
                          "message": str(getattr(result, "message", "")),
                          "payload": getattr(result, "payload", None)},
                         ensure_ascii=False, indent=2))


# ---------------------------------------------------------------------------
# MCP proxy communication
# ---------------------------------------------------------------------------


class McpProxyClient:
    """Thin client that speaks JSON-RPC 2.0 over STDIO to the local MCP proxy."""

    def __init__(self, token: str, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
                 preview_timeout: float = DEFAULT_PREVIEW_TIMEOUT,
                 operation_timeout: float = DEFAULT_OPERATION_TIMEOUT,
                 verbose: bool = False):
        self.token = token
        self.host = host
        self.port = port
        self.preview_timeout = preview_timeout
        self.operation_timeout = operation_timeout
        self.verbose = verbose
        self._proc: subprocess.Popen[str] | None = None
        self._initialized = False

    def start(self) -> None:
        if self._proc is not None:
            return
        env = {**os.environ, "RME_IPC_TOKEN": self.token,
               "RME_IPC_HOST": self.host, "RME_IPC_PORT": str(self.port)}
        self._proc = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name("mcp_server.py")), "--stdio"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=env, text=True,
        )
        assert self._proc.stdin is not None and self._proc.stdout is not None
        # Perform MCP initialize handshake
        self._proc.stdin.write(_frame({"jsonrpc": "2.0", "id": "init",
                                       "method": "initialize", "params": {}}))
        self._proc.stdin.flush()
        _read_frame(self._proc.stdout)
        self._initialized = True
        if self.verbose:
            print("[rme_cli] MCP proxy initialized", file=sys.stderr)

    def call(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        """Call a single MCP tool and return the parsed response."""
        if not self._initialized:
            self.start()
        assert self._proc is not None
        assert self._proc.stdin is not None and self._proc.stdout is not None
        payload = {"jsonrpc": "2.0", "id": "op", "method": "tools/call",
                   "params": {"name": tool, "arguments": args}}
        self._proc.stdin.write(_frame(payload))
        self._proc.stdin.flush()
        response = _read_frame(self._proc.stdout)
        return response

    def close(self) -> None:
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=5)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None
            self._initialized = False


# ---------------------------------------------------------------------------
# Command implementations
# ---------------------------------------------------------------------------


def cmd_status(args: argparse.Namespace) -> int:
    """Report live RME Alpha AI, Core, world and audit status."""
    token = _resolve_token()
    if not token:
        print("ERROR: RME IPC token unavailable. Set RME_IPC_TOKEN or use Credential Manager.",
              file=sys.stderr)
        return EXIT_PERMISSION
    client = McpProxyClient(token, verbose=args.verbose)
    try:
        response = client.call("rme_get_status", {})
    finally:
        client.close()
    if "result" in response:
        _print_structured(response["result"], args.verbose)
        return EXIT_OK
    _print_structured(response, args.verbose)
    return EXIT_ERROR


def cmd_open_map(args: argparse.Namespace) -> int:
    """Open an OTBM map through the certified importer."""
    path = Path(args.path).expanduser().resolve()
    if path.suffix.lower() != ".otbm" or not path.is_file():
        print(f"ERROR: path must be an existing .otbm file: {path}", file=sys.stderr)
        return EXIT_VALIDATION
    token = _resolve_token()
    if not token:
        print("ERROR: RME IPC token unavailable.", file=sys.stderr)
        return EXIT_PERMISSION
    client = McpProxyClient(token, verbose=args.verbose)
    try:
        response = client.call("rme_open_map", {"path": str(path)})
    finally:
        client.close()
    if "result" in response:
        _print_structured(response["result"], args.verbose)
        return EXIT_OK if response["result"].get("structuredContent", {}).get("ok", True) else EXIT_ERROR
    _print_structured(response, args.verbose)
    return EXIT_ERROR


def cmd_planner_query(args: argparse.Namespace) -> int:
    """Query certified Planner knowledge (read-only, no mutation)."""
    query = args.query.strip()
    if not query:
        print("ERROR: query is required", file=sys.stderr)
        return EXIT_VALIDATION
    token = _resolve_token()
    if not token:
        print("ERROR: RME IPC token unavailable.", file=sys.stderr)
        return EXIT_PERMISSION
    client = McpProxyClient(token, verbose=args.verbose)
    try:
        response = client.call("rme_planner_query", {"query": query})
    finally:
        client.close()
    if "result" in response:
        _print_structured(response["result"], args.verbose)
        return EXIT_OK
    _print_structured(response, args.verbose)
    return EXIT_ERROR


def cmd_create_proposal(args: argparse.Namespace) -> int:
    """Create a semantic map proposal through the certified Planner path."""
    request = args.request.strip()
    if not request:
        print("ERROR: request is required", file=sys.stderr)
        return EXIT_VALIDATION
    token = _resolve_token()
    if not token:
        print("ERROR: RME IPC token unavailable.", file=sys.stderr)
        return EXIT_PERMISSION
    client = McpProxyClient(token, verbose=args.verbose)
    try:
        response = client.call("rme_create_proposal", {"request": request})
    finally:
        client.close()
    if "result" in response:
        _print_structured(response["result"], args.verbose)
        return EXIT_OK if response["result"].get("structuredContent", {}).get("ok", True) else EXIT_ERROR
    _print_structured(response, args.verbose)
    return EXIT_ERROR


def cmd_approve_proposal(args: argparse.Namespace) -> int:
    """Apply a previously previewed proposal (never asks for user confirmation)."""
    proposal_id = args.proposal_id.strip()
    if not proposal_id:
        print("ERROR: proposal-id is required", file=sys.stderr)
        return EXIT_VALIDATION
    token = _resolve_token()
    if not token:
        print("ERROR: RME IPC token unavailable.", file=sys.stderr)
        return EXIT_PERMISSION
    client = McpProxyClient(token, verbose=args.verbose)
    try:
        response = client.call("rme_approve_proposal",
                               {"proposal_id": proposal_id, "confirm": True})
    finally:
        client.close()
    if "result" in response:
        _print_structured(response["result"], args.verbose)
        return EXIT_OK if response["result"].get("structuredContent", {}).get("ok", True) else EXIT_ERROR
    _print_structured(response, args.verbose)
    return EXIT_ERROR


def cmd_reject_proposal(args: argparse.Namespace) -> int:
    """Reject a pending proposal without changing the map."""
    proposal_id = args.proposal_id.strip()
    if not proposal_id:
        print("ERROR: proposal-id is required", file=sys.stderr)
        return EXIT_VALIDATION
    token = _resolve_token()
    if not token:
        print("ERROR: RME IPC token unavailable.", file=sys.stderr)
        return EXIT_PERMISSION
    client = McpProxyClient(token, verbose=args.verbose)
    try:
        response = client.call("rme_reject_proposal", {"proposal_id": proposal_id})
    finally:
        client.close()
    if "result" in response:
        _print_structured(response["result"], args.verbose)
        return EXIT_OK
    _print_structured(response, args.verbose)
    return EXIT_ERROR


def cmd_prepare_preview(args: argparse.Namespace) -> int:
    """Materialize the current proposal preview through the certified Core."""
    token = _resolve_token()
    if not token:
        print("ERROR: RME IPC token unavailable.", file=sys.stderr)
        return EXIT_PERMISSION
    client = McpProxyClient(token, verbose=args.verbose)
    try:
        response = client.call("rme_prepare_proposal_preview", {})
    finally:
        client.close()
    if "result" in response:
        _print_structured(response["result"], args.verbose)
        return EXIT_OK if response["result"].get("structuredContent", {}).get("ok", True) else EXIT_ERROR
    _print_structured(response, args.verbose)
    return EXIT_ERROR


def cmd_list_blocks(args: argparse.Namespace) -> int:
    """List blocks from the current certified visual diff (read-only)."""
    token = _resolve_token()
    if not token:
        print("ERROR: RME IPC token unavailable.", file=sys.stderr)
        return EXIT_PERMISSION
    client = McpProxyClient(token, verbose=args.verbose)
    try:
        response = client.call("rme_list_proposal_blocks", {})
    finally:
        client.close()
    _print_structured(response, args.verbose)
    return EXIT_OK if response.get("ok", True) else EXIT_ERROR


def cmd_run_spec(args: argparse.Namespace) -> int:
    """Execute a validated spec through the local MCP proxy."""
    spec_path = Path(args.spec).expanduser().resolve()
    data = _load_spec_file(spec_path)
    operation = str(data.get("operation", "")).strip()
    if operation not in ALLOWED_OPERATIONS:
        print(f"ERROR: operation must be one of {sorted(ALLOWED_OPERATIONS)}", file=sys.stderr)
        return EXIT_VALIDATION
    args_dict = {k: v for k, v in data.items() if k in ("path", "query", "request")}
    token = _resolve_token()
    if not token:
        print("ERROR: RME IPC token unavailable.", file=sys.stderr)
        return EXIT_PERMISSION
    client = McpProxyClient(token,
                            preview_timeout=_clamp_timeout(os.environ.get("RME_AI_PREVIEW_TIMEOUT_SECONDS"),
                                                           DEFAULT_PREVIEW_TIMEOUT),
                            operation_timeout=_clamp_timeout(os.environ.get("RME_IPC_OPERATION_TIMEOUT_SECONDS"),
                                                             DEFAULT_OPERATION_TIMEOUT),
                            verbose=args.verbose)
    try:
        tool = TOOL_MAP[operation]
        response = client.call(tool, args_dict)
    finally:
        client.close()
    if "result" in response:
        _print_structured(response["result"], args.verbose)
        return EXIT_OK if response["result"].get("structuredContent", {}).get("ok", True) else EXIT_ERROR
    _print_structured(response, args.verbose)
    return EXIT_ERROR


def cmd_validate_spec(args: argparse.Namespace) -> int:
    """Validate a bounded CLI request without writing or executing files."""
    spec_path = Path(args.spec).expanduser().resolve()
    data = _load_spec_file(spec_path)
    operation = str(data.get("operation", "")).strip()
    if operation not in ALLOWED_OPERATIONS:
        print(f"ERROR: operation must be one of {sorted(ALLOWED_OPERATIONS)}", file=sys.stderr)
        return EXIT_VALIDATION
    import tempfile
    with tempfile.TemporaryDirectory(prefix="rme-alpha-ai-cli-validate-") as folder:
        candidate = Path(folder) / "request.json"
        candidate.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        validated = load_spec(candidate)
    print(json.dumps({"valid": True, "spec": validated,
                      "allowed_operations": sorted(ALLOWED_OPERATIONS)},
                     ensure_ascii=False, indent=2))
    return EXIT_OK


def cmd_generate_batch(args: argparse.Namespace) -> int:
    """Generate a validated JSON spec and safe BAT file."""
    spec_path = Path(args.spec).expanduser().resolve()
    bat_path = Path(args.bat).expanduser().resolve()
    data = _load_spec_file(spec_path)
    operation = str(data.get("operation", "")).strip()
    if operation not in ALLOWED_OPERATIONS:
        print(f"ERROR: operation must be one of {sorted(ALLOWED_OPERATIONS)}", file=sys.stderr)
        return EXIT_VALIDATION
    # Re-serialize as JSON for the batch generator
    spec_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    validated = load_spec(spec_path)
    write_bat(spec_path, bat_path)
    print(json.dumps({"valid": True, "spec_path": str(spec_path),
                      "bat_path": str(bat_path), "spec": validated},
                     ensure_ascii=False, indent=2))
    return EXIT_OK


def cmd_execute_request(args: argparse.Namespace) -> int:
    """Execute one validated CLI operation through this authenticated MCP session."""
    operation = args.operation.strip()
    if operation not in ALLOWED_OPERATIONS:
        print(f"ERROR: operation must be one of {sorted(ALLOWED_OPERATIONS)}", file=sys.stderr)
        return EXIT_VALIDATION
    spec: dict[str, Any] = {"operation": operation}
    if operation == "open_map":
        if not args.path:
            print("ERROR: --path is required for open_map", file=sys.stderr)
            return EXIT_VALIDATION
        spec["path"] = args.path
    elif operation == "planner_query":
        if not args.query:
            print("ERROR: --query is required for planner_query", file=sys.stderr)
            return EXIT_VALIDATION
        spec["query"] = args.query
    else:
        if not args.request:
            print("ERROR: --request is required for create_proposal", file=sys.stderr)
            return EXIT_VALIDATION
        spec["request"] = args.request
    if operation != "open_map" and len(spec.get("query", spec.get("request", ""))) > MAX_REQUEST_CHARS:
        print(f"ERROR: request exceeds {MAX_REQUEST_CHARS} characters", file=sys.stderr)
        return EXIT_VALIDATION
    token = _resolve_token()
    if not token:
        print("ERROR: RME IPC token unavailable.", file=sys.stderr)
        return EXIT_PERMISSION
    client = McpProxyClient(token, verbose=args.verbose)
    try:
        tool = TOOL_MAP[operation]
        args_dict = {k: v for k, v in spec.items() if k != "operation"}
        response = client.call(tool, args_dict)
    finally:
        client.close()
    if "result" in response:
        _print_structured(response["result"], args.verbose)
        return EXIT_OK if response["result"].get("structuredContent", {}).get("ok", True) else EXIT_ERROR
    _print_structured(response, args.verbose)
    return EXIT_ERROR


def cmd_live_web(args: argparse.Namespace) -> int:
    """Inicia el servidor Live Web (canvas + WebSocket) y bloquea hasta Ctrl+C."""
    from workspace_core.live_delta_bus import LiveDeltaBus
    from workspace_core.live_web_server import run_server

    token = args.token or os.environ.get("RME_LIVE_TOKEN", "")
    bus = LiveDeltaBus()
    server = run_server(bus, token=token or None)
    print(f"[rme_cli] Live Web: http://{server.host}:{server.port}  "
          f"(WS {server.host}:{server.port}/ws)", file=sys.stderr)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("\n[rme_cli] Live Web detenido", file=sys.stderr)
        server.stop()
    return EXIT_OK


def cmd_spectate(args: argparse.Namespace) -> int:
    """Conecta como espectador a un host remoto e imprime los deltas recibidos."""
    from workspace_ipc import spectate_host

    if ":" not in args.spectate:
        print("ERROR: --spectate requiere HOST:PORT", file=sys.stderr)
        return EXIT_VALIDATION
    host, port_str = args.spectate.rsplit(":", 1)
    try:
        port = int(port_str)
    except ValueError:
        print(f"ERROR: puerto inválido: {port_str}", file=sys.stderr)
        return EXIT_VALIDATION
    token = args.token or _resolve_token() or os.environ.get("RME_LIVE_TOKEN", "")

    client = spectate_host(host, port, token, lambda p: print(json.dumps(p), file=sys.stderr))
    print(f"[rme_cli] Espectador conectado a {host}:{port}", file=sys.stderr)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("\n[rme_cli] Espectador detenido", file=sys.stderr)
        client.stop()
    return EXIT_OK


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rme_cli",
        description="RME Alpha AI — Professional CLI Toolkit for AI Model & Harness Communication",
    )
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="Emit verbose diagnostics to stderr")
    parser.add_argument("--live-web", action="store_true",
                        help="Inicia el servidor Live Web (canvas + WebSocket) en 127.0.0.1")
    parser.add_argument("--spectate", metavar="HOST:PORT",
                        help="Conecta como espectador a un host remoto (ej. 127.0.0.1:37421)")
    parser.add_argument("--token", default="",
                        help="Token de autenticación para --spectate")
    sub = parser.add_subparsers(dest="command", required=False)

    def add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--verbose", "-v", action="store_true",
                       help="Emit verbose diagnostics to stderr")

    # status
    p = sub.add_parser("status", help="Report live RME Alpha AI, Core, world and audit status")
    add_common(p)
    p.set_defaults(func=cmd_status)

    # open-map
    p = sub.add_parser("open-map", help="Open an OTBM map through the certified importer")
    p.add_argument("--map", dest="path", required=True, help="Path to an existing .otbm file")
    add_common(p)
    p.set_defaults(func=cmd_open_map)

    # planner-query
    p = sub.add_parser("planner-query", help="Query certified Planner knowledge (read-only)")
    p.add_argument("--query", required=True, help="Planner query string")
    add_common(p)
    p.set_defaults(func=cmd_planner_query)

    # create-proposal
    p = sub.add_parser("create-proposal", help="Create a semantic map proposal")
    p.add_argument("--request", required=True, help="Proposal request string")
    add_common(p)
    p.set_defaults(func=cmd_create_proposal)

    # approve-proposal
    p = sub.add_parser("approve-proposal", help="Apply a previously previewed proposal")
    p.add_argument("--proposal-id", required=True, help="Proposal identifier to approve")
    add_common(p)
    p.set_defaults(func=cmd_approve_proposal)

    # reject-proposal
    p = sub.add_parser("reject-proposal", help="Reject a pending proposal")
    p.add_argument("--proposal-id", required=True, help="Proposal identifier to reject")
    add_common(p)
    p.set_defaults(func=cmd_reject_proposal)

    # prepare-preview
    p = sub.add_parser("prepare-preview", help="Materialize the current proposal preview")
    add_common(p)
    p.set_defaults(func=cmd_prepare_preview)

    # list-blocks
    p = sub.add_parser("list-blocks", help="List blocks from the current certified visual diff")
    add_common(p)
    p.set_defaults(func=cmd_list_blocks)

    # run-spec
    p = sub.add_parser("run", help="Execute a validated spec through the local MCP proxy")
    p.add_argument("--spec", required=True, help="Path to JSON/YAML spec file")
    add_common(p)
    p.set_defaults(func=cmd_run_spec)

    # validate-spec
    p = sub.add_parser("validate-spec", help="Validate a spec without executing")
    p.add_argument("--spec", required=True, help="Path to JSON/YAML spec file")
    add_common(p)
    p.set_defaults(func=cmd_validate_spec)

    # generate-batch
    p = sub.add_parser("generate-batch", help="Generate a validated spec and safe BAT file")
    p.add_argument("--spec", required=True, help="Path to JSON/YAML spec file")
    p.add_argument("--output", dest="bat", required=True, help="Path for generated .bat file")
    add_common(p)
    p.set_defaults(func=cmd_generate_batch)

    # execute-request
    p = sub.add_parser("execute-request", help="Execute one validated CLI operation")
    p.add_argument("--operation", required=True, choices=sorted(ALLOWED_OPERATIONS),
                   help="Allowed operation")
    p.add_argument("--path", help="OTBM path (required for open_map)")
    p.add_argument("--query", help="Planner query (required for planner_query)")
    p.add_argument("--request", help="Proposal request (required for create_proposal)")
    add_common(p)
    p.set_defaults(func=cmd_execute_request)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.live_web:
        return cmd_live_web(args)
    if args.spectate:
        return cmd_spectate(args)
    if args.command is None:
        parser.print_help()
        return EXIT_ERROR
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\nInterrupted by user", file=sys.stderr)
        return EXIT_ERROR
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
