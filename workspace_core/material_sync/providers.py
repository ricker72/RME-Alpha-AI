"""Fase 7: proveedores de IA OpenAI-compatibles (sin Qt, solo stdlib).

Todos exponen ``POST {base}/chat/completions`` con Bearer y responden
``{choices: [{message: {content}}]}``. La key solo vive en memoria o en su
variable de entorno; nunca en disco, logs ni builds.

- zen: OpenCode Zen (modelos `-free` filtrados; ver zen_client).
- mistral: Ministral vía La Plateforme (`MISTRAL_API_KEY`).
- cerebras: Inference API (`CEREBRAS_API_KEY`); catálogo público sin key.
- llm7: `LLM7_API_KEY` o anónimo (`unused`, 500k tok/día, modelos `turbo`).
- nvidia: NIM en integrate.api.nvidia.com (`NVIDIA_API_KEY`).
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from .zen_client import BROWSER_HEADERS


class ProviderError(RuntimeError):
    """Error controlado de proveedor (mostrable en la HUD)."""


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    label: str
    base_url: str
    key_env: str
    default_model: str
    curated_models: tuple[str, ...] = ()
    public_models_url: str | None = None  # catálogo sin key (cerebras, llm7)
    anonymous_key: str | None = None  # llm7: "unused"


@dataclass
class ProviderModel:
    id: str
    label: str = ""
    raw: dict = field(default_factory=dict)


PROVIDERS: dict[str, ProviderSpec] = {
    "zen": ProviderSpec(
        id="zen", label="OpenCode Zen",
        base_url="https://opencode.ai/zen/v1",
        key_env="OPENCODE_ZEN_API_KEY",
        default_model="muse-spark-1.3-contributor-free",
    ),
    "mistral": ProviderSpec(
        id="mistral", label="Ministral (Mistral AI)",
        base_url="https://api.mistral.ai/v1",
        key_env="MISTRAL_API_KEY",
        default_model="ministral-8b-latest",
        curated_models=("ministral-3b-latest", "ministral-8b-latest",
                        "ministral-14b-latest"),
    ),
    "cerebras": ProviderSpec(
        id="cerebras", label="Cerebras",
        base_url="https://api.cerebras.ai/v1",
        key_env="CEREBRAS_API_KEY",
        default_model="gpt-oss-120b",
        curated_models=("gpt-oss-120b", "zai-glm-4.7", "qwen-3.8-27b"),
        public_models_url="https://api.cerebras.ai/public/v1/models",
    ),
    "llm7": ProviderSpec(
        id="llm7", label="LLM7",
        base_url="https://api.llm7.io/v1",
        key_env="LLM7_API_KEY",
        default_model="default",
        curated_models=("default", "fast"),
        public_models_url="https://api.llm7.io/v1/models",
        anonymous_key="unused",
    ),
    "nvidia": ProviderSpec(
        id="nvidia", label="NVIDIA NIM",
        base_url="https://integrate.api.nvidia.com/v1",
        key_env="NVIDIA_API_KEY",
        default_model="nvidia/nemotron-3.5-super-vl-120b-a12b",
        curated_models=(
            "nvidia/nemotron-3.5-super-vl-120b-a12b",
            "nvidia/nemotron-3-ultra-550b-a55b",
            "z-ai/glm-5.3",
        ),
    ),
}

PROVIDER_ORDER = ("zen", "mistral", "cerebras", "llm7", "nvidia")


def get_spec(provider_id: str) -> ProviderSpec:
    try:
        return PROVIDERS[provider_id]
    except KeyError as exc:
        raise ProviderError(f"Proveedor desconocido: {provider_id}") from exc


def resolve_provider_key(spec: ProviderSpec, explicit: str = "") -> str:
    """Key desde la HUD o el entorno (o anónima si el proveedor lo permite)."""
    key = (explicit or "").strip() or os.environ.get(spec.key_env, "").strip()
    if key:
        return key
    if spec.anonymous_key:
        return spec.anonymous_key
    raise ProviderError(
        f"Sin API key de {spec.label}. Pégala en la HUD o define "
        f"{spec.key_env} como variable de entorno."
    )


def _http_json(method: str, url: str, key: str | None, body: dict | None,
               timeout: int) -> object:
    headers = dict(BROWSER_HEADERS)
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            payload = json.loads(exc.read().decode("utf-8", errors="replace"))
            error = payload.get("error") if isinstance(payload, dict) else None
            detail = (error.get("message") if isinstance(error, dict)
                      else json.dumps(payload)[:300])
        except (ValueError, AttributeError):
            detail = ""
        hint = f" {detail}" if detail else ""
        raise ProviderError(f"Error de {url} ({exc.code}).{hint}") from exc
    except urllib.error.URLError as exc:
        raise ProviderError(f"No se pudo contactar {url}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise ProviderError(f"{url} no respondió a tiempo.") from exc


def _models_from_list(data: object) -> list[ProviderModel]:
    entries = data.get("data") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        raise ProviderError("Catálogo con formato inesperado.")
    models: list[ProviderModel] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        model_id = str(entry.get("id") or "").strip()
        if model_id:
            models.append(ProviderModel(
                id=model_id, label=str(entry.get("name") or model_id), raw=entry))
    return models


def list_models(provider_id: str, api_key: str = "", timeout: int = 30) -> list[ProviderModel]:
    """Modelos del proveedor (vivo si hay endpoint, si no curados)."""
    from .zen_client import list_free_models

    spec = get_spec(provider_id)
    if provider_id == "zen":
        # Zen filtra gratis aquí; el resto devuelve el catálogo completo.
        return [ProviderModel(id=m.id, label=m.label, raw=m.raw)
                for m in list_free_models(api_key, timeout)]
    key: str | None = None
    key_error: ProviderError | None = None
    try:
        key = resolve_provider_key(spec, api_key)
    except ProviderError as exc:
        key_error = exc
    attempts: list[tuple[str, str | None]] = []
    if spec.public_models_url:
        attempts.append((spec.public_models_url, None))
    if key is not None:
        attempts.append((f"{spec.base_url}/models", key))
    last_error: ProviderError | None = None
    for url, auth in attempts:
        try:
            models = _models_from_list(_http_json("GET", url, auth, None, timeout))
            if models:
                _sort_default_first(models, spec)
                return models
        except ProviderError as exc:
            last_error = exc
            continue
    if spec.curated_models:
        return [ProviderModel(id=m, label=m) for m in spec.curated_models]
    raise last_error or key_error or ProviderError(f"Sin modelos para {spec.label}.")


def _sort_default_first(models: list[ProviderModel], spec: ProviderSpec) -> None:
    models.sort(key=lambda m: (m.id != spec.default_model, m.id))


def chat(
    provider_id: str,
    model: str,
    system: str,
    prompt: str,
    api_key: str = "",
    max_tokens: int = 4000,
    temperature: float = 0.2,
    top_p: float = 1.0,
    timeout: int = 90,
) -> str:
    """Chat completions OpenAI-compatible. Devuelve el texto."""
    if provider_id == "zen":
        from .zen_client import chat as zen_chat

        try:
            return zen_chat(system=system, prompt=prompt, model=model,
                            api_key=api_key, max_tokens=max_tokens, timeout=timeout)
        except Exception as exc:
            raise ProviderError(str(exc)) from exc
    spec = get_spec(provider_id)
    key = resolve_provider_key(spec, api_key)
    name = (model or "").strip() or spec.default_model
    body = {
        "model": name,
        "max_tokens": max(1, int(max_tokens)),
        "temperature": float(temperature),
        "top_p": float(top_p),
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
    }
    if provider_id == "nvidia":
        body["extra_body"] = {
            "chat_template_kwargs": {"enable_thinking": True},
        }
    data = _http_json("POST", f"{spec.base_url}/chat/completions", key, body, timeout)
    try:
        content = data["choices"][0]["message"]["content"]  # type: ignore[index]
        text = content.strip() if isinstance(content, str) else None
        if text:
            return text
    except (KeyError, IndexError, TypeError, AttributeError):
        content = "<ilegible>"
    preview = json.dumps(data)[:300] if isinstance(data, (dict, list)) else str(data)[:300]
    raise ProviderError(
        "El proveedor respondió pero el contenido no es texto utilizable "
        f"({preview}). Copia este mensaje y pídele el parche a tu asistente."
    )
