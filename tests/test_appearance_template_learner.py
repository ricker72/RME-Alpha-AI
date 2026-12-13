from types import SimpleNamespace

from workspace_core.editor.appearance_template_learner import learn_appearance_templates


class _Provider:
    def all(self, category):
        assert category == 1
        return (
            SimpleNamespace(
                appearance_id=100, category=1, width=1, height=1, layers=1,
                pattern_x=1, pattern_y=1, pattern_z=1, animation_frames=1,
                sprite_ids=(500,), flags={"full_ground": True, "automap": True},
            ),
            SimpleNamespace(
                appearance_id=200, category=1, width=2, height=1, layers=1,
                pattern_x=1, pattern_y=1, pattern_z=1, animation_frames=1,
                sprite_ids=(600,), flags={"block_solid": True, "light": True},
            ),
        )


def test_templates_are_backed_by_appearance_records_and_flags():
    templates = learn_appearance_templates(_Provider())

    assert [item.appearance_id for item in templates] == [100, 200]
    assert templates[0].role == "ground"
    assert "border" in templates[0].satellites
    assert templates[1].role == "structure"
    assert "light" in templates[1].satellites
    assert templates[1].sprite_ids == (600,)
