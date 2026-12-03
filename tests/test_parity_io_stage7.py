"""Paridad IO etapa 7 — headers OTBM/OTMM + minimap honestos."""
from __future__ import annotations

import pytest

from workspace_core.editor.iomap_otbm import OtbmRootHeader
from workspace_core.editor.iomap_otmm import OtmmHeader, is_otmm_file
from workspace_core.editor.iominimap import MinimapExport, describe as minimap_describe


def test_otbm_header_roundtrip():
    header = OtbmRootHeader(1, 2048, 2048, 1, 1)
    raw = header.encode()
    assert len(raw) == 16
    decoded = OtbmRootHeader.decode(raw)
    assert decoded == header
    assert decoded.validate() == (True, "ok")


def test_otbm_header_rechaza_corrupto_y_rango():
    with pytest.raises(ValueError):
        OtbmRootHeader.decode(b"\x00\x01")
    bad_version = OtbmRootHeader(0, 100, 100, 1, 1)
    assert bad_version.validate()[0] is False
    bad_dims = OtbmRootHeader(1, 5000, 100, 1, 1)
    assert bad_dims.validate()[0] is False


def test_otmm_detector_y_header():
    assert is_otmm_file("map.otmm") is True
    assert is_otmm_file("map.otbm") is False
    assert OtmmHeader(b"OTMM", 1).is_supported() is True
    assert OtmmHeader(b"XXXX", 1).is_supported() is False


def test_minimap_export_honesto():
    export = MinimapExport(scale=2)
    described = export.describe()
    assert described["format"] == "png"
    assert "iominimap" in minimap_describe()["upstream"]
