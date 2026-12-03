"""Script Creator core — multi-provider AI Lua generation/review.

Ports https://github.com/ricker72/Npc-Maker (MIT) ScriptCreator.jsx +
aiClient.js + secureConfig.js + crystalServerKnowledge.js: create/review
panels, NPC context summary, Lua block extraction, OpenAI-style HTTP
contract and multi-format response parsing.

Extensions over the original (requested): provider presets (Claude,
DeepSeek, Codex/OpenAI, Gemini, Mistral, Paxsenix, Custom) with
per-protocol request builders, user-owned endpoint/model/key. No Qt
here; the floating HUD lives in panels/script_creator_hud.py.

Secrets: the API key is NEVER persisted (memory only, cleared with
"Forget key") and never logged. It can also come from the
RME_SCRIPT_CREATOR_API_KEY environment variable.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path


def _resource_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "resources" / "script_creator"
    return Path(__file__).resolve().parents[1] / "resources" / "script_creator"


def load_system_prompt() -> str:
    return (_resource_dir() / "system_prompt.txt").read_text(encoding="utf-8")


SCRIPT_TYPES = (
    "npc",
    "action",
    "talkaction",
    "creaturescript",
    "moveevent",
    "globalevent",
    "spell",
    "other",
)

SCRIPT_TYPE_LABELS = {
    "npc": "NPC",
    "action": "Action",
    "talkaction": "TalkAction",
    "creaturescript": "CreatureScript",
    "moveevent": "MoveEvent",
    "globalevent": "GlobalEvent",
    "spell": "Spell",
    "other": "Other",
}

DEFAULT_ENDPOINT = "https://api.paxsenix.org/v1/chat/completions"
DEFAULT_MODEL = "gpt-4o"
ENV_API_KEY = "RME_SCRIPT_CREATOR_API_KEY"

AI_PROVIDERS: tuple[dict[str, str], ...] = (
    {
        "key": "paxsenix",
        "label": "Paxsenix (OpenAI-compatible)",
        "protocol": "openai",
        "endpoint": DEFAULT_ENDPOINT,
        "model": DEFAULT_MODEL,
    },
    {
        "key": "openai",
        "label": "OpenAI / Codex",
        "protocol": "openai",
        "endpoint": "https://api.openai.com/v1/chat/completions",
        "model": "gpt-4o",
    },
    {
        "key": "deepseek",
        "label": "DeepSeek",
        "protocol": "openai",
        "endpoint": "https://api.deepseek.com/chat/completions",
        "model": "deepseek-chat",
    },
    {
        "key": "mistral",
        "label": "Mistral",
        "protocol": "openai",
        "endpoint": "https://api.mistral.ai/v1/chat/completions",
        "model": "mistral-large-latest",
    },
    {
        "key": "claude",
        "label": "Claude (Anthropic)",
        "protocol": "anthropic",
        "endpoint": "https://api.anthropic.com/v1/messages",
        "model": "claude-3-5-sonnet-latest",
    },
    {
        "key": "gemini",
        "label": "Gemini (Google)",
        "protocol": "gemini",
        "endpoint": "https://generativelanguage.googleapis.com/v1beta/models",
        "model": "gemini-2.0-flash",
    },
    {
        "key": "custom",
        "label": "Custom (OpenAI-compatible)",
        "protocol": "openai",
        "endpoint": "",
        "model": "",
    },
)


def provider_by_key(key: str) -> dict[str, str]:
    for provider in AI_PROVIDERS:
        if provider["key"] == key:
            return provider
    return AI_PROVIDERS[0]


@dataclass
class ScriptCreatorSettings:
    provider: str = "paxsenix"
    endpoint: str = DEFAULT_ENDPOINT
    model: str = DEFAULT_MODEL

    def to_dict(self) -> dict[str, str]:
        return {"provider": self.provider, "endpoint": self.endpoint, "model": self.model}

    @classmethod
    def from_dict(cls, data: dict) -> "ScriptCreatorSettings":
        base = cls()
        if not isinstance(data, dict):
            return base
        provider = str(data.get("provider") or base.provider)
        preset = provider_by_key(provider)
        return cls(
            provider=provider,
            endpoint=str(data.get("endpoint") or preset["endpoint"]),
            model=str(data.get("model") or preset["model"]),
        )


class ScriptCreatorError(RuntimeError):
    """User-facing AI call failure (never carries the API key)."""


def build_npc_context_summary(npc: dict) -> str:
    """Real NPC data as AI context (mirror buildNpcContextSummary)."""
    outfit = npc.get("outfit") if isinstance(npc.get("outfit"), dict) else {}
    shop_items = npc.get("shop", {}).get("items", []) if isinstance(npc.get("shop"), dict) else []
    if shop_items:
        shop_lines = []
        for item in shop_items:
            line = f"  - {item.get('name')} (id {item.get('id')})"
            if item.get("buy") not in (None, ""):
                line += f", buy={item.get('buy')}"
            if item.get("sell") not in (None, ""):
                line += f", sell={item.get('sell')}"
            shop_lines.append(line)
        shop_text = "\n".join(shop_lines)
    else:
        shop_text = "  (sin items configurados)"
    keywords = npc.get("keywords") or []
    if keywords:
        keyword_text = "\n".join(
            f'  - "{entry.get("keyword")}" -> "{entry.get("response")}"' for entry in keywords
        )
    else:
        keyword_text = "  (sin keywords configuradas)"
    messages = npc.get("messages") if isinstance(npc.get("messages"), dict) else {}
    mount = outfit.get("lookMount", 0)
    return (
        "Contexto real del NPC ya configurado en la aplicación (usa EXACTAMENTE estos datos, no inventes otros):\n"
        f"- Nombre: {npc.get('name') or '(sin nombre todavía)'}\n"
        f"- Health/MaxHealth: {npc.get('health')}/{npc.get('maxHealth')}\n"
        f"- Outfit: lookType={outfit.get('lookType')}, lookHead={outfit.get('lookHead')}, "
        f"lookBody={outfit.get('lookBody')}, lookLegs={outfit.get('lookLegs')}, "
        f"lookFeet={outfit.get('lookFeet')}, addons={outfit.get('lookAddons')}\n"
        f"- Mount: {mount if mount else 'ninguno'}\n"
        f"- Mensajes: greet=\"{messages.get('greet')}\", farewell=\"{messages.get('farewell')}\", "
        f"walkaway=\"{messages.get('walkaway')}\"\n"
        f"- Shop:\n{shop_text}\n"
        f"- Keywords:\n{keyword_text}"
    )


def build_create_prompt(script_type: str, npc_context: str | None, description: str) -> str:
    """Create-panel prompt (mirror CreatePanel.runGenerate)."""
    label = SCRIPT_TYPE_LABELS.get(script_type, script_type)
    context_block = (
        f"\n{npc_context}\n\nUsa este contexto real como base del NPC a generar."
        if script_type == "npc" and npc_context
        else ""
    )
    return (
        f'Crea un script de tipo "{label}" para CrystalServer (https://github.com/zimbadev/crystalserver).\n'
        f"{context_block}"
        + "\n\nDescripción adicional de lo que debe hacer el script:\n"
        + '"""\n'
        + f"{description}\n"
        + '"""\n'
        + "\nResponde con el código Lua completo dentro de un bloque ```lua, y antes del bloque "
        + "una explicación breve (máximo 4 líneas) de cómo funciona y dónde colocar el archivo "
        + "(ej: data/scripts/npc/, data/scripts/actions/, etc)."
    )


