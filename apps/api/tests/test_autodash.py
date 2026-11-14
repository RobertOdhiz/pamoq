from pamoq import autodash, ingest

CSV = b"""Order ID,Order Date,Region,Product,Units,Revenue (USD),Returned
1,2025-01-03,North,Basic,2,38.0,no
2,2025-03-04,South,Pro,1,49.0,yes
3,2025-06-05,East,Basic,5,95.0,no
4,2025-09-05,North,Enterprise,1,199.0,no
"""


def plan():
    df = ingest.read_file("s.csv", CSV)
    cols = ingest.describe(df)
    typed, _ = ingest.apply_types(df, cols)
    profiles = autodash.profile(typed, cols)
    return {p.name: p for p in profiles}, autodash.plan_cards("t_x", "sales", profiles)


def test_classifies_columns():
    p, _ = plan()
    assert not p["order_id"].is_measure          # ID-like
    assert p["revenue_usd"].is_measure and p["units"].is_measure
    assert p["order_date"].is_date
    assert p["region"].is_category and p["returned"].is_category


def test_plans_kpis_trend_and_breakdowns():
    _, cards = plan()
    names = [c.name for c in cards]
    assert names[0] == "Rows"
    assert "Total Revenue (USD)" in names          # money column picked as primary measure
    trend = next(c for c in cards if c.display == "line")
    assert "date_trunc('week'" in trend.sql        # ~8 month span → weekly
    assert '"t_x"."sales"' in trend.sql
    breakdowns = [c for c in cards if c.display in ("row", "pie")]
    assert {c.name for c in breakdowns} >= {"Total Revenue (USD) by Region"}


def test_no_measures_falls_back_to_counts():
    df = ingest.read_file("s.csv", b"name,team\na,x\nb,y\nc,x\n")
    cols = ingest.describe(df)
    cards = autodash.plan_cards("t", "people", autodash.profile(df, cols))
    assert [c.name for c in cards] == ["Rows", "Rows by team"]


def test_layout_wraps_on_24_column_grid():
    cards = [autodash.CardSpec("a", "scalar", "", (12, 3))] * 3
    assert [(p["row"], p["col"]) for p in autodash.layout(cards)] == [(0, 0), (0, 12), (3, 0)]
