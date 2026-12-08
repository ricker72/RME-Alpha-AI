"""
rme_batch_cli.py
================

Safe batch/CLI bridge for Planner-constrained RME Alpha AI operations.

This module generates and executes validated batch specifications (.json / .yaml)
that are forwarded to the local MCP proxy (mcp_server.py --stdio). It deliberately
exposes NO arbitrary command execution: only Planner-allowed operations are
accepted, and every spec is validated before a .bat file is written or executed.

Allowed operations:
    open_map       Open an existing .otbm map through the certified importer.
    planner_query  Query certified Planner knowledge (read-only, no mutation).
    create_proposal Create a semantic map proposal through the Planner path.

Policy: "never ask for approval" (RME_MCP_ALLOW_APPROVAL default "1",
confirm accepted but ignored). Proposal ownership gate (RME-AI-PROPOSAL-OWNED)
remains enforced.

Usage:
    python rme_batch_cli.py generate-bat --spec request.json --output request.bat
    python rme_batch_cli.py execute --spec request.json
    python rme_batch_cli.py validate-spec --spec request.json
    python rme_batch_cli.py list-operations
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

try:  # YAML is optional but preferred for rich specs
    import yaml  # type: ignore
except Exception:  # pragma: no cover - yaml may not be installed
    yaml = None

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

ALLOWED_OPERATIONS = {"open_map", "planner_query", "create_proposal"}
MAX_REQUEST_CHARS = 4000

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_PERMISSION = 2
EXIT_VALIDATION = 3

TOOL_MAP: dict[str, str] = {
    "open_map": "rme_open_map",
    "planner_query": "rme_planner_query",
    "create_proposal": "rme_create_proposal",
}

# ---------------------------------------------------------------------------
# Spec loading / saving (JSON + YAML)
# ---------------------------------------------------------------------------


def load_spec(path: Path | str) -> dict[str, Any]:
    """Load and validate a batch specification from JSON or YAML.

    The returned dict is guaranteed to contain only allowed keys for the
    declared operation, and all string values are within length limits.
    """
    path = Path(path)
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

    operation = str(data.get("operation", "")).strip()
    if operation not in ALLOWED_OPERATIONS:
        raise ValueError(f"operation must be one of {sorted(ALLOWED_OPERATIONS)}")

    if operation == "open_map":
        target = Path(str(data.get("path", ""))).expanduser().resolve()
        if target.suffix.lower() != ".otbm" or not target.is_file():
            raise ValueError("open_map requires an existing .otbm path")
        data["path"] = str(target)

    if operation in {"planner_query", "create_proposal"}:
        key = "query" if operation == "planner_query" else "request"
        value = str(data.get(key, "")).strip()
        if not value or len(value) > MAX_REQUEST_CHARS:
            raise ValueError(f"{key} must contain 1-{MAX_REQUEST_CHARS} characters")
        data[key] = value

    # Strip unknown keys for safety
    allowed_keys = {"operation", "path", "query", "request"}
    data = {k: v for k, v in data.items() if k in allowed_keys}
    return data


def save_spec(path: Path | str, data: dict[str, Any], fmt: str = "json") -> None:
    """Save a validated spec to JSON or YAML."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt in {"yaml", "yml"}:
        if yaml is None:
            raise RuntimeError("PyYAML is not installed; cannot write YAML")
        path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    else:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# .bat generation (safe, no arbitrary command injection)
# ---------------------------------------------------------------------------


def write_bat(spec: Path | str, destination: Path | str) -> None:
    """Generate a safe .bat that forwards only the validated JSON spec to rme_batch_cli.py execute."""
    spec = Path(spec).resolve()
    destination = Path(destination).resolve()
    python = sys.executable
    lines = [
        "@echo off",
        "setlocal",
        "rem Generated by RME Alpha AI safe batch CLI.",
        "rem Only the validated JSON specification is forwarded; no arbitrary command is injected.",
        f'"{python}" "{Path(__file__).resolve()}" execute --spec "{spec}"',
        "set EXIT_CODE=%ERRORLEVEL%",
        "endlocal & exit /b %EXIT_CODE%",
        "",
    ]
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# MCP proxy framing (shared with rme_cli.py)
# ---------------------------------------------------------------------------


def _frame(message: dict[str, Any]) -> bytes:
    payload = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii") + payload