def build_review_prompt(script: str) -> str:
    """Review-panel prompt (mirror ReviewPanel.runReview)."""
    return (
        "Revisa el siguiente script Lua y corrígelo para que sea 100% compatible con\n"
        "CrystalServer (https://github.com/zimbadev/crystalserver). Puede ser un script antiguo de\n"
        "TFS 0.x/OTX, de Canary, o ya de CrystalServer con errores.\n"
        "\n"
        "Script a revisar:\n"
        "```lua\n"
        f"{script}\n"
        "```\n"
        "\n"
        "Responde primero con una lista breve de los problemas encontrados y las correcciones aplicadas\n"
        "(máximo 8 puntos), y luego el script COMPLETO ya corregido dentro de un bloque ```lua."
    )


def extract_lua_code(response_text: str) -> str:
    """First ```lua block, else first generic block, else raw (mirror)."""
    match = re.search(r"```lua\s*([\s\S]*?)```", response_text or "", re.IGNORECASE)
    if match:
        return match.group(1).strip()
    match = re.search(r"```\s*([\s\S]*?)```", response_text or "")
    if match:
        return match.group(1).strip()
    return (response_text or "").strip()


def split_explanation(response_text: str) -> str:
    """Text before the first code fence (mirror rawResponse.split('```')[0])."""
    return (response_text or "").split("```")[0].strip()


