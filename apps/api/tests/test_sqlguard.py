import pytest

from pamoq.sqlguard import MAX_ROWS, UnsafeSQL, check

TABLES = {"sales", "customers"}


def ok(sql: str) -> str:
    return check(sql, schema="t_abc", allowed_tables=TABLES).sql


@pytest.mark.parametrize("sql", [
    "SELECT region, SUM(revenue) FROM sales GROUP BY 1 ORDER BY 2 DESC",
    "select * from t_abc.sales;",
    ("WITH monthly AS (SELECT date_trunc('month', order_date) m, SUM(revenue) r FROM sales "
     "GROUP BY 1) SELECT * FROM monthly"),
    "SELECT s.region, COUNT(*) FROM sales s JOIN customers c ON c.id = s.customer_id GROUP BY 1",
    "SELECT region FROM sales UNION SELECT region FROM customers",
    "SELECT * FROM sales WHERE region IN (SELECT region FROM customers)",
])
def test_allows_reads(sql):
    out = ok(sql)
    assert out.endswith(f"LIMIT {MAX_ROWS}") and out.startswith("SELECT * FROM (")


@pytest.mark.parametrize("sql,why", [
    ("DELETE FROM sales", "Only SELECT"),
    ("DROP TABLE sales", "Only SELECT"),
    ("UPDATE sales SET revenue = 0", "Only SELECT"),
    ("INSERT INTO sales VALUES (1)", "Only SELECT"),
    ("SELECT 1; DROP TABLE sales", "exactly one"),
    ("SELECT * FROM t_other.sales", "Only the tables listed"),
    ("SELECT * FROM pg_catalog.pg_user", "Only the tables listed"),
    ("SELECT * FROM information_schema.tables", "Only the tables listed"),
    ("SELECT * FROM orders", "no table called orders"),
    ("SELECT pg_sleep(100)", "pg_sleep"),
    ("SELECT pg_read_file('/etc/passwd')", "pg_read_file"),
    ("SELECT set_config('role', 'postgres', false)", "set_config"),
    ("SELECT * INTO copy FROM sales", "INTO"),
    ("WITH x AS (DELETE FROM sales RETURNING *) SELECT * FROM x", "Only SELECT"),
    ("", "empty"),
    ("SELEC * FRM sales", "not valid|Only SELECT"),
])
def test_blocks_unsafe(sql, why):
    with pytest.raises(UnsafeSQL, match=why):
        ok(sql)


def test_fit_chart_corrections():
    from pamoq.ask import Result, fit_chart
    one_winner = Result(columns=["region", "rev"], types=["text", "number"], rows=[["West", 1.0]])
    assert fit_chart("bar", one_winner) == "number"
    no_dates = Result(columns=["region", "rev"], types=["text", "number"], rows=[["a", 1], ["b", 2]])
    assert fit_chart("line", no_dates) == "bar"
    many = Result(columns=["p", "v"], types=["text", "number"], rows=[[str(i), i] for i in range(12)])
    assert fit_chart("pie", many) == "bar"
    records = Result(columns=["name", "email"], types=["text", "text"], rows=[["a", "b"]])
    assert fit_chart("bar", records) == "table"


@pytest.mark.parametrize("sql,question,flagged", [
    ("SELECT region FROM sales WHERE returned = 'no' GROUP BY 1",
     "Which region had the highest revenue?", ["returned = 'no'"]),
    ("SELECT SUM(units) FROM sales WHERE region = 'South'", "Units sold in the South?", []),
    ("SELECT COUNT(*) FROM sales WHERE returned = 'yes'", "How many orders were returned?", []),
    ("SELECT SUM(r) FROM sales WHERE product IN ('Pro', 'Basic')", "Revenue from Pro and Basic", []),
    ("SELECT SUM(r) FROM sales WHERE order_date >= '2025-03-01'", "Revenue in March", []),
])
def test_unrequested_filters(sql, question, flagged):
    from pamoq.sqlguard import unrequested_filters
    assert unrequested_filters(sql, question) == flagged


def test_descending_sorts_put_empty_values_last():
    out = ok("SELECT region, SUM(revenue) AS t FROM sales GROUP BY 1 ORDER BY t DESC LIMIT 1")
    assert "DESC NULLS LAST" in out


def test_round_on_floats_is_cast_to_numeric():
    from pamoq import sqlguard as g
    out = g.check("SELECT ROUND(SUM(revenue), 2) AS r FROM sales", schema="t_x", allowed_tables={"sales"})
    assert "ROUND(CAST(SUM(revenue) AS DECIMAL), 2)" in out.sql
