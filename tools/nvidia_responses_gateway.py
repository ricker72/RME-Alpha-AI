"""Loopback Responses-to-NVIDIA Chat Completions gateway."""
from __future__ import annotations

import json
import os
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LISTEN = ("127.0.0.1", 8787)
NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
SECRET_FILE = Path.home() / ".config" / "nvidia" / "agent.env"


def _api_key() -> str:
    for line in SECRET_FILE.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("NVIDIA_API_KEY="):
            return line.split("=", 1)[1].strip().strip("'\"")
    raise RuntimeError("NVIDIA_API_KEY is missing from agent.env")


def _messages(value: object) -> list[dict[str, object]]:
    if isinstance(value, str):
        return [{"role": "user", "content": value}]
    if isinstance(value, list):
        result = []
        for item in value:
            if isinstance(item, dict) and item.get("role") in {"system", "user", "assistant"}:
                result.append({"role": item["role"], "content": item.get("content", "")})
            elif isinstance(item, dict) and item.get("type") == "message":
                result.append({"role": item.get("role", "user"), "content": item.get("content", "")})
        return result or [{"role": "user", "content": ""}]
    return [{"role": "user", "content": ""}]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/health":
            self._send(200, {"ok": True, "provider": "nvidia"})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path.rstrip("/") != "/v1/responses":
            self._send(404, {"error": "use /v1/responses"})
            return
        try:
            request = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
            body = {
                "model": request.get("model", "nvidia/nemotron-3-ultra-550b-a55b"),
                "messages": _messages(request.get("input", "")),
                "temperature": request.get("temperature", 1),
                "top_p": request.get("top_p", 0.95),
                "max_tokens": request.get("max_output_tokens", 16384),
                "extra_body": {"chat_template_kwargs": {"enable_thinking": True}},
            }
            outbound = urllib.request.Request(
                NVIDIA_URL,
                data=json.dumps(body).encode(),
                headers={"Authorization": f"Bearer {_api_key()}", "Content-Type": "application/json"},
            )
            with urllib.request.urlopen(outbound, timeout=180) as response:
                upstream = json.loads(response.read().decode())
            text = upstream["choices"][0]["message"].get("content", "")
            output = [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}]
            self._send(200, {"id": "nvidia-response", "object": "response", "model": body["model"], "output": output, "output_text": text})
        except Exception as exc:
            self._send(502, {"error": {"message": str(exc)}})

    def _send(self, status: int, payload: dict) -> None:
        encoded = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, *_args: object) -> None:
        return


if __name__ == "__main__":
    ThreadingHTTPServer(LISTEN, Handler).serve_forever()