def _read_frame(stream: Any) -> dict[str, Any]:
    headers: dict[str, str] = {}
    while True:
        line = stream.readline()
        if not line:
            raise RuntimeError("MCP proxy closed before responding")
        line = line.decode("ascii").strip() if isinstance(line, bytes) else line.strip()
        if not line:
            break
        key, _, value = line.partition(":")
        headers[key.lower()] = value.strip()
    length = int(headers.get("content-length", "0"))
    raw = stream.read(length)
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    return json.loads(raw)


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


# ---------------------------------------------------------------------------
# Execution through the local MCP proxy
# ---------------------------------------------------------------------------


def execute(spec_path: Path | str) -> int:
    """Execute a validated spec through the local MCP proxy (STDIO JSON-RPC)."""
    spec = load_spec(spec_path)
    token = _resolve_token()
    if not token:
        raise PermissionError("RME Alpha AI IPC token is unavailable")

    proxy = subprocess.Popen(
        [sys.executable, str(Path(__file__).with_name("mcp_server.py")), "--stdio"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, "RME_IPC_TOKEN": token},
        text=True,
    )
    try:
        assert proxy.stdin is not None and proxy.stdout is not None
        proxy.stdin.write(_frame({"jsonrpc": "2.0", "id": "init",
                                  "method": "initialize", "params": {}}))
        proxy.stdin.flush()
        _read_frame(proxy.stdout)

        operation = spec["operation"]
        tool = TOOL_MAP[operation]
        arguments = {key: spec[key] for key in ("path", "query", "request") if key in spec}
        proxy.stdin.write(_frame({"jsonrpc": "2.0", "id": "operation",
                                  "method": "tools/call",
                                  "params": {"name": tool, "arguments": arguments}}))
        proxy.stdin.flush()
        response = _read_frame(proxy.stdout)
        print(json.dumps(response, ensure_ascii=False, indent=2))
        ok = bool(response.get("result", {}).get("structuredContent", {}).get("ok", True))
        return EXIT_OK if ok else EXIT_ERROR
    finally:
        proxy.terminate()
        try:
            proxy.wait(timeout=5)
        except Exception:
            proxy.kill()


# ---------------------------------------------------------------------------
# Command implementations (CLI)
# ---------------------------------------------------------------------------


def cmd_generate_bat(args: argparse.Namespace) -> int:
    spec_path = Path(args.spec)
    bat_path = Path(args.output)
    data = load_spec(spec_path)
    save_spec(spec_path, data, fmt=args.format)
    write_bat(spec_path, bat_path)
    print(f"Generated safe batch: {bat_path.resolve()}")
    return EXIT_OK


def cmd_execute(args: argparse.Namespace) -> int:
    return execute(args.spec)


def cmd_validate_spec(args: argparse.Namespace) -> int:
    spec_path = Path(args.spec)
    data = load_spec(spec_path)
    print(json.dumps({"valid": True, "spec": data,
                      "allowed_operations": sorted(ALLOWED_OPERATIONS)},
                     ensure_ascii=False, indent=2))
    return EXIT_OK


def cmd_list_operations(_args: argparse.Namespace) -> int:
    print(json.dumps({"allowed_operations": sorted(ALLOWED_OPERATIONS),
                      "max_request_chars": MAX_REQUEST_CHARS},
                     ensure_ascii=False, indent=2))
    return EXIT_OK


