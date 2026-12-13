from types import SimpleNamespace

from workspace_core.editor.ai_visual_proposal import AIVisualProposalEngine
from workspace_core.interfaces import AiProposal, CoreOperationResult, TileCoord, TileStack


class _AssetProvider:
    def has(self, item_id, category=1):
        return int(item_id) == 100

    def sprite_ref_for_tile_id(self, item_id):
        return {"appearance_id": int(item_id)} if int(item_id) == 100 else None


class _Engine:
    asset_provider = _AssetProvider()

    def validate_selection(self, coords):
        return CoreOperationResult(True, "ok")


class _Map:
    def get_tile_stack(self, x, y, z):
        return TileStack(TileCoord(x, y, z))


def test_ai_diff_reports_counts_and_rejects_unknown_active_pack_ids():
    service = AIVisualProposalEngine(_Engine(), _Map())
    proposal = AiProposal(
        "p1",
        "test",
        {"changes": [{"x": 1, "y": 2, "z": 7, "ground_id": 999}]},
    )

    result = service.preview(proposal)

    assert not result.ok
    assert result.blocker == "RME-AI-DIFF-VALIDATION"
    assert service.last_visual_report["planned_tiles"] == 1
    assert service.last_visual_report["materialized_tiles"] == 1
    assert "absent from active appearances.dat" in service.last_visual_report["diagnostics"][0]


def test_ai_diff_accepts_only_renderable_active_pack_ground():
    service = AIVisualProposalEngine(_Engine(), _Map())
    proposal = AiProposal(
        "p2",
        "test",
        {"changes": [{"x": 1, "y": 2, "z": 7, "ground_id": 100}]},
    )

    result = service.preview(proposal)

    assert result.ok
    assert service.last_visual_report == {
        "proposal_id": "p2",
        "planned_tiles": 1,
        "materialized_tiles": 1,
        "valid_tiles": 1,
        "bounds": (1, 2, 2, 3),
        "diagnostics": (),
    }
