"""Script Creator — paridad con ricker72/Npc-Maker + providers propios."""
from __future__ import annotations

import io
import json
import os
import urllib.error

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from workspace_core import script_creator as module
from workspace_core.script_creator import (
    AI_PROVIDERS,
    ScriptCreatorError,
    ScriptCreatorSettings,
    build_create_prompt,
    build_npc_context_summary,
    build_request,
    build_review_prompt,
    call_ai,
    extract_lua_code,
    parse_response_text,
    provider_by_key,
    split_explanation,
)


def test_provider_presets():
    assert len(AI_PROVIDERS) == 7
    by_key = {provider["key"]: provider for provider in AI_PROVIDERS}
    assert by_key["paxsenix"]["endpoint"] == "https://api.paxsenix.org/v1/chat/completions"
    assert by_key["paxsenix"]["model"] == "gpt-4o"
    assert by_key["claude"]["protocol"] == "anthropic"
    assert by_key["gemini"]["protocol"] == "gemini"
    assert by_key["custom"]["endpoint"] == ""
    assert provider_by_key("nope")["key"] == "paxsenix"


def test_openai_request_shape():
    url, headers, body = build_request(
        "openai", "https://x.test/v1/chat/completions", "m1", "KEY", "sys", "hi", 4000
    )
    assert url == "https://x.test/v1/chat/completions"
    assert headers["Authorization"] == "Bearer KEY"
    assert body["model"] == "m1" and body["max_tokens"] == 4000
    assert body["messages"] == [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "hi"},
    ]
    assert "KEY" not in json.dumps(body)


def test_anthropic_request_shape():
    url, headers, body = build_request(
        "anthropic", "https://api.anthropic.com/v1/messages", "m2", "KEY", "sys", "hi", 10
    )
    assert url.endswith("/v1/messages")
    assert headers["x-api-key"] == "KEY" and headers["anthropic-version"] == "2023-06-01"
    assert body["system"] == "sys"
    assert body["messages"] == [{"role": "user", "content": "hi"}]
    assert "KEY" not in json.dumps(body)


def test_gemini_request_shape():
    url, headers, body = build_request(
        "gemini", "https://example.test/models", "gemini-2.0-flash", "KEY", "sys", "hi", 10
    )
    assert url == "https://example.test/models/gemini-2.0-flash:generateContent"
    assert headers["x-goog-api-key"] == "KEY"
    assert body["contents"][0]["parts"] == [{"text": "hi"}]
    assert "KEY" not in json.dumps(body)


def test_parse_response_formats():
    assert parse_response_text({"choices": [{"message": {"content": "A"}}]}) == "A"
    assert parse_response_text({"choices": [{"text": "B"}]}) == "B"
    assert parse_response_text({"content": [{"text": "C"}]}) == "C"
    assert parse_response_text({"candidates": [{"content": {"parts": [{"text": "D"}]}}]}) == "D"
    assert parse_response_text({"result": "E"}) == "E"
    assert parse_response_text("raw") == "raw"
    assert parse_response_text({}) is None


def test_extract_lua_code():
    assert extract_lua_code("intro\n```lua\nCODE\n```\noutro") == "CODE"
    assert extract_lua_code("x\n```\nPLAIN\n```") == "PLAIN"
    assert extract_lua_code("  just code  ") == "just code"
    assert split_explanation("line1\nline2\n```lua\nCODE\n```") == "line1\nline2"


def test_prompts_mirror_jsx():
    npc = {
        "name": "Bob", "health": 100, "maxHealth": 100,
        "outfit": {"lookType": 128, "lookHead": 1, "lookBody": 2, "lookLegs": 3, "lookFeet": 4, "lookAddons": 0, "lookMount": 0},
        "messages": {"greet": "Hi", "farewell": "Bye", "walkaway": "Hey"},
        "shop": {"items": [{"name": "rope", "id": 2120, "buy": 50, "sell": ""}]},
        "keywords": [{"keyword": "job", "response": "I sell."}],
    }
    summary = build_npc_context_summary(npc)
    assert "Bob" in summary and "lookType=128" in summary and '"job" -> "I sell."' in summary
    prompt = build_create_prompt("npc", summary, "sells ropes")
    assert '"NPC"' in prompt and "sells ropes" in prompt and "```lua" in prompt
    other = build_create_prompt("action", summary, "opens door")
    assert '"Action"' in other and "Bob" not in other
    review = build_review_prompt("function onUse(cid) end")
    assert "```lua" in review and "máximo 8 puntos" in review


