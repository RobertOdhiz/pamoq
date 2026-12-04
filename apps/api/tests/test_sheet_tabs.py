from pamoq.sheet_tabs import TAB_COLUMN, assess, assess_all, combine, plan

ORDERS = [["Date", "Branch", "Amount"], ["1/1/2025", "Nairobi", "1200"], ["2/1/2025", "Mombasa", "800"],
          ["3/1/2025", "Kisumu", "450"], ["4/1/2025", "Nairobi", "300"]]


def tab(gid, title, rows, hidden=False):
    return {"gid": gid, "title": title, "hidden": hidden, "rows": rows}


def test_real_table_is_relevant_and_title_rows_are_skipped():
    i = assess(0, "Jan", False, [["Sales report January"], []] + ORDERS)
    assert i.relevant and i.header == ["Date", "Branch", "Amount"] and i.data_rows == 4 and i.header_row == 2


def test_empty_notes_lists_and_tiny_tabs_are_left_out():
    assert assess(1, "Blank", False, []).reason == "Empty"
    assert not assess(2, "Branches", False, [["Branch"], ["Nairobi"], ["Mombasa"], ["Kisumu"]]).relevant
    step = ("Fill in every order on the Jan tab before the 5th, then send the "
            "totals to finance with the receipts attached please.")
    notes = [["How to use", "Details"]] + [["Step", step]] * 4
    assert "notes" in assess(3, "Guide", False, notes).reason
    assert "Only 1 row" in assess(4, "Totals", False, ORDERS[:2]).reason
    assert "helper" in assess(5, "Lookup", False, ORDERS).reason


def test_same_shaped_tabs_group_and_combine():
    infos = assess_all([tab(0, "Jan", ORDERS), tab(1, "Feb", [["date", "branch", "amount"]] + ORDERS[1:3] + ORDERS[1:2]),
                        tab(2, "Notes", [["x"]]), tab(3, "Staff", [["Name", "Role"], ["A", "x"], ["B", "y"], ["C", "z"]])])
    assert infos[0].group and infos[0].group == infos[1].group and infos[3].group is None
    p = plan(infos, {"mode": "auto", "combine": True}, None)
    assert [(label, [t.title for t in ts]) for label, ts in p.items] == [("Jan + Feb", ["Jan", "Feb"]), ("Staff", ["Staff"])]
    rows = combine([(infos[0], ORDERS), (infos[1], [["date", "branch", "amount"]] + ORDERS[1:3])])
    assert rows[0] == [TAB_COLUMN, "Date", "Branch", "Amount"] and rows[1][0] == "Jan" and rows[-1][0] == "Feb"
    assert len(rows) == 1 + 4 + 2


def test_combined_tabs_match_columns_by_name_not_position():
    jan = [["Date", "Branch", "Amount"], ["1/1", "Nairobi", "100"]]
    feb = [["Amount", "Date", "Branch"], ["200", "1/2", "Mombasa"]]
    ia, ib = assess(0, "Jan", False, jan * 3), assess(1, "Feb", False, feb * 3)
    rows = combine([(ia, jan), (ib, feb)])
    assert rows[2] == ["Feb", "1/2", "Mombasa", "200"]


def test_pick_and_link_modes():
    infos = assess_all([tab(0, "Jan", ORDERS), tab(7, "Feb", ORDERS), tab(9, "Notes", [])])
    assert [t.title for _, ts in plan(infos, {"mode": "pick", "gids": [9, 7], "combine": False}, None).items for t in ts] == ["Feb", "Notes"]
    assert [l for l, _ in plan(infos, {"mode": "link"}, 7).items] == ["Feb"]
    assert [l for l, _ in plan(infos, {"mode": "auto", "combine": False}, None).items] == ["Jan", "Feb"]


def test_wide_tables_with_descriptions_are_data():
    desc = "A long product description that goes on for a while about ingredients, sizes and how to use it daily."
    rows = [["SKU", "Name", "Price", "Stock", "Description"]] + [[f"S{i}", f"Item {i}", "100", "5", desc] for i in range(10)]
    assert assess(0, "products", False, rows).relevant


def test_headers_only():
    assert assess(0, "errors", False, [["When", "Order", "Error"]]).reason == "Headers only, no data yet"
