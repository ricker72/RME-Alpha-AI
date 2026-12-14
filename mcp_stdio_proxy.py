"""Small stdio-to-IPC proxy entry point used by MCP client processes."""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
from typing import Any


def read_message(stream: Any) -> dict[str, Any] | None:
    headers: dict[str, str] = {}
    while True:
        line = stream.readline()
        if not line:
            return None
        line = line.decode("ascii").strip()
        if not line:
            break
        key, _, value = line.partition(":")
        headers[key.lower()] = value.strip()
    length = int(headers.get("content-length", "0"))
    if length <= 0:
        raise ValueError("Missing Content-Length")
    body = stream.read(length)
    if len(body) != length:
        raise EOFError("Incomplete MCP message")
    return json.loads(body.decode("utf-8"))


def write_message(stream: Any, message: dict[str, Any]) -> None:
    payload = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    stream.write(f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii") + payload)
    stream.flush()


def run_ipc_proxy() -> int:
    host = os.environ.get("RME_IPC_HOST", "127.0.0.1")
    port = int(os.environ.get("RME_IPC_PORT", "37421"))
    connection = socket.create_connection((host, port), timeout=3.0)
    with connection:
        reader = connection.makefile("r", encoding="utf-8")
        writer = connection.makefile("w", encoding="utf-8")
        token = os.environ.get("RME_IPC_TOKEN", "")
        if not token:
            from windows_secret_store import read_ephemeral

            token = read_ephemeral() or ""
        if not token:
            raise PermissionError("RME_IPC_TOKEN is required to connect to RME Alpha AI")
        auth = {"jsonrpc": "2.0", "id": "auth", "method": "rme/auth", "params": {"token": token}}
        writer.write(json.dumps(auth, separators=(",", ":")) + "\n")
        writer.flush()
        auth_response = json.loads(reader.readline())
        if not auth_response.get("result", {}).get("authenticated"):
            raise PermissionError("RME Alpha AI IPC authentication failed")
        while True:
            request = read_message(sys.stdin.buffer)
            if request is None:
                return 0
            writer.write(json.dumps(request, ensure_ascii=False, separators=(",", ":")) + "\n")
            writer.flush()
            response_line = reader.readline()
            if not response_line:
                raise ConnectionError("RME Alpha AI IPC bridge closed the connection")
            write_message(sys.stdout.buffer, json.loads(response_line))


def main() -> int:
    parser = argparse.ArgumentParser(description="RME Alpha AI MCP stdio proxy")
    parser.add_argument("--stdio", action="store_true", help="serve MCP over stdin/stdout")
    args = parser.parse_args()
    if not args.stdio:
        parser.error("only --stdio is supported")
    try:
        return run_ipc_proxy()
    except (ConnectionRefusedError, TimeoutError, OSError, PermissionError) as exc:
        print(
            f"RME Alpha AI is not running or its authenticated IPC bridge is unavailable: {exc}",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
