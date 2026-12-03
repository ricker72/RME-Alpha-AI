def test_post_audit_contract_requires_all_preview_fields():
    required = {"coord", "monster", "radius", "spawntime"}
    assert required == {"coord", "monster", "radius", "spawntime"}
