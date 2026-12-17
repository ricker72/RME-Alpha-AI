"""Fase 7: proveedores IA OpenAI-compatibles + selector en HUD (sin red)."""
from __future__ import annotations

import io
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import urllib.error

import pytest

from workspace_core.material_sync import providers
from workspace_core.material_sync.providers import (
    PROVIDER_ORDER,
    PROVIDERS,
    ProviderError,
    chat,
    get_spec,
    list_models,
    resolve_provider_key,
)


def test_registry_integrity():
    assert tuple(PROVIDER_ORDER) == ("zen", "mistral", "cerebras", "llm7", "nvidia")
    assert set(PROVIDERS) == set(PROVIDER_ORDER)
    assert PROVIDERS["mistral"].base_url == "https://api.mistral.ai/v1"
    assert PROVIDERS["mistral"].key_env == "MISTRAL_API_KEY"
    assert "ministral-8b-latest" in PROVIDERS["mistral"].curated_models
    assert PROVIDERS["cerebras"].base_url == "https://api.cerebras.ai/v1"
    assert PROVIDERS["cerebras"].public_models_url is not None
    assert PROVIDERS["llm7"].base_url == "https://api.llm7.io/v1"
    assert PROVIDERS["llm7"].anonymous_key == "unused"
    assert PROVIDERS["nvidia"].base_url == "https://integrate.api.nvidia.com/v1"
    assert PROVIDERS["nvidia"].key_env == "NVIDIA_API_KEY"
    assert PROVIDERS["nvidia"].default_model == "nvidia/nemotron-3.5-super-vl-120b-a12b"
    assert "z-ai/glm-5.3" in PROVIDERS["nvidia"].curated_models
    with pytest.raises(ProviderError):
        get_spec("nope")


def test_key_resolution(monkeypatch):
    spec = PROVIDERS["mistral"]
    monkeypatch.setenv("MISTRAL_API_KEY", "env-key")
    assert resolve_provider_key(spec, "") == "env-key"
    assert resolve_provider_key(spec, "  explicit  ") == "explicit"
    monkeypatch.delenv("MISTRAL_API_KEY")
    with pytest.raises(ProviderError):
        resolve_provider_key(spec, "")
    # LLM7 anónimo: sin key usa "unused" (500k tok/día).
    assert resolve_provider_key(PROVIDERS["llm7"], "") == "unused"


def _fake_chat_response(text="hola"):
    return json.dumps({"choices": [{"message": {"content": text}}]}).encode()


def test_chat_openai_shape(monkeypatch):
    seen: dict = {}

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return _fake_chat_response("hecho")

    def fake_urlopen(request, timeout=None):
        seen["url"] = request.full_url
        seen["auth"] = request.get_header("Authorization")
        seen["body"] = json.loads(request.data.decode())
        return _Resp()

    monkeypatch.setattr(providers.urllib.request, "urlopen", fake_urlopen)
    out = chat("mistral", "ministral-8b-latest", "sys", "hi",
               api_key="k", temperature=0.5, top_p=1.0)
    assert out == "hecho"
    assert seen["url"] == "https://api.mistral.ai/v1/chat/completions"
    assert seen["auth"] == "Bearer k"
    assert seen["body"]["model"] == "ministral-8b-latest"
    assert seen["body"]["temperature"] == 0.5 and seen["body"]["top_p"] == 1.0
    assert [m["role"] for m in seen["body"]["messages"]] == ["system", "user"]


def test_chat_nvidia_snippet_parity(monkeypatch):
    seen: dict = {}

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return _fake_chat_response("9.8")

    def fake_urlopen(request, timeout=None):
        seen["url"] = request.full_url
        seen["body"] = json.loads(request.data.decode())
        return _Resp()

    monkeypatch.setattr(providers.urllib.request, "urlopen", fake_urlopen)
    out = chat("nvidia", "z-ai/glm-5.3", "You are a helpful assistant.",
               "Which number is larger, 9.11 or 9.8?",
               api_key="nv-key", temperature=0.5, top_p=1.0)
    assert out == "9.8"
    assert seen["url"] == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert seen["body"]["model"] == "z-ai/glm-5.3"


def test_list_models_live_and_curated(monkeypatch):
    payload = {"object": "list", "data": [
        {"id": "gpt-oss-120b"}, {"id": "zai-glm-4.7"},
    ]}

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(payload).encode()

    monkeypatch.setattr(providers.urllib.request, "urlopen", lambda r, timeout=None: _Resp())
    models = list_models("cerebras", api_key="k")
    assert [m.id for m in models] == ["gpt-oss-120b", "zai-glm-4.7"]  # default primero

    def boom(request, timeout=None):
        raise urllib.error.URLError("caído")

    monkeypatch.setattr(providers.urllib.request, "urlopen", boom)
    fallback = list_models("mistral", api_key="k")  # curados sin red
    assert [m.id for m in fallback] == list(PROVIDERS["mistral"].curated_models)


def test_chat_non_string_content_is_controlled(monkeypatch):
    import json as _json

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return _json.dumps({"choices": [{"message": {"content": True}}]}).encode()

    monkeypatch.setattr(providers.urllib.request, "urlopen", lambda r, timeout=None: _Resp())
    with pytest.raises(ProviderError, match="no es texto utilizable"):
        chat("nvidia", "z-ai/glm-5.3", "s", "p", api_key="k")


def test_list_models_curated_without_key(monkeypatch):
    # Sin key ni catálogo público: curados (el chat sí exigirá la key).
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    models = list_models("nvidia", api_key="")
    assert [m.id for m in models] == list(PROVIDERS["nvidia"].curated_models)
    assert models[0].id == PROVIDERS["nvidia"].default_model
    with pytest.raises(ProviderError):
        chat("nvidia", PROVIDERS["nvidia"].default_model, "s", "p", api_key="")


def test_chat_bad_format_raises(monkeypatch):
    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"choices": []}'

    monkeypatch.setattr(providers.urllib.request, "urlopen", lambda r, timeout=None: _Resp())
    with pytest.raises(ProviderError):
        chat("llm7", "default", "s", "p", api_key="")


def test_hud_provider_selector_offscreen(monkeypatch):
    from PySide6.QtWidgets import QApplication

    from panels.material_sync_hud import MaterialSyncHud
    from workspace_core.material_sync import providers as providers_module

    app = QApplication.instance() or QApplication([])
    hud = MaterialSyncHud()
    assert [hud._provider_combo.itemData(i) for i in range(hud._provider_combo.count())] == \
        list(PROVIDER_ORDER)
    assert hud._selected_provider() == "zen"

    hud._provider_combo.setCurrentIndex(list(PROVIDER_ORDER).index("nvidia"))
    assert "NVIDIA_API_KEY" in hud._key_edit.placeholderText()

    called: dict = {}

    def fake_chat(provider_id, model, system, prompt, api_key="", **kwargs):
        called.update(provider_id=provider_id, model=model, api_key=api_key)
        return "ok"

    monkeypatch.setattr(providers_module, "chat", fake_chat)
    hud._key_edit.setText("nv-key")
    hud._model_combo.clear()
    hud._model_combo.addItem("z-ai/glm-5.3", "z-ai/glm-5.3")
    assert hud.ask_ai("s", "p") == "ok"
    assert called == {"provider_id": "nvidia", "model": "z-ai/glm-5.3", "api_key": "nv-key"}
    hud.close()
    app.processEvents()
