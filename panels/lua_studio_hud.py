"""Lua Studio (RME Scripts window parity, floating).

Write .lua scripts against the editor API, run them sandboxed and read
the console: script list (enable/disable), New/Save/Delete/Reload/Folder,
Run ▶, output console and a built-in API reference tab. Map writes apply
atomically through the certified transaction path (undoable); a failing
script changes nothing.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QStringListModel, QTimer
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

API_REFERENCE = """<h3>🌙 Lua API — RME Alpha AI subcore</h3>
<p>Sandboxed: <b>no</b> os / io / package / debug / require / dofile.
<code>print(...)</code> writes to this console.</p>
<pre>
-- Map (read + recorded writes, applied atomically on success)
app.map:name()  app.map:width()  app.map:height()  app.map:tileCount()
tile = app.map:getTile(x, y, z)   -- or app.getTile(x, y, z)
for tile in app.map:tiles() do ... end
tile:pos()            -- {x, y, z}
tile:ground()         -- ground id or nil
tile:items()          -- {id, id, ...}
tile:addItem(id)      -- true when recorded (1..65535)
tile:removeItem(id)    -- removes first matching stack entry
tile:setGround(id)    -- replaces ground on apply
tile:creature()       -- {name, kind} or nil

-- Brushes &amp; palettes
Brushes:getNames()            -- {"Acid...", ...}
Brushes:get("Acid")           -- {name, type, tileset} or nil
app.getBrush()                -- {type = current brush type}
app.setBrush("Acid")          -- arms the palette brush, true/false

