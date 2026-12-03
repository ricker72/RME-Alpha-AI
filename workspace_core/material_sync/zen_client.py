"""Cliente OpenCode Zen para la asistencia editorial (sin Qt, solo stdlib).

- La key solo vive en memoria o en ``OPENCODE_ZEN_API_KEY``; nunca se registra
  en logs ni se persiste en disco (regla del guardián del proyecto).
- ``list_free_models`` consulta ``GET /zen/v1/models`` con la key y devuelve
  SOLO los modelos gratuitos, para que el combo de la HUD no ofrezca de pago.
- ``chat`` envía el prompt al endpoint que corresponda al modelo
  (``chat/completions`` o ``responses``) y devuelve el texto.

Referencia: https://opencode.ai/docs/zen/
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field

ZEN_BASE = "https://opencode.ai/zen/v1"
ENV_API_KEY = "OPENCODE_ZEN_API_KEY"
DEFAULT_MODEL = "muse-spark-1.3-contributor-free"

# Zen está tras Cloudflare: urllib sin User-Agent de navegador recibe 403
# con "error code: 1010" aunque la key sea válida. Verificado en vivo.
BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    ),
    "Accept": "application/json",
}


class ZenError(RuntimeError):
    """Error controlado de Zen (mostrable en la HUD para pedir parche)."""


@dataclass
class ZenModel:
    id: str
    endpoint_kind: str  # "chat" | "responses" | "messages"
    free: bool = True
    label: str = ""
    raw: dict = field(default_factory=dict)


# Endpoints por familia según la tabla oficial de Zen (sep 2026).
_RESPONSES_PREFIXES = ("gpt-", "grok-", "muse-spark-")
_MESSAGES_PREFIXES = ("claude-", "qwen")

# Modelos de decisión estructurada (systemone), no sirven para redactar diffs.
NON_CHAT_IDS = ("jev-1.13", "jev-1.13-free")


def endpoint_kind_for(model_id: str) -> str:
    """Kind de endpoint según la tabla oficial (fallback: chat)."""
    name = (model_id or "").strip().lower()
    if name.startswith(_MESSAGES_PREFIXES):
        return "messages"
    if name.startswith(_RESPONSES_PREFIXES):
        return "responses"
    # chat/completions: big-pickle, mimo-*, ling-*, nemotron-*, deepseek-*,
    # glm-*, kimi-*, minimax-*, gemini-* (vía /models/<id>, fuera del combo
    # gratuito hoy) y cualquier modelo futuro no tabulado.
    return "chat"


def _is_free_entry(entry: dict) -> bool:
    """El catálogo vivo solo trae {id, object, created, owned_by} (sin
    precios): los gratuitos se reconocen por `-free` en el id."""
    entry_id = str(entry.get("id") or entry.get("model") or "")
    if not entry_id:
        return False
    pricing = entry.get("pricing") or entry.get("price") or {}
    if isinstance(pricing, dict):
        values = [str(v).lower() for v in pricing.values()]
        if any(v in ("free", "0", "0.0", "$0") for v in values):
            return True
    if isinstance(pricing, (int, float)) and pricing == 0:
        return True
    return entry_id.lower().endswith("-free")


def resolve_key(explicit: str = "") -> str:
    """Key desde el campo de la HUD o el entorno. Nunca desde disco/fuente."""
    key = (explicit or "").strip() or os.environ.get(ENV_API_KEY, "").strip()
    if not key:
        raise ZenError(
            "Sin API key de Zen. Pégala en la HUD o define "
            f"{ENV_API_KEY} como variable de entorno."
        )
    return key


def _read_error_body(exc: urllib.error.HTTPError) -> str:
    try:
        payload = json.loads(exc.read().decode("utf-8", errors="replace"))
    except ValueError:
        return ""
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
        if isinstance(error, str):
            return error
        return json.dumps(payload)[:300]
    return ""


def _headers(key: str) -> dict[str, str]:
    return {**BROWSER_HEADERS, "Authorization": f"Bearer {key}"}


def _get(url: str, key: str, timeout: int) -> object:
    request = urllib.request.Request(url, headers=_headers(key), method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        detail = _read_error_body(exc)
        hint = f" {detail}" if detail else " Revisa la API key."
        raise ZenError(f"Zen rechazó la petición ({exc.code}).{hint}") from exc
    except urllib.error.URLError as exc:
        raise ZenError(f"No se pudo contactar Zen: {exc.reason}") from exc
    except TimeoutError as exc:
        raise ZenError("Zen no respondió a tiempo.") from exc


def list_free_models(api_key: str = "", timeout: int = 30) -> list[ZenModel]:
    """Modelos gratuitos con la key dada (chat; excluye systemone/jev)."""
    key = resolve_key(api_key)
    data = _get(f"{ZEN_BASE}/models", key, timeout)
    entries = data.get("data") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        raise ZenError("Zen devolvió un catálogo con formato inesperado.")
    models: list[ZenModel] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        model_id = str(entry.get("id") or entry.get("model") or "").strip()
        if not model_id or model_id in NON_CHAT_IDS:
            continue
        if not _is_free_entry(entry):
            continue
        models.append(ZenModel(
            id=model_id,
            endpoint_kind=endpoint_kind_for(model_id),
            label=str(entry.get("name") or model_id),
            raw=entry,
        ))
    models.sort(key=lambda m: (m.id != DEFAULT_MODEL, m.id))
    return models


def _post(url: str, key: str, body: dict, timeout: int) -> object:
    request = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={**_headers(key), "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
            status = getattr(response, "status", 200)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            payload = json.loads(exc.read().decode("utf-8", errors="replace"))
            error = payload.get("error") if isinstance(payload, dict) else None
            detail = error.get("message") if isinstance(error, dict) else json.dumps(payload)[:500]
        except (ValueError, AttributeError):
            detail = ""
        message = f"Error de Zen ({exc.code}): {detail}"
        if "within OpenCode" in detail:
            message += (" Los modelos gratuitos solo responden al cliente oficial. "
                        "Usa ⧉ Copiar plan, pide el JSON a tu asistente y tráelo "
                        "con 📋 Pegar propuesta; o usa un modelo de pago.")
        raise ZenError(message) from exc
    except urllib.error.URLError as exc:
        raise ZenError(f"No se pudo contactar Zen: {exc.reason}") from exc
    except TimeoutError as exc:
        raise ZenError("Zen no respondió a tiempo.") from exc
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise ZenError(f"Zen devolvió una respuesta ilegible: {raw[:300]}") from exc
    finally:
        _ = status


def _extract_text(data: object, kind: str) -> str | None:
    if not isinstance(data, dict):
        return None
    if kind == "responses":
        for key in ("output_text", "text"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value
        output = data.get("output")
        if isinstance(output, list):
            chunks: list[str] = []
            for item in output:
                if not isinstance(item, dict):
                    continue
                for content in item.get("content", []) or []:
                    if isinstance(content, dict) and isinstance(content.get("text"), str):
                        chunks.append(content["text"])
            text = "".join(chunks).strip()
            if text:
                return text
        return None
    if kind == "messages":
        content = data.get("content")
        if isinstance(content, list):
            text = "".join(
                block.get("text", "") for block in content if isinstance(block, dict)
            ).strip()
            return text or None
        return None
    try:
        return data["choices"][0]["message"]["content"].strip() or None
    except (KeyError, IndexError, TypeError, AttributeError):
        return None


def chat(
    *,
    system: str,
    prompt: str,
    model: str = DEFAULT_MODEL,
    api_key: str = "",
    max_tokens: int = 4000,
    timeout: int = 90,
) -> str:
    """Pide asistencia editorial a un modelo gratuito de Zen. Devuelve texto."""
    key = resolve_key(api_key)
    name = (model or "").strip()
    if not name:
        raise ZenError("Sin modelo: conecta la key para cargar los gratuitos.")
    kind = endpoint_kind_for(name)
    if kind == "responses":
        url = f"{ZEN_BASE}/responses"
        body: dict = {"model": name, "input": f"{system}\n\n{prompt}",
                      "max_output_tokens": max(1, int(max_tokens))}
    elif kind == "messages":
        url = f"{ZEN_BASE}/messages"
        body = {"model": name, "max_tokens": max(1, int(max_tokens)), "system": system,
                "messages": [{"role": "user", "content": prompt}]}
    else:
        url = f"{ZEN_BASE}/chat/completions"
        body = {"model": name, "max_tokens": max(1, int(max_tokens)),
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": prompt}]}
    data = _post(url, key, body, timeout)
    text = _extract_text(data, kind)
    if not text:
        raise ZenError(
            "Zen respondió pero el formato no se pudo interpretar. "
            "Copia este mensaje y pídele el parche a tu asistente."
        )
    return text
