from pamoq.layout import apply, card_id


def test_ids_are_stable_per_query():
    assert card_id("SELECT 1") == card_id("SELECT 1") != card_id("SELECT 2")


def test_layout_orders_hides_and_overrides():
    cards = [{"id": "a", "chart": "bar", "width": "half"}, {"id": "b", "chart": "line", "width": "full"},
             {"id": "c", "chart": "number", "width": "quarter", "view": {"chart": "table"}}]
    out = apply(cards, {"order": ["b", "a"], "cards": {"a": {"hidden": True, "chart": "pie", "x": "region"},
                                                       "b": {"width": "half"}}})
    assert [c["id"] for c in out] == ["b", "a", "c"]          # unknown ids keep pamoq's order, at the end
    assert out[1]["hidden"] and out[1]["chart"] == "pie" and out[1]["x"] == "region"
    assert out[0]["width"] == "half" and out[2]["chart"] == "table"   # a saved answer view applies too


def test_no_layout_changes_nothing():
    cards = [{"id": "a", "chart": "bar", "width": "half"}]
    assert apply(cards, None)[0] == {**cards[0], "title": None, "custom_title": None, "x": None, "y": None, "hidden": False}
