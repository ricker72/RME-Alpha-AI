import json

from workspace_core.client_asset_decoder import inventory_client_assets


def test_inventory_covers_client_asset_families(tmp_path):
    (tmp_path / "catalog-content.json").write_text(json.dumps({}), encoding="utf-8")
    for name in ("appearances-a.dat", "staticmapdata-a.dat", "map-a.dat", "satellite-a.bmp.lzma"):
        (tmp_path / name).write_bytes(name.encode())
    result = inventory_client_assets(tmp_path)
    assert result["status"] == "PASS"
    assert len(result["appearances"]) == 1
    assert len(result["staticmapdata"]) == 1
    assert len(result["mapdata"]) == 1
    assert result["compressed_bitmaps"]["count"] == 1
