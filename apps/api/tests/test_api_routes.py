import pytest

from pamoq.connectors import ConnectorError, parse_routes


def test_routes_parse_with_children():
    r = parse_routes("/orders\ncustomers\n/orders/{id}/items\n# a comment\n")
    assert [x.slug for x in r] == ["orders", "customers", "orders_items"]
    assert (r[2].parent, r[2].key) == ("/orders", "id")


@pytest.mark.parametrize("text", ["", "/a/{id}/b", "https://evil.example/x", "/../etc", "/a\n/a",
                                  "/a/{x}/b/{y}"])
def test_bad_routes_are_rejected(text):
    with pytest.raises(ConnectorError):
        parse_routes(text)
