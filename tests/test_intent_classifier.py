def test_intent_classifier_records_single_category():
    from workspace_core.intent_classifier import classify_intent

    result = classify_intent({"objective": "create a grass terrain"})
    assert result["status"] == "PASS"
    assert result["category"] == "terrain"


def test_intent_classifier_blocks_ambiguous_intent():
    from workspace_core.intent_classifier import classify_intent

    result = classify_intent({"objective": "make something"})
    assert result["status"] == "BLOCKED"
    assert result["category"] == "ambiguous"