-- Viewport &amp; selection
app.centerOn(x, y, z)         -- jumps the viewport
Selection.get()               -- {{x,y,z}, ...}
Selection.set({{x=1,y=2,z=7}})-- replaces the selection
Position(x, y, z)             -- position value
app.log("...")  app.version()
</pre>
<p>Writes land through <b>one atomic undoable transaction</b>; out-of-bounds
or invalid ops are skipped and reported. Failing scripts change nothing.</p>
"""


class _LuaHighlighter(QSyntaxHighlighter):
    """Lua painter: keywords/strings/numbers + depth rainbow brackets.

    Bracket colors ride QTextBlock state so nesting paints like the
    Bracket Pair Colorization aids (depth cycles 6 hues). Brackets inside
    strings/comments keep their string/comment color — only real code
    brackets recolor.
    """

    KEYWORDS = {
        "and", "break", "do", "else", "elseif", "end", "false", "for",
        "function", "goto", "if", "in", "local", "nil", "not", "or",
        "repeat", "return", "then", "true", "until", "while",
    }

    BRACKET_COLORS = ("#ffd700", "#da70d6", "#87cefa", "#7cfc00", "#ffa07a", "#40e0d0")
    BRACKET_PAIRS = {"(": ")", "[": "]", "{": "}"}
    BRACKET_CLOSE = {")": "(", "]": "[", "}": "{"}

    def __init__(self, document) -> None:
        super().__init__(document)
        self._keyword = QTextCharFormat()
        self._keyword.setForeground(QColor("#c586c0"))
        self._keyword.setFontWeight(QFont.Bold)
        self._string = QTextCharFormat()
        self._string.setForeground(QColor("#ce9178"))
        self._number = QTextCharFormat()
        self._number.setForeground(QColor("#b5cea8"))
        self._comment = QTextCharFormat()
        self._comment.setForeground(QColor("#6a9955"))
        self._comment.setFontItalic(True)
        self._bracket_formats = []
        for color in self.BRACKET_COLORS:
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(color))
            fmt.setFontWeight(QFont.Bold)
            self._bracket_formats.append(fmt)

    @staticmethod
    def _masked_spans(text: str) -> list[tuple[int, int]]:
        """(start, end) spans of strings/comments (brackets inside ignored)."""
        import re

        spans: list[tuple[int, int]] = []
        for pattern in (r"--\[\[.*?\]\]", r"--[^\n]*",
                        r"\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'"):
            for match in re.finditer(pattern, text):
                spans.append((match.start(), match.end()))
        return spans

    @staticmethod
    def _is_masked(pos: int, spans: list[tuple[int, int]]) -> bool:
        return any(start <= pos < end for start, end in spans)

    def highlightBlock(self, text: str) -> None:
        import re

        spans = self._masked_spans(text)
        for start, end in spans:
            self.setFormat(start, end - start, self._comment if text[start:start + 2] == "--" else self._string)
        for match in re.finditer(r"\b\d+(?:\.\d+)?\b", text):
            if not self._is_masked(match.start(), spans):
                self.setFormat(match.start(), match.end() - match.start(), self._number)
        for match in re.finditer(r"[A-Za-z_][A-Za-z0-9_]*", text):
            if match.group(0) in self.KEYWORDS and not self._is_masked(match.start(), spans):
                self.setFormat(match.start(), match.end() - match.start(), self._keyword)
        depth = self.previousBlockState()
        depth = 0 if depth < 0 else depth
        for index, char in enumerate(text):
            if self._is_masked(index, spans):
                continue
            if char in self.BRACKET_PAIRS:
                self.setFormat(index, 1, self._bracket_formats[depth % len(self._bracket_formats)])
                depth += 1
            elif char in self.BRACKET_CLOSE:
                depth = max(0, depth - 1)
                self.setFormat(index, 1, self._bracket_formats[depth % len(self._bracket_formats)])
        self.setCurrentBlockState(depth)


# -- Assistance helpers (Qt-free, unit-tested) ------------------------------

#: Words offered by autocomplete: real subcore API + Lua keywords/stdlib.
#: Only names that actually run in the sandbox (server-side TFS globals
#: like player:sendTextMessage are NOT suggested — they would error).
LUA_COMPLETE_WORDS = sorted({
    # Lua keywords + stdlib present in the sandbox
    "and", "break", "do", "else", "elseif", "end", "false", "for",
    "function", "goto", "if", "in", "local", "nil", "not", "or",
    "repeat", "return", "then", "true", "until", "while",
    "print", "tostring", "tonumber", "type", "pairs", "ipairs",
    "table", "string", "math",
    # subcore globals
    "app", "Map", "Tile", "Brushes", "Position", "Selection",
    # app.*
    "getTile", "tiles", "getBrush", "setBrush", "centerOn", "log", "version",
    # Map/Tile
    "name", "width", "height", "tileCount", "pos", "ground", "items",
    "addItem", "removeItem", "setGround", "creature",
    # Brushes/Selection/Position
    "get", "getNames", "set", "x", "y", "z",
})


def lint_lua_source(code: str) -> list[str]:
    """Basic real-time diagnostics (EmmyLua-style subset, honest scope).

    Checks balanced ()[]{} outside strings/comments, block openers
    (function/if/for/while/do) vs `end`, repeat vs until, and
    unterminated single-line strings. Full type inference is out of
    scope — the sandbox error on Run stays authoritative.
    """
    import re

    issues: list[str] = []
    lines = (code or "").split("\n")
    depth = 0
    repeats = 0
    for number, line in enumerate(lines, 1):
        stripped = re.sub(r"\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'", '""', line)
        stripped = re.sub(r"--.*$", "", stripped)
        for char in stripped:
            if char in "([{":
                depth += 1
            elif char in ")]}":
                depth -= 1
                if depth < 0:
                    issues.append(f"line {number}: unexpected closing '{char}'")
                    depth = 0
        for word in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", stripped):
            if word in {"function", "if", "for", "while"} or (
                word == "do" and not re.search(r"\b(for|while)\b.*\bdo\b", stripped)
            ):
                depth += 10
            elif word == "end":
                if depth >= 10:
                    depth -= 10
                else:
                    issues.append(f"line {number}: 'end' without a block")
            elif word == "repeat":
                repeats += 1
            elif word == "until":
                if repeats:
                    repeats -= 1
                else:
                    issues.append(f"line {number}: 'until' without 'repeat'")
        if re.search(r'"[^"\n]*$|\'[^\'\n]*$', line) and "--" not in line.split('"')[0][-40:]:
            quotes = line.count('"') + line.count("'")
            if quotes % 2:
                issues.append(f"line {number}: unterminated string?")
    if depth:
        issues.append(f"{depth % 10} unclosed bracket(s), {depth // 10} unclosed block(s)")
    if repeats:
        issues.append(f"{repeats} 'repeat' without 'until'")
    return issues


def format_lua_source(code: str) -> str:
    """Conservative indent normalizer (Lua Formatter subset, honest scope).

    Only rewrites LEADING whitespace per line from block structure
    (function/if/for/while/do/repeat + end/until/else/elseif); line
    content is never touched, so it cannot break code. Continuation
    lines and table literals keep a single extra level.
    """
    import re

    out: list[str] = []
    level = 0
    for raw_line in (code or "").split("\n"):
        line = raw_line.strip()
        if not line:
            out.append("")
            continue
        code_part = re.sub(r"\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'", '""', line)
        code_part = re.sub(r"--.*$", "", code_part)
        first = re.split(r"\s|\(|\)", code_part, maxsplit=1)[0]
        if first in {"end", "until"} or code_part.startswith("}"):
            level = max(0, level - 1)
        elif first in {"else", "elseif"}:
            current = max(0, level - 1)
            out.append("    " * current + line)
            continue
        out.append("    " * level + line)
        opens = len(re.findall(r"\bfunction\b|\bif\b|\bfor\b|\bwhile\b|\bdo\b|\brepeat\b|\{", code_part))
        closes = len(re.findall(r"\bend\b|\buntil\b|\}", code_part))
        level = max(0, level + opens - closes)
    return "\n".join(out)


def scan_lua_functions(code: str) -> list[tuple[str, int]]:
    """(name, 1-based line) for `function name(` declarations (navigator)."""
    import re

    found = []
    for number, line in enumerate((code or "").split("\n"), 1):
        match = re.search(r"\bfunction\s+([A-Za-z_][A-Za-z0-9_.:]*)", line)
        if match and not line.strip().startswith("--"):
            found.append((match.group(1), number))
    return found


class LuaStudioHud(QDialog):
    """Floating Lua script studio."""

    def __init__(self, manager: Any, on_applied=None, parent=None) -> None:
        super().__init__(parent, Qt.Tool)
        self.setWindowTitle("🌙 Lua Studio")
        self.resize(960, 620)
        self._manager = manager
        self._on_applied = on_applied
        self._current: str | None = None
        self._dirty = False
        self.setStyleSheet(
            "QDialog { background:#0e1420; }"
            "QLabel { color:#e8eef6; }"
            "QListWidget, QTextEdit, QTextBrowser { background:#131a26; color:#e8eef6; "
            "border:1px solid #2b3b52; border-radius:8px; }"
            "QPushButton { background:#1d2f47; color:#ffffff; border:1px solid #7ce7f4; "
            "padding:7px 14px; border-radius:7px; font-weight:700; }"
            "QPushButton:hover { background:#274a6b; }"
            "QPushButton:disabled { color:#5a6a7d; border-color:#2b3b52; }"
            "QTabWidget::pane { border:1px solid #2b3b52; border-radius:8px; }"
            "QTabBar::tab { background:#16202f; color:#e8eef6; padding:6px 14px; "
            "border-top-left-radius:6px; border-top-right-radius:6px; }"
            "QTabBar::tab:selected { background:#274a6b; font-weight:700; }"
        )
        root = QVBoxLayout(self)
        splitter = QSplitter(Qt.Horizontal, self)
        root.addWidget(splitter, 1)

        left = QWidget(splitter)
        left_layout = QVBoxLayout(left)
        left_layout.addWidget(QLabel("📜 Scripts", left))
        self._list = QListWidget(left)
        left_layout.addWidget(self._list, 1)
        row = QHBoxLayout()
        self._new_button = QPushButton("＋", left)
        self._delete_button = QPushButton("🗑", left)
        self._reload_button = QPushButton("⟳", left)
        self._folder_button = QPushButton("📂", left)
        for button in (self._new_button, self._delete_button, self._reload_button, self._folder_button):
            button.setFixedWidth(44)
            row.addWidget(button)
        left_layout.addLayout(row)
        splitter.addWidget(left)

        center = QWidget(splitter)
        center_layout = QVBoxLayout(center)
        nav_row = QHBoxLayout()
        nav_row.addWidget(QLabel("ƒx", center))
        self._func_combo = QComboBox(center)
        self._func_combo.setMinimumWidth(220)
        self._func_combo.setToolTip("Jump to function")
        nav_row.addWidget(self._func_combo, 1)
        center_layout.addLayout(nav_row)
        tabs = QTabWidget(center)
        self._editor = QTextEdit(tabs)
        font = QFont("Consolas", 11)
        font.setStyleHint(QFont.Monospace)
        self._editor.setFont(font)
        self._editor.setTabStopDistance(32.0)
        _LuaHighlighter(self._editor.document())
        tabs.addTab(self._editor, "✏️ Editor")
        api_view = QTextBrowser(tabs)
        api_view.setOpenExternalLinks(False)
        api_view.setHtml(API_REFERENCE)
        tabs.addTab(api_view, "📖 API")
        center_layout.addWidget(tabs, 1)
        run_row = QHBoxLayout()
        self._run_button = QPushButton("▶ Run", center)
        self._run_button.setStyleSheet("background:#1d5c46; border-color:#7cf4c0;")
        self._save_button = QPushButton("💾 Save", center)
        self._clear_button = QPushButton("🧹 Clear", center)
        self._clear_button.setToolTip("Clear the editor (file untouched)")
        self._format_check = QCheckBox("✨ Format on save", center)
        self._format_check.setChecked(True)
        self._format_check.setToolTip("Re-indent leading whitespace on save (content untouched)")
        run_row.addWidget(self._run_button)
        run_row.addWidget(self._save_button)
        run_row.addWidget(self._clear_button)
        run_row.addWidget(self._format_check)
        run_row.addStretch(1)
        self._status = QLabel("Ready.", center)
        run_row.addWidget(self._status)
        center_layout.addLayout(run_row)
        splitter.addWidget(center)

        from PySide6.QtCore import QStringListModel

        self._completer = QCompleter(QStringListModel(LUA_COMPLETE_WORDS, self), self)
        self._completer.setCaseSensitivity(Qt.CaseInsensitive)
        self._completer.setCompletionMode(QCompleter.PopupCompletion)
        self._completer.setWidget(self._editor)
        self._lint_timer = QTimer(self)
        self._lint_timer.setSingleShot(True)
        self._lint_timer.setInterval(800)
        self._lint_timer.timeout.connect(self._run_lint)
        self._editor.cursorPositionChanged.connect(self._highlight_matching_bracket)

        self._console = QTextEdit(self)
        self._console.setReadOnly(True)
        self._console.setMaximumHeight(150)
        self._console.setFont(font)
        root.addWidget(QLabel("🖥️ Console", self))
        root.addWidget(self._console)
        splitter.setSizes([220, 700])

        self._list.itemClicked.connect(self._open_selected)
        self._list.itemChanged.connect(self._toggle_enabled)
        self._new_button.clicked.connect(self._new_script)
        self._delete_button.clicked.connect(self._delete_script)
        self._reload_button.clicked.connect(self._reload_scripts)
        self._folder_button.clicked.connect(self._open_folder)
        self._run_button.clicked.connect(self._run_editor)
        self._save_button.clicked.connect(self._save_current)
        self._clear_button.clicked.connect(self._clear_editor)
        self._editor.textChanged.connect(self._mark_dirty)
        self._editor.textChanged.connect(lambda: self._lint_timer.start())
        self._func_combo.activated.connect(self._jump_to_function)
        self.refresh_scripts()

    # -- scripts ---------------------------------------------------------
    def refresh_scripts(self) -> None:
        records = self._manager.discover_scripts()
        self._list.blockSignals(True)
        self._list.clear()
        for record in records:
            item = QListWidgetItem(f"{'✅' if record.enabled else '🚫'} {record.name}")
            item.setData(256, record.path)
            item.setCheckState(Qt.Checked if record.enabled else Qt.Unchecked)
            flags = item.flags() | Qt.ItemIsUserCheckable
            item.setFlags(flags)
            self._list.addItem(item)
        self._list.blockSignals(False)

    def _toggle_enabled(self, item: QListWidgetItem) -> None:
        self._manager.set_script_enabled(
            str(item.data(256)), item.checkState() == Qt.Checked,
        )
        prefix = "✅" if item.checkState() == Qt.Checked else "🚫"
        text = item.text()
        item.setText(f"{prefix} {text[2:]}" if len(text) > 2 else text)

    def _open_selected(self) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        if self._confirm_unsaved():
            return
        path = str(item.data(256))
        try:
            self._editor.setPlainText(Path(path).read_text(encoding="utf-8", errors="replace"))
        except OSError as exc:
            self._print(f"⚠️ Cannot read {path}: {exc}", error=True)
            return
        self._current = path
        self._dirty = False
        self._status.setText(f"Editing {Path(path).name}")

    def _confirm_unsaved(self) -> bool:
        if not self._dirty or not self._current:
            return False
        answer = QMessageBox.question(
            self, "Lua Studio", "Save current script first?",
            QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
            QMessageBox.Yes,
        )
        if answer == QMessageBox.Cancel:
            return True
        if answer == QMessageBox.Yes:
            self._save_current()
        return False

    def _mark_dirty(self) -> None:
        self._dirty = True

    def _clear_editor(self) -> None:
        """🧹 Clear the editor buffer (file untouched until Save)."""
        if not self._editor.toPlainText().strip():
            return
        answer = QMessageBox.question(
            self, "Lua Studio", "Clear the editor? (Unsaved file kept on disk.)",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self._editor.clear()
        self._dirty = True
        self._status.setText("Editor cleared 🧹")

    # -- assistance: lint, format, brackets, navigator --------------------
    def _run_lint(self) -> None:
        """Debounced real-time diagnostics (basic scope, honest label)."""
        issues = lint_lua_source(self._editor.toPlainText())
        self._refresh_function_nav()
        if not issues:
            if self._status.text().startswith("⚠️"):
                self._status.setText("✅ clean")
            return
        self._status.setText(f"⚠️ {len(issues)} issue(s): {issues[0]}")

    def _refresh_function_nav(self) -> None:
        found = scan_lua_functions(self._editor.toPlainText())
        self._func_combo.blockSignals(True)
        self._func_combo.clear()
        for name, line in found:
            self._func_combo.addItem(f"{name}  ·  :{line}", line)
        self._func_combo.blockSignals(False)

    def _jump_to_function(self, index: int) -> None:
        line = self._func_combo.itemData(index)
        if line is None:
            return
        try:
            line_number = max(1, int(line))
        except (TypeError, ValueError):
            return
        cursor = self._editor.textCursor()
        cursor.movePosition(QTextCursor.Start)
        cursor.movePosition(QTextCursor.Down, QTextCursor.MoveAnchor, line_number - 1)
        self._editor.setTextCursor(cursor)
        self._editor.setFocus()

    def _highlight_matching_bracket(self) -> None:
        """Bracket-pair flash at the cursor (Bracket Toggler parity)."""
        from PySide6.QtGui import QTextCharFormat
        from PySide6.QtWidgets import QTextEdit

        selections = []
        cursor = self._editor.textCursor()
        pos = cursor.position()
        block = cursor.block()
        text = block.text()
        offset = pos - block.position()
        pairs = {"(": ")", "[": "]", "{": "}"}
        closers = {")": "(", "]": "[", "}": "{"}
        target, direction = None, 0
        if 0 < offset <= len(text) and text[offset - 1] in pairs:
            target, direction, start = pairs[text[offset - 1]], 1, offset - 1
        elif offset < len(text) and text[offset] in closers:
            target, direction, start = text[offset], -1, offset
        if target is not None:
            depth = 0
            scan = range(start, len(text), 1) if direction > 0 else range(start, -1, -1)
            for index in scan:
                char = text[index]
                if char == (text[start] if direction > 0 else target):
                    depth += 1
                elif char == (target if direction > 0 else text[start]):
                    depth -= 1
                    if depth == 0:
                        fmt = QTextCharFormat()
                        fmt.setBackground(QColor("#3a3a00"))
                        for point in (start, index):
                            extra = QTextEdit.ExtraSelection()
                            pick = QTextCursor(block)
                            pick.setPosition(block.position() + point)
                            pick.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, 1)
                            extra.cursor = pick
                            extra.format = fmt
                            selections.append(extra)
                        break
        self._editor.setExtraSelections(selections)

    def _new_script(self) -> None:
        if self._confirm_unsaved():
            return
        folder = self._manager.ensure_folder()
        index, candidate = 1, folder / "untitled.lua"
        while candidate.is_file():
            index += 1
            candidate = folder / f"untitled{index}.lua"
        try:
            candidate.write_text("-- New script\n", encoding="utf-8")
        except OSError as exc:
            self._print(f"⚠️ Cannot create script: {exc}", error=True)
            return
        self.refresh_scripts()
        for row in range(self._list.count()):
            if str(self._list.item(row).data(256)) == str(candidate):
                self._list.setCurrentRow(row)
                self._open_selected()
                break

    def _delete_script(self) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        path = str(item.data(256))
        answer = QMessageBox.question(
            self, "Lua Studio", f"Delete {Path(path).name}?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            Path(path).unlink()
        except OSError as exc:
            self._print(f"⚠️ Cannot delete: {exc}", error=True)
            return
        if self._current == path:
            self._current, self._dirty = None, False
            self._editor.clear()
        self.refresh_scripts()

    def _reload_scripts(self) -> None:
        self.refresh_scripts()
        self._print("⟳ Scripts reloaded.")

    def _open_folder(self) -> None:
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl

        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._manager.ensure_folder())))

    def _save_current(self) -> None:
        if not self._current:
            self._new_script()
            if not self._current:
                return
        if self._format_check.isChecked():
            formatted = format_lua_source(self._editor.toPlainText())
            if formatted != self._editor.toPlainText():
                self._editor.setPlainText(formatted)
        try:
            Path(self._current).write_text(self._editor.toPlainText(), encoding="utf-8")
        except OSError as exc:
            self._print(f"⚠️ Cannot save: {exc}", error=True)
            return
        self._dirty = False
        self._status.setText(f"Saved {Path(self._current).name}")

    # -- run --------------------------------------------------------------
    def _print(self, text: str, error: bool = False) -> None:
        prefix = "❌ " if error else ""
        self._console.append(f"{prefix}{text}")

    def _run_editor(self) -> None:
        code = self._editor.toPlainText()
        if not code.strip():
            return
        self._run_button.setEnabled(False)
        try:
            result, report = self._manager.run_source(code)
        finally:
            self._run_button.setEnabled(True)
        for line in result.output:
            self._print(line)
        for line in result.errors:
            self._print(f"Error: {line}", error=True)
        if report is not None:
            self._print(f"🗺️ {report.message}")
            if report.ok and report.tiles and callable(self._on_applied):
                try:
                    self._on_applied(report.tiles)
                except Exception as exc:
                    self._print(f"⚠️ Refresh failed: {exc}", error=True)
        self._status.setText("OK ✅" if result.ok else "Failed ❌")
