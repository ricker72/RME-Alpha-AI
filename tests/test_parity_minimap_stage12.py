"""Paridad minimap etapa 12 — export PNG real via QImage."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QImage

from workspace_core.editor.iominimap import (
    PNG_SIGNATURE, export_png, save_png,
)


def test_export_png_firma_y_dimensiones():
    pixels = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (0, 0, 0)]
    raw = export_png(2, 2, pixels)
    assert raw[:8] == PNG_SIGNATURE
    image = QImage()
    assert image.loadFromData(raw, "PNG") is True
    assert (image.width(), image.height()) == (2, 2)
    assert image.pixelColor(0, 0).red() == 255
    assert image.pixelColor(1, 0).green() == 255


def test_export_png_rechaza_dimensiones():
    with pytest.raises(ValueError):
        export_png(0, 2, [])
    with pytest.raises(ValueError):
        export_png(2, 2, [(0, 0, 0)])


def test_save_png_escribe_archivo(tmp_path):
    target = save_png(tmp_path / "mini.png", 1, 1, [(1, 2, 3)])
    assert target.is_file()
    assert target.read_bytes()[:8] == PNG_SIGNATURE