def _first_string(*candidates: object) -> str | None:
    for candidate in candidates:
        if isinstance(candidate, str) and candidate.strip():
            return candidate
    return None


def parse_response_text(data: object) -> str | None:
    """Multi-format response parsing (mirror aiClient parseResponseText)."""
    if isinstance(data, str):
        return data if data.strip() else None
    if not isinstance(data, dict):
        return None
    choices = data.get("choices")
    first_choice = choices[0] if isinstance(choices, list) and choices else None
    message = first_choice.get("message") if isinstance(first_choice, dict) else None
    content = data.get("content")
    first_content = content[0] if isinstance(content, list) and content else None
    candidates = data.get("candidates")
    first_candidate = candidates[0] if isinstance(candidates, list) and candidates else None
    candidate_content = first_candidate.get("content") if isinstance(first_candidate, dict) else None
    parts = candidate_content.get("parts") if isinstance(candidate_content, dict) else None
    gemini_text = " ".join(
        part.get("text", "") for part in (parts or []) if isinstance(part, dict) and part.get("text")
    )
    nested_data = data.get("data")
    nested = nested_data.get("content") if isinstance(nested_data, dict) else None
    if nested is None and isinstance(nested_data, dict):
        nested = nested_data.get("message")
    return _first_string(
        message.get("content") if isinstance(message, dict) else None,
        first_choice.get("text") if isinstance(first_choice, dict) else None,
        data.get("content") if isinstance(data.get("content"), str) else None,
        data.get("result"),
        data.get("response"),
        data.get("text"),
        first_content.get("text") if isinstance(first_content, dict) else None,
        gemini_text or None,
        nested if isinstance(nested, str) else None,
    )


def build_request(
    protocol: str,
    endpoint: str,
    model: str,
    api_key: str,
    system: str,
    prompt: str,
    max_tokens: int,
) -> tuple[str, dict[str, str], dict]:
    """(url, headers, json body) per provider protocol. Key only in headers."""
    if protocol == "anthropic":
        url = (endpoint or "https://api.anthropic.com/v1/messages").rstrip("/")
        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        }
        body = {
            "model": model,
            "max_tokens": max(1, int(max_tokens)),
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
        }
        return url, headers, body
    if protocol == "gemini":
        base = (endpoint or "https://generativelanguage.googleapis.com/v1beta/models").rstrip("/")
        url = f"{base}/{model}:generateContent"
        headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
        body = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": max(1, int(max_tokens))},
        }
        return url, headers, body
    url = endpoint
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
    body = {
        "model": model,
        "max_tokens": max(1, int(max_tokens)),
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
    }
    return url, headers, body


def call_ai(
    *,
    system: str,
    prompt: str,
    endpoint: str,
    model: str,
    api_key: str = "",
    protocol: str = "openai",
    max_tokens: int = 4000,
    timeout: int = 60,
) -> str:
    """POST the prompt and return the parsed text. Raises ScriptCreatorError."""
    key = (api_key or "").strip() or os.environ.get(ENV_API_KEY, "").strip()
    if not key:
        raise ScriptCreatorError(
            "No hay API key disponible. Escribe tu key en la HUD o define "
            f"{ENV_API_KEY} como variable de entorno."
        )
    if not (endpoint or "").strip():
        raise ScriptCreatorError("Configura el endpoint del proveedor en la HUD.")
    if not (model or "").strip():
        raise ScriptCreatorError("Configura el modelo en la HUD.")
    url, headers, body = build_request(
        protocol, endpoint.strip(), model.strip(), key, system, prompt, max_tokens
    )
    request = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"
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
        raise ScriptCreatorError(f"Error de la API ({exc.code}): {detail}") from exc
    except urllib.error.URLError as exc:
        raise ScriptCreatorError(f"No se pudo contactar la API: {exc.reason}") from exc
    except TimeoutError as exc:
        raise ScriptCreatorError("La API no respondió a tiempo.") from exc
    try:
        data: object = json.loads(raw)
    except ValueError:
        data = raw
    if status != 200:
        detail = data.get("error", {}).get("message") if isinstance(data, dict) else str(data)[:500]
        raise ScriptCreatorError(f"Error de la API ({status}): {detail}")
    text = parse_response_text(data)
    if not text:
        preview = raw[:500] if isinstance(raw, str) else json.dumps(data)[:500]
        raise ScriptCreatorError(
            "La API respondió pero no se pudo interpretar el formato. "
            "Revisa endpoint/modelo en la configuración avanzada.\n\n"
            f"Respuesta cruda: {preview}"
        )
    return text
