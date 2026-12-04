import pytest

from pamoq import sqlguard
from pamoq.links import ColumnValues, compare

ALLOWED = {sqlguard.JoinKey({("orders", "order_no"), ("deliveries", "order_id")})}


def cv(name, values, role="identifier", filled=None):
    vals = {v.lower() for v in values}
    import re
    return ColumnValues("ds-" + name, name, name, "c", "C", role, filled or len(values), vals,
                        {d for d in (re.sub(r"\D", "", v).lstrip("0") for v in vals) if len(d) >= 3})


def test_key_link_from_matching_ids():
    a = cv("orders", [f"ADLZ{i}" for i in range(100, 200)])
    b = cv("deliveries", [f"ADLZ{i}" for i in range(120, 180)], filled=200)
    c = compare(a, b)
    assert c and c.kind == "key" and c.normalise == "text" and c.matched == 60


def test_digits_only_match_for_prefixed_codes():
    a = cv("orders", [f"ADLZ{i}" for i in range(1000, 1100)])
    b = cv("api", [str(i) for i in range(1000, 1050)])
    c = compare(a, b)
    assert c and c.kind == "key" and c.normalise == "digits"


def test_shared_grouping_between_branch_columns():
    a = cv("sheet_a", ["Nairobi", "Mombasa", "Kisumu"] * 50, role="category")
    a.filled = 150
    b = cv("sheet_b", ["nairobi", "Mombasa", "Eldoret"] * 20, role="category")
    b.filled = 60
    c = compare(a, b)
    assert c and c.kind == "shared"


def test_unrelated_columns_dont_link():
    assert compare(cv("a", [f"X{i}" for i in range(50)]), cv("b", [f"Y{i}" for i in range(50)])) is None


def test_join_on_confirmed_link_passes():
    sqlguard.check_joins(
        "SELECT o.status, COUNT(*) FROM orders o JOIN deliveries d "
        "ON lower(btrim(o.order_no::text)) = lower(btrim(d.order_id::text)) GROUP BY 1", ALLOWED)


def test_join_on_unconfirmed_columns_is_blocked():
    with pytest.raises(sqlguard.UnsafeSQL):
        sqlguard.check_joins("SELECT * FROM orders o JOIN deliveries d ON o.phone = d.phone", ALLOWED)


def test_join_without_condition_is_blocked():
    with pytest.raises(sqlguard.UnsafeSQL):
        sqlguard.check_joins("SELECT * FROM orders o CROSS JOIN deliveries d", ALLOWED)


def test_joining_aggregates_is_allowed():
    sqlguard.check_joins(
        "WITH a AS (SELECT date_trunc('month', d) AS m, SUM(x) AS v FROM orders GROUP BY 1), "
        "b AS (SELECT date_trunc('month', d) AS m, SUM(y) AS v FROM deliveries GROUP BY 1) "
        "SELECT a.m, a.v, b.v FROM a FULL JOIN b ON a.m = b.m", set())


def test_raw_cte_join_is_blocked():
    with pytest.raises(sqlguard.UnsafeSQL):
        sqlguard.check_joins(
            "WITH a AS (SELECT * FROM orders) SELECT * FROM a JOIN deliveries d ON a.phone = d.phone", set())


def test_counting_numbers_dont_link_unless_names_agree():
    a = cv("sales", [str(i) for i in range(1, 601)])
    b = cv("catalog", [str(i) for i in range(1, 195)])
    a.label, a.column, b.label, b.column = "Order ID", "order_id", "id", "id"
    assert compare(a, b) is None
    b.label, b.column = "Order ID", "order_id"
    assert compare(a, b).kind == "key"


def test_digits_never_match_counting_numbers():
    a = cv("sheet", [f"ADLZ{i:03d}" for i in range(1, 300)])
    b = cv("sales", [str(i) for i in range(1, 601)])
    assert compare(a, b) is None


def test_yes_no_columns_dont_link():
    assert compare(cv("a", ["yes", "no"] * 10, role="category"), cv("b", ["yes", "no"] * 5, role="category")) is None


def test_bare_id_links_to_a_named_key():
    users = cv("users", [str(i) for i in range(1, 31)])
    users.label, users.column, users.dataset_name = "id", "id", "Shop · /users"
    carts = cv("carts", [str(i) for i in range(1, 31)], filled=90)
    carts.label, carts.column, carts.dataset_name = "user id", "user_id", "Shop · /carts"
    c = compare(users, carts)
    assert c and c.kind == "key"


def test_bare_ids_from_the_same_api_dont_link():
    a = cv("users", [str(i) for i in range(1, 31)])
    a.label, a.column, a.dataset_name = "id", "id", "Shop · /users"
    b = cv("carts", [str(i) for i in range(1, 31)])
    b.label, b.column, b.dataset_name = "id", "id", "Shop · /carts"
    assert compare(a, b) is None


def test_child_route_ids_dont_link_to_parent_ids():
    users = cv("users", [str(i) for i in range(1, 31)])
    users.label, users.column, users.dataset_name = "id", "id", "Shop · /users"
    child = cv("child", [str(i) for i in range(1, 31)])
    child.label, child.column, child.dataset_name = "id", "id", "Shop · /users/{id}/carts"
    assert compare(users, child) is None
