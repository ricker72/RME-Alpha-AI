"""Light Control HUD — profundidad de luz/sombra y oclusión por colisiones.

Panel flotante (no modal) que controla en vivo el overlay de luz de
MapScene (viewport/map_scene.py + workspace_core/rendering/light_field.py):

- Luz (0-100%): escala la intensidad de cada fuente de luz. 100% = RME.
- Sombra (0-100%): profundidad del ambiente oscuro fuera del alcance de
  cualquier luz. 100% = RME (oscuro), 0% = sin sombra (mapa siempre claro).
- "Respetar colisiones": las luces dejan de atravesar paredes/objetos con
  el flag 'unsight' del cliente (el mismo que usa el juego real para
  visión/hechizos), en vez del falloff puramente radial de RME.

El arrastre de los sliders se debounça (no se reconstruye el overlay en
cada micro-evento de drag) porque refresh_light_overlay recorre un chunk
bulk del área visible en cada rebuild; sin debounce un drag rápido puede
disparar decenas de rebuilds por segundo.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

_HUD_QSS = (
    "QDialog { background:#11110f; border:1px solid #d2ad58; border-radius:12px; }"
    "QLabel#lc_title { color:#edcc7a; font-size:16px; font-weight:700; }"
    "QLabel#lc_row_label { color:#c9c2b2; font-size:12px; }"
    "QLabel#lc_value { color:#edcc7a; font-size:12px; font-weight:600; min-width:40px; }"
    "QLabel#lc_hint { color:#8a8474; font-size:11px; }"
    "QCheckBox { color:#c9c2b2; }"
    "QSlider::groove:horizontal { background:#1a1916; height:6px; border-radius:3px; }"
    "QSlider::handle:horizontal { background:#d2ad58; width:16px; margin:-6px 0; border-radius:8px; }"
    "QSlider::sub-page:horizontal { background:#6b5a2e; border-radius:3px; }"
    "QPushButton { background:#302a1d; border:1px solid #d2ad58; color:#edcc7a; "
    "padding:6px 16px; border-radius:6px; text-align:center; }"
    "QPushButton:hover { background:#3d3524; }"
)

# RME de fábrica: luz/sombra al 100% (radial puro) y sin oclusión.
_RME_DEFAULTS = {"light_percent": 100.0, "shadow_percent": 100.0, "respect_collisions": False}
# Debounce del drag de sliders: agrupa eventos de arrastre antes de
# reconstruir el overlay (que recorre un chunk bulk del área visible).
_SLIDER_DEBOUNCE_MS = 90


def _slider_row(label_text: str) -> tuple[QWidget, QSlider, QLabel]:
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    label = QLabel(label_text)
    label.setObjectName("lc_row_label")
    label.setFixedWidth(70)
    slider = QSlider(Qt.Horizontal)
    slider.setRange(0, 100)
    value_label = QLabel("100%")
    value_label.setObjectName("lc_value")
    value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    layout.addWidget(label)
    layout.addWidget(slider, 1)
    layout.addWidget(value_label)
    return row, slider, value_label


class LightControlDialog(QDialog):
    """HUD de "Light Control": profundidad de luz/sombra + colisiones."""

    def __init__(self, parent: QWidget | None, scene) -> None:
        super().__init__(parent)
        self._scene = scene
        self.setWindowTitle("Light Control")
        self.setWindowFlag(Qt.Tool, True)
        self.setStyleSheet(_HUD_QSS)
        self.setMinimumWidth(340)

        self._pending_timer = QTimer(self)
        self._pending_timer.setSingleShot(True)
        self._pending_timer.setInterval(_SLIDER_DEBOUNCE_MS)
        self._pending_timer.timeout.connect(self._apply_pending)
        self._pending_light: float | None = None
        self._pending_shadow: float | None = None

        outer = QVBoxLayout(self)
        title = QLabel("Light Control")
        title.setObjectName("lc_title")
        outer.addWidget(title)

        hint = QLabel(
            "Controla cuánto iluminan las luces del mapa y qué tan oscuro\n"
            "queda lo que no alcanzan. \"Respetar colisiones\" hace que\n"
            "paredes y objetos altos tapen la luz, como en el juego."
        )
        hint.setObjectName("lc_hint")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        light_row, self._light_slider, self._light_value = _slider_row("Luz")
        outer.addWidget(light_row)
        shadow_row, self._shadow_slider, self._shadow_value = _slider_row("Sombra")
        outer.addWidget(shadow_row)

        self._collisions_check = QCheckBox("Respetar colisiones (paredes bloquean la luz)")
        outer.addWidget(self._collisions_check)

        buttons = QHBoxLayout()
        self._reset_button = QPushButton("Valores RME")
        self._reset_button.setToolTip("Luz 100%, Sombra 100%, sin oclusión por colisiones")
        self._close_button = QPushButton("Cerrar")
        buttons.addWidget(self._reset_button)
        buttons.addStretch(1)
        buttons.addWidget(self._close_button)
        outer.addLayout(buttons)

        self._light_slider.valueChanged.connect(self._on_light_changed)
        self._shadow_slider.valueChanged.connect(self._on_shadow_changed)
        self._collisions_check.toggled.connect(self._on_collisions_toggled)
        self._reset_button.clicked.connect(self._reset_to_rme)
        self._close_button.clicked.connect(self.close)

        self._load_from_scene()

    def _load_from_scene(self) -> None:
        light = getattr(self._scene, "light_percent", lambda: 100.0)()
        shadow = getattr(self._scene, "shadow_percent", lambda: 100.0)()
        collisions = getattr(self._scene, "light_respect_collisions", lambda: False)()
        for slider, value_label, slider_widget, value in (
            (self._light_slider, self._light_value, self._light_slider, light),
            (self._shadow_slider, self._shadow_value, self._shadow_slider, shadow),
        ):
            slider_widget.blockSignals(True)
            slider_widget.setValue(round(value))
            value_label.setText(f"{round(value)}%")
            slider_widget.blockSignals(False)
        self._collisions_check.blockSignals(True)
        self._collisions_check.setChecked(bool(collisions))
        self._collisions_check.blockSignals(False)

    def _on_light_changed(self, value: int) -> None:
        self._light_value.setText(f"{value}%")
        self._pending_light = float(value)
        self._pending_timer.start()

    def _on_shadow_changed(self, value: int) -> None:
        self._shadow_value.setText(f"{value}%")
        self._pending_shadow = float(value)
        self._pending_timer.start()

    def _apply_pending(self) -> None:
        if self._pending_light is not None:
            setter = getattr(self._scene, "set_light_percent", None)
            if callable(setter):
                setter(self._pending_light)
            self._pending_light = None
        if self._pending_shadow is not None:
            setter = getattr(self._scene, "set_shadow_percent", None)
            if callable(setter):
                setter(self._pending_shadow)
            self._pending_shadow = None

    def _on_collisions_toggled(self, checked: bool) -> None:
        setter = getattr(self._scene, "set_light_respect_collisions", None)
        if callable(setter):
            setter(bool(checked))

    def _reset_to_rme(self) -> None:
        self._pending_timer.stop()
        self._pending_light = None
        self._pending_shadow = None
        self._light_slider.setValue(round(_RME_DEFAULTS["light_percent"]))
        self._shadow_slider.setValue(round(_RME_DEFAULTS["shadow_percent"]))
        self._collisions_check.setChecked(_RME_DEFAULTS["respect_collisions"])
        setter = getattr(self._scene, "set_light_percent", None)
        if callable(setter):
            setter(_RME_DEFAULTS["light_percent"])
        setter = getattr(self._scene, "set_shadow_percent", None)
        if callable(setter):
            setter(_RME_DEFAULTS["shadow_percent"])
        setter = getattr(self._scene, "set_light_respect_collisions", None)
        if callable(setter):
            setter(_RME_DEFAULTS["respect_collisions"])
