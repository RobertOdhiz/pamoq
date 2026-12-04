from pamoq.compare import CompareIn, build

DS = {
    "a": {"id": "a", "name": "Shop", "table_name": "shop", "columns": [
        {"name": "amount", "label": "Amount", "type": "integer"}, {"name": "date", "label": "Date", "type": "date"},
        {"name": "units", "label": "Units", "type": "integer"}, {"name": "branch", "label": "Branch", "type": "text"}]},
    "b": {"id": "b", "name": "Branches", "table_name": "branches", "columns": [
        {"name": "amount", "label": "Amount", "type": "integer"}, {"name": "day", "label": "Day", "type": "date"},
        {"name": "units", "label": "Units", "type": "integer"}, {"name": "branch", "label": "Branch", "type": "text"}]},
}


def test_same_measure_by_month_keeps_values():
    b = build(CompareIn(by="month", items=[{"dataset_id": "a", "measure": "amount", "date_column": "date"},
                                          {"dataset_id": "b", "measure": "amount", "date_column": "day"}]), DS, "t_x")
    assert not b.relative and "share_pct" not in b.sql and b.chart == "line" and "UNION ALL" in b.sql


def test_different_measures_become_shares():
    b = build(CompareIn(by="month", items=[{"dataset_id": "a", "measure": "amount", "date_column": "date"},
                                          {"dataset_id": "b", "measure": "units", "date_column": "day"}]), DS, "t_x")
    assert b.relative and "PARTITION BY dataset" in b.sql and "(%)" in b.title


def test_totals_in_different_units_are_a_table():
    b = build(CompareIn(by="total", items=[{"dataset_id": "a", "measure": "amount"},
                                          {"dataset_id": "b", "measure": "units"}]), DS, "t_x")
    assert b.chart == "table" and "measure" in b.sql


def test_names_are_quoted_safely():
    ds = {**DS, "a": {**DS["a"], "name": "Bob's shop"}}
    b = build(CompareIn(by="total", items=[{"dataset_id": "a", "agg": "count"}, {"dataset_id": "b", "agg": "count"}]),
              ds, "t_x")
    assert "'Bob''s shop'" in b.sql


def test_two_money_columns_share_a_scale():
    ds = {**DS, "b": {**DS["b"], "columns": DS["b"]["columns"] + [{"name": "sales_kes", "label": "Sales (KES)", "type": "integer"}]}}
    b = build(CompareIn(by="month", items=[{"dataset_id": "a", "measure": "amount", "date_column": "date"},
                                          {"dataset_id": "b", "measure": "sales_kes", "date_column": "day"}]), ds, "t_x")
    assert not b.relative


def test_different_currencies_dont_share_a_scale():
    ds = {"a": {**DS["a"], "columns": DS["a"]["columns"] + [{"name": "revenue_usd", "label": "Revenue (USD)", "type": "decimal"}]},
          "b": {**DS["b"], "columns": DS["b"]["columns"] + [{"name": "sales_kes", "label": "Sales (KES)", "type": "integer"}]}}
    b = build(CompareIn(by="month", items=[{"dataset_id": "a", "measure": "revenue_usd", "date_column": "date"},
                                          {"dataset_id": "b", "measure": "sales_kes", "date_column": "day"}]), ds, "t_x")
    assert b.relative
