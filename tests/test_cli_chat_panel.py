from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from panels.cli_chat_panel import CliChatPanel


class _Services:
    ai = object()


def test_chat_builds_constrained_prompt_without_mutation():
    app = QApplication.instance() or QApplication([])
    panel = CliChatPanel(_Services())
    panel._messages = ["Create a port town", "Add a northern dungeon at coordinates 100,100,7"]
    prompt = panel._prompt()
    assert "Planner-constrained" in prompt
    assert "official catalogs" in prompt
    assert "100,100,7" in prompt
    assert "Do not mutate" in prompt
    panel.deleteLater()
    app.processEvents()