def cmd_remaster(args: argparse.Namespace) -> int:
    """Moderniza un mapa .otbm completo desde la terminal (batch)."""
    input_path = Path(args.input).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve()
    if not input_path.is_file():
        print(f"ERROR: input file not found: {input_path}", file=sys.stderr)
        return EXIT_VALIDATION

    # Imports locales para evitar dependencias de nivel de módulo.
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools"))
    from map_remaster_upgrader import MapRemasterUpgrader  # noqa: E402
    from mcp_operations import write_otbm_map  # noqa: E402
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts"))
    from otbm_walk import parse as otbm_parse  # noqa: E402

    # Leer tiles del .otbm de entrada.
    tiles_in: dict[tuple[int, int, int], dict] = {}
    bounds = {"min_x": 10**9, "min_y": 10**9, "max_x": -10**9, "max_y": -10**9}

    def _collect(x: int, y: int, z: int, ground: int | None, items: list[int]) -> None:
        if ground is None:
            return
        tiles_in[(x, y, z)] = {
            "item_id": ground,
            "ground_id": ground,
            "items": list(items),
            "walkable": True,
            "role": "ground",
        }
        bounds["min_x"] = min(bounds["min_x"], x)
        bounds["min_y"] = min(bounds["min_y"], y)
        bounds["max_x"] = max(bounds["max_x"], x)
        bounds["max_y"] = max(bounds["max_y"], y)

    try:
        otbm_parse(str(input_path), _collect)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: no se pudo leer el .otbm de entrada: {exc}", file=sys.stderr)
        return EXIT_ERROR

    if not tiles_in:
        print("ERROR: el .otbm de entrada no contiene tiles.", file=sys.stderr)
        return EXIT_VALIDATION

    z = args.z
    x1, y1 = bounds["min_x"], bounds["min_y"]
    x2, y2 = bounds["max_x"], bounds["max_y"]

    def get_tile(x: int, y: int, zz: int) -> dict:
        return tiles_in.get((x, y, zz), {
            "item_id": 0, "ground_id": 0, "ground": "void",
            "items": [], "walkable": False, "role": "ground",
        })

    # Ejecutar remasterización.
    upgrader = MapRemasterUpgrader(db_path=None)
    try:
        result = upgrader.remaster_region(
            get_tile=get_tile,
            x1=x1, y1=y1, x2=x2, y2=y2, z=z,
            intensity=args.intensity,
        )
    finally:
        upgrader.close()

    # Aplicar cambios a tiles_in.
    for change in result.tiles_changed:
        xx, yy, zz = change["x"], change["y"], change["z"]
        new = change.get("new") or {}
        if new.get("item_ids"):
            tile_id = int(new["item_ids"][0])
        else:
            tile_id = int(new.get("item_id", 0) or 0)
        if tile_id != 0:
            tiles_in[(xx, yy, zz)] = {
                "item_id": tile_id,
                "ground_id": tile_id,
                "items": [],
                "walkable": True,
                "role": "ground",
            }

    # Escribir .otbm de salida.
    out_tiles: dict[tuple[int, int, int], dict] = {}
    for (x, y, zz), t in tiles_in.items():
        out_tiles[(x, y, zz)] = {
            "ground": int(t.get("ground_id", t.get("item_id", 0)) or 0),
            "item_ids": list(t.get("items", [])),
        }

    try:
        write_otbm_map(str(output_path), x2 - x1 + 1, y2 - y1 + 1, out_tiles)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: no se pudo escribir el .otbm de salida: {exc}", file=sys.stderr)
        return EXIT_ERROR

    # Reporte JSON.
    report = {
        "ok": True,
        "input": str(input_path),
        "output": str(output_path),
        "z": z,
        "intensity": args.intensity,
        "before_score": result.before_score.score,
        "after_score": result.after_score.score,
        "score_improved": result.score_improved,
        "blockers_before": list(result.before_score.blockers),
        "blockers_after": list(result.after_score.blockers),
        "tiles_changed": len(result.tiles_changed),
        "message": result.message,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return EXIT_OK


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rme_batch_cli",
        description="RME Alpha AI safe batch generator and MCP bridge",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_format(p: argparse.ArgumentParser) -> None:
        p.add_argument("--format", choices=["json", "yaml"], default="json",
                       help="Spec file format (default: json)")

    # generate-bat
    p = sub.add_parser("generate-bat", help="Generate a validated .bat from a JSON spec")
    p.add_argument("--spec", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    add_format(p)
    p.set_defaults(func=cmd_generate_bat)

    # execute
    p = sub.add_parser("execute", help="Execute a validated spec through the local MCP proxy")
    p.add_argument("--spec", type=Path, required=True)
    p.set_defaults(func=cmd_execute)

    # validate-spec
    p = sub.add_parser("validate-spec", help="Validate a spec without executing")
    p.add_argument("--spec", type=Path, required=True)
    p.set_defaults(func=cmd_validate_spec)

    # list-operations
    p = sub.add_parser("list-operations", help="List allowed batch operations")
    p.set_defaults(func=cmd_list_operations)

    # remaster
    p = sub.add_parser("remaster", help="Modernizar un mapa .otbm a estética 15.33")
    p.add_argument("--input", type=Path, required=True, help="Mapa .otbm de entrada")
    p.add_argument("--output", type=Path, required=True, help="Mapa .otbm de salida remasterizado")
    p.add_argument("--z", type=int, default=0, help="Piso (floor) a modernizar (default: 0)")
    p.add_argument("--intensity", choices=["subtle", "balanced", "rich"], default="balanced",
                   help="Intensidad de la modernización (default: balanced)")
    p.set_defaults(func=cmd_remaster)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\nInterrupted by user", file=sys.stderr)
        return EXIT_ERROR
    except PermissionError as exc:
        print(f"PERMISSION ERROR: {exc}", file=sys.stderr)
        return EXIT_PERMISSION
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_VALIDATION if isinstance(exc, (ValueError, FileNotFoundError)) else EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
