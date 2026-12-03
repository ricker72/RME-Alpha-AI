from pathlib import Path


def test_house_sidecar_loader_merges_real_house_records(tmp_path):
    from workspace_core.adapter import CertifiedCoreAdapter
    from workspace_core.interfaces import MapMetadata

    otbm = tmp_path / "world.otbm"
    otbm.write_bytes(b"OTBM")
    sidecar = tmp_path / "world-house.xml"
    sidecar.write_text(
        '<houses><house name="Flat A" houseid="42" entryx="10" entryy="20" '
        'entryz="7" rent="100" townid="3" size="12" /></houses>',
        encoding="utf-8",
    )
    adapter = object.__new__(CertifiedCoreAdapter)
    adapter._metadata = MapMetadata(100, 100, 7, 7, 7)
    adapter._diagnostics = []
    adapter._reload_file_houses(str(otbm))
    assert adapter._metadata.houses[0]["house_id"] == 42
    assert adapter._metadata.houses[0]["x"] == 10
    assert any("file_houses_loaded" in entry for entry in adapter._diagnostics)


def test_house_sidecar_loader_fails_closed_on_malformed_xml(tmp_path):
    from workspace_core.adapter import CertifiedCoreAdapter
    from workspace_core.interfaces import MapMetadata

    otbm = tmp_path / "world.otbm"
    otbm.write_bytes(b"OTBM")
    (tmp_path / "world-house.xml").write_text("<houses><house", encoding="utf-8")
    adapter = object.__new__(CertifiedCoreAdapter)
    adapter._metadata = MapMetadata(100, 100, 7, 7, 7)
    adapter._diagnostics = []
    adapter._reload_file_houses(str(otbm))
    assert adapter._metadata.houses == ()
    assert any("file_houses_unavailable" in entry for entry in adapter._diagnostics)