def test_settings_roundtrip():
    settings = ScriptCreatorSettings.from_dict({"provider": "deepseek"})
    assert settings.provider == "deepseek"
    assert settings.endpoint == "https://api.deepseek.com/chat/completions"
    assert ScriptCreatorSettings.from_dict({}).provider == "paxsenix"
    assert ScriptCreatorSettings.from_dict(None).model == "gpt-4o"


def _env_without_key(monkeypatch):
    monkeypatch.delenv(module.ENV_API_KEY, raising=False)


def test_call_ai_requires_key(monkeypatch):
    _env_without_key(monkeypatch)
    with pytest.raises(ScriptCreatorError, match="API key"):
        call_ai(system="s", prompt="p", endpoint="https://x", model="m", api_key="")


class _FakeResponse:
    def __init__(self, payload: bytes, status: int = 200):
        self._payload = payload
        self.status = status

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_call_ai_openai_success(monkeypatch):
    _env_without_key(monkeypatch)
    body = {"choices": [{"message": {"content": "hello ```lua\nCODE\n```"}}]}
    captured = {}

    def fake_urlopen(request, timeout=None):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return _FakeResponse(json.dumps(body).encode("utf-8"))

    monkeypatch.setattr(module.urllib.request, "urlopen", fake_urlopen)
    text = call_ai(system="s", prompt="p", endpoint="https://x.test/v1", model="m", api_key="SECRET")
    assert text == "hello ```lua\nCODE\n```"
    assert captured["headers"].get("Authorization") == "Bearer SECRET"
    assert "SECRET" not in json.dumps(captured["body"])


def test_call_ai_http_error_hides_key(monkeypatch):
    _env_without_key(monkeypatch)

    def fake_urlopen(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"error": {"message": "bad key"}}')
        )

    monkeypatch.setattr(module.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(ScriptCreatorError, match="401") as excinfo:
        call_ai(system="s", prompt="p", endpoint="https://x", model="m", api_key="SECRET")
    assert "SECRET" not in str(excinfo.value)


def test_hud_smoke(monkeypatch):
    from PySide6.QtCore import QThread
    from PySide6.QtWidgets import QApplication

    from panels.script_creator_hud import ScriptCreatorHud

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(
        module, "call_ai", lambda **kwargs: "Short explanation.\n```lua\nGENERATED\n```"
    )
    hud = ScriptCreatorHud()
    hud.show()
    try:
        assert hud.tabs.count() == 2
        assert hud.provider_combo.count() == 7
        assert "missing" in hud.key_pill.text()

        hud._api_key = "abc"
        hud._update_key_pill()
        assert "memory only" in hud.key_pill.text()
        hud._forget_key()
        assert "missing" in hud.key_pill.text()

        hud.advanced_toggle.setChecked(True)
        assert hud.advanced_body.isVisible()
        hud._endpoint_edit.setText("https://x.test/v1")
        hud._model_edit.setText("m-test")
        hud._sync_settings_from_inputs()
        assert hud._settings.endpoint == "https://x.test/v1"

        hud.create_description.setPlainText("a trader npc")
        hud._create_generate()
        for _ in range(200):
            app.processEvents()
            QThread.msleep(10)
            if hud.create_result.toPlainText():
                break
        assert hud.create_result.toPlainText() == "GENERATED"
        assert "Short explanation." in hud.create_explanation.toPlainText()

        hud.tabs.setCurrentIndex(1)
        hud.review_input.setPlainText("function onUse(cid) end")
        hud._review_go()
        for _ in range(200):
            app.processEvents()
            QThread.msleep(10)
            if hud.review_result.toPlainText():
                break
        assert hud.review_result.toPlainText() == "GENERATED"

        hud._create_clear()
        assert hud.create_result.toPlainText() == ""
        hud._review_clear()
        assert hud.review_result.toPlainText() == ""
    finally:
        hud.close()
