from pamoq import autodash, ingest

CSV = b"""Order ID,Order Date,Region,Product,Units,Revenue (USD),Returned
1,2025-01-03,North,Basic,2,38.0,no
2,2025-03-04,South,Pro,1,49.0,yes
3,2025-06-05,East,Basic,5,95.0,no
4,2025-09-05,North,Enterprise,1,199.0,no
"""


def typed_from_csv(data: bytes):
    """The real upload path: read → clean (all fixes accepted) → typed table."""
    from pamoq import cleaning
    raw = ingest.read_file("s.csv", data)
    choices = [cleaning.ColumnChoice(True, c["label"], c["type"], True)
               for c in cleaning.preview(raw)["columns"]]
    df, cols = cleaning.prepare(raw, choices, False)
    typed, _ = ingest.apply_types(df, cols)
    return typed, cols


def plan():
    typed, cols = typed_from_csv(CSV)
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


def test_ratings_and_percentages_are_averaged_not_summed():
    df = ingest.read_file("p.csv", b"title,category,price,rating,discount_percentage\n"
                          b"a,shoes,10,4.5,10\nb,shoes,20,3.5,5\nc,bags,30,5.0,0\nd,bags,40,4.0,15\n")
    cols = ingest.describe(df)
    profiles = autodash.profile(df, cols)
    names = [c.name for c in autodash.plan_cards("t", "products", profiles)]
    assert "Total price" in names and "Average rating" in names
    assert "Total rating" not in names and "Total discount_percentage" not in names


def test_suggestions_use_categories_not_unique_text():
    from pamoq.routes.questions import suggest
    df = ingest.read_file("p.csv", b"title,category,price,rating\n"
                          b"a,shoes,10,4.5\nb,shoes,20,3.5\nc,bags,30,5.0\nd,bags,40,4.0\n")
    out = suggest(autodash.profile(df, ingest.describe(df)))
    assert out[0] == "What is the total price?"
    assert "Which category has the highest total price?" in out
    assert not any("title" in q for q in out)


def test_suggestions_prefer_real_groupings_and_pluralise():
    from pamoq.routes.questions import suggest
    rows = b"".join(f"r{i % 3},{['yes', 'no'][i % 2]},policy {i % 4},{i * 10}\n".encode() for i in range(12))
    df = ingest.read_file("s.csv", b"region,returned,return policy,revenue\n" + rows)
    cols = ingest.describe(df)
    typed, _ = ingest.apply_types(df, cols)
    out = suggest(autodash.profile(typed, cols))
    assert "Which region has the highest total revenue?" in out
    assert "Top 5 return policies by revenue" in out
