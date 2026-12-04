from pamoq.planner import (
    ChartPlan,
    ColumnPlan,
    DatasetPlan,
    analysis_record,
    charts_to_cards,
    resolver,
)


def col(name, header, type_, filled=100, distinct=10, rows=1000, avg_len=10, top=None):
    return {"name": name, "header": header, "type": type_, "rows": rows, "filled_pct": filled,
            "distinct": distinct, "min": None, "max": None, "avg_text_length": avg_len,
            "top_values": top or [("x", 5)]}


PROFILE = {"rows": 1000, "columns": [
    col("column", "column", "text", filled=74, distinct=60),
    col("order_no", "order no", "text", distinct=990),
    col("amount", "amount", "integer", distinct=6),
    col("clients_name", "clients name", "text", distinct=950, avg_len=14),
    col("address", "address", "text", distinct=900, avg_len=35),
    col("phone", "phone", "decimal", distinct=980),
    col("city", "city", "text", distinct=395),
    col("product_name", "product name", "text", distinct=7),
    col("status", "status", "text", distinct=15),
    col("delivery_date", "delivery date", "date", distinct=105),
    col("special_instruction", "special instruction", "text", distinct=700, avg_len=180),
    col("cc_agent", "cc agent", "text", filled=1, distinct=4),
    col("whatsapp_message", "whatsapp message", "text", distinct=2,
        top=[("Send Whatsapp Message", 900), ("#REF! (Reference does not exist.)", 1)]),
]}

# What qwen2.5-coder:7b actually returned for the sheet: display names, "measure": "count", gaps
SMALL_MODEL_PLAN = DatasetPlan(summary="Orders and deliveries", columns=[
    ColumnPlan(name="Order Number", display_name="Order #", role="identifier", relevance="core", reason="IDs"),
    ColumnPlan(name="Amount", display_name="Sales", role="measure", relevance="core", reason="Order value"),
    ColumnPlan(name="Address", display_name="City", role="category", relevance="supporting", reason="Where"),
    ColumnPlan(name="Status", display_name="Order Status", role="category", relevance="core", reason="Progress"),
    ColumnPlan(name="Product Name", display_name="Product", role="category", relevance="supporting", reason="Item"),
    ColumnPlan(name="WhatsApp Message", display_name="Channel", role="free_text", relevance="supporting", reason="?"),
    ColumnPlan(name="phone", display_name="Phone", role="measure", relevance="supporting", reason="wrong on purpose"),
], charts=[
    ChartPlan(title="Total Sales Over Time", chart="line", measure="amount", aggregation="sum", dimension="delivery_date"),
    ChartPlan(title="Number of Orders by Status", chart="bar", measure="count", aggregation="sum", dimension="status"),
    ChartPlan(title="Sales by Address", chart="bar", measure="amount", aggregation="sum", dimension="Address"),
    ChartPlan(title="Total phone", chart="number", measure="phone", aggregation="sum"),
    ChartPlan(title="By WhatsApp", chart="bar", aggregation="count", dimension="whatsapp_message"),
])


def test_resolver_maps_display_names_to_columns():
    r = resolver(PROFILE)
    assert r("Order Number") == "order_no" and r("Product Name") == "product_name"
    assert r("Amount") == "amount" and r("Product") == "product_name" and r("nonsense") is None


def test_facts_override_the_model():
    rec = {c["name"]: c for c in analysis_record(SMALL_MODEL_PLAN, PROFILE, "ai")["columns"]}
    assert rec["phone"]["role"] == "contact"                  # never a measure
    assert rec["address"]["role"] != "category"               # one value per row: not a grouping
    assert rec["whatsapp_message"]["relevance"] == "ignore"   # button text + #REF!
    assert rec["cc_agent"]["relevance"] == "ignore"           # 1% filled
    assert rec["product_name"]["display_name"] == "Product"


def test_cards_are_safe_useful_and_cover_important_columns():
    names = [c.name for c in charts_to_cards(SMALL_MODEL_PLAN, PROFILE, "t", "sheet")]
    assert "Total Sales Over Time" in names and "Number of Orders by Status" in names
    assert "Total phone" not in names and "Sales by Address" not in names and "By WhatsApp" not in names
    # Product was marked supporting but had no chart: pamoq adds it
    assert any("Product" in n for n in names)


def test_rules_fallback_uses_the_same_facts():
    names = [c.name for c in charts_to_cards(DatasetPlan(summary="", columns=[], charts=[]), PROFILE, "t", "s")]
    assert not any("phone" in n.lower() or "whatsapp" in n.lower() or "cc agent" in n.lower() for n in names)
    assert any("status" in n.lower() for n in names)


def test_missing_measure_is_skipped_not_counted():
    from pamoq.planner import COUNT_WORDS
    assert COUNT_WORDS.fullmatch("number of orders")
    assert COUNT_WORDS.fullmatch("count")
    assert not COUNT_WORDS.fullmatch("revenue")


def test_card_record_maps_display_and_width():
    from pamoq.autodash import CardSpec
    from pamoq.routes.datasets import card_record
    assert card_record(CardSpec("Rows", "scalar", "SELECT 1", (6, 3)))["chart"] == "number"
    r = card_record(CardSpec("By region", "row", "SELECT 1", (12, 6)))
    assert (r["chart"], r["width"]) == ("bar", "half")
    assert card_record(CardSpec("Trend", "line", "SELECT 1", (24, 6)))["width"] == "full"


def test_title_wins_over_count_for_amounts():
    from pamoq.planner import COUNTISH_TITLE
    assert not COUNTISH_TITLE.search("total sales per branch")
    assert COUNTISH_TITLE.search("number of orders by branch")
    assert COUNTISH_TITLE.search("payment method distribution")


def test_yes_no_columns_can_be_profiled():
    from psycopg import sql

    from pamoq.planner import orderable
    col = sql.Identifier("paid")
    assert orderable(col, "boolean").as_string(None) == '"paid"::text'
    assert orderable(col, "integer") is col
