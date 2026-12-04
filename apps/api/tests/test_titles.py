from pamoq.titles import acceptable, describe, rule_subtitle

SUM = {"chart": "bar", "agg": "sum", "measure": "Sales (KES)", "dimension": "Branch", "top": 12, "other": True}
COUNT = {"chart": "bar", "agg": "count", "measure": None, "dimension": "Branch"}


def test_good_titles_pass():
    assert acceptable("Sales by branch", "Total sales (KES) per branch, top 12", SUM)
    assert acceptable("Orders by branch", "Number of orders per branch", COUNT)


def test_numbers_go_stale():
    assert not acceptable("KES 43m in sales", "", SUM)
    assert acceptable("Sales in 2025 by branch", "", SUM)        # a year is fine


def test_count_cant_promise_money():
    assert not acceptable("Total sales by branch", "", COUNT)


def test_total_cant_claim_to_be_a_count():
    assert not acceptable("Number of sales by branch", "", SUM)


def test_long_titles_rejected():
    assert not acceptable("A very long title that goes on and on about sales per branch and more", "", SUM)


def test_describe_and_fallback_subtitle():
    assert "total Sales (KES)" in describe(SUM) and "grouped by Branch" in describe(SUM)
    assert rule_subtitle(SUM) == "Total Sales (KES) per branch, top 12 (the rest grouped as Other)"
    assert rule_subtitle({**COUNT, "other": False}) == "Number of records per branch"


def test_top_n_is_a_fixed_fact_not_stale_data():
    assert acceptable("Top 12 branches by sales", "", SUM)
    assert not acceptable("Top 5 branches by sales", "", SUM)


def test_rule_titles_match_what_is_computed():
    from pamoq.titles import rule_title
    assert rule_title(COUNT) == "Records by Branch"
    assert rule_title(SUM) == "Total Sales (KES) by Branch"
    assert rule_title({"chart": "line", "agg": "sum", "measure": "Sales", "dimension": "Date"}) == "Total Sales over time"


def test_top_n_only_when_the_rest_is_other():
    few = {**SUM, "other": False}
    assert not acceptable("Top 12 branches by sales", "", few)
    assert acceptable("Sales by branch", "", few)


def test_invented_periods_rejected():
    from pamoq.titles import subtitle_ok
    assert not subtitle_ok("Sum of all sales for the year", {"chart": "number", "agg": "sum", "measure": "Sales"})
    assert not subtitle_ok("Total units sold over the one-month period", {"agg": "sum", "measure": "Units", "grain": "month"})
    assert subtitle_ok("Total sales per month", {"chart": "line", "agg": "sum", "measure": "Sales", "grain": "month"})


def test_count_titles_cant_name_a_measure():
    assert not acceptable("Top product quantities sold", "", COUNT)
    assert acceptable("Most ordered products", "", COUNT)


def test_totals_must_name_what_they_total():
    units = {"chart": "bar", "agg": "sum", "measure": "Quantity", "dimension": "Product"}
    assert not acceptable("Top products", "", units)
    assert acceptable("Quantity by product", "", units)
    assert acceptable("Top selling products", "", {**units, "measure": "Amount"})


def test_names_shifted_to_the_wrong_chart_are_caught():
    from pamoq.titles import matches_chart
    line = {"chart": "line", "agg": "sum", "measure": "Sales (KES)", "dimension": "Date", "grain": "month"}
    by_branch = {"chart": "bar", "agg": "sum", "measure": "Units Sold", "dimension": "Branch"}
    by_method = {"chart": "bar", "agg": "sum", "measure": "Sales (KES)", "dimension": "Payment method"}
    batch = [line, by_branch, by_method]
    others = lambda f: [x for x in batch if x is not f]
    assert not matches_chart("Units sold by branch", line, others(line))
    assert matches_chart("Sales over time", line, others(line))
    assert not matches_chart("Total KES by method", by_branch, others(by_branch))
    assert matches_chart("Units sold by branch", by_branch, others(by_branch))
    assert not matches_chart("Top selling items", by_method, others(by_method))   # bars must name their grouping


def test_subtitles_that_repeat_the_title_are_dropped():
    from pamoq.titles import _unless_redundant
    assert _unless_redundant("Total Order Amount", "total Order Amount") == ""
    assert _unless_redundant("Number of records", "Number of rows") == ""
    assert _unless_redundant("Sales by branch", "Total sales (KES) per branch, top 12") != ""
