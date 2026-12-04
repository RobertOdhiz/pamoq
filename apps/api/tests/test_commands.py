from pamoq.commands import Action, apply_to_layout, is_command, requested_chart, wants_pin

CARDS = [{"id": "a", "title": "Sales by branch", "chart": "bar"},
         {"id": "b", "title": "Units over time", "chart": "line"},
         {"id": "q1", "title": "Orders per status", "chart": "bar"}]


def test_command_detection():
    assert is_command("Remove the payment method chart")
    assert is_command("make sales over time a bar chart")
    assert is_command("move sales by branch to the top")
    assert not is_command("Add a chart of orders per status")   # answered, then added to the dashboard
    assert not is_command("Which branch sold the most?")
    assert not is_command("What is the total sales?")


def test_requested_chart_and_pin():
    assert requested_chart("Show sales by branch as a pie chart") == "pie"
    assert requested_chart("total units by month in a table") == "table"
    assert requested_chart("sales by branch") is None
    assert wants_pin("sales by branch as a pie and add it to the dashboard")
    assert not wants_pin("sales by branch")


def test_layout_actions():
    layout, done = apply_to_layout(None, CARDS, [
        Action(type="remove", card="a"), Action(type="change", card="b", chart="bar", width="full"),
        Action(type="move", card="q1", position="top"), Action(type="remove", card="nope")])
    assert layout["order"][0] == "q1" and layout["cards"]["a"]["hidden"]
    assert layout["cards"]["b"] == {"chart": "bar", "width": "full"}
    assert len(done) == 4 and "Removed “Sales by branch”" in done


def test_show_brings_back():
    layout, _ = apply_to_layout({"order": ["a", "b", "q1"], "cards": {"a": {"hidden": True}}}, CARDS,
                                [Action(type="show", card="a")])
    assert layout["cards"]["a"]["hidden"] is False


def test_rules_understand_common_requests():
    from pamoq.commands import rule_plan
    cards = [{"id": "s", "title": "Sales Over Time", "chart": "line"}, {"id": "u", "title": "Units Over Time", "chart": "line"},
             {"id": "p", "title": "Transactions by Payment Method", "chart": "pie"},
             {"id": "b", "title": "Transactions by Branch", "chart": "bar"}]
    a = rule_plan(cards, "Remove the payment method chart")
    assert [(x.type, x.card) for x in a] == [("remove", "p")]
    a = rule_plan(cards, "Make the sales over time chart a bar chart")
    assert [(x.type, x.card, x.chart) for x in a] == [("change", "s", "bar")]
    a = rule_plan(cards, "move transactions by branch to the top")
    assert [(x.type, x.card, x.position) for x in a] == [("move", "b", "top")]
    a = rule_plan(cards, "hide the over time charts")
    assert {x.card for x in a} == {"s", "u"}
    assert rule_plan(cards, "remove the weather chart") == []


def test_rules_read_add_requests():
    from pamoq.commands import rule_add, rule_plan
    a = rule_add("Add a chart of total sales per category as a pie chart")
    assert len(a) == 1 and a[0].question == "total sales per category" and a[0].chart == "pie"
    a = rule_add("please add another graph showing orders per status to the dashboard at the top")
    assert a[0].question == "orders per status" and a[0].position == "top"
    assert rule_plan([{"id": "x", "title": "Sales by category", "chart": "bar"}], "Add a chart of sales by category") == []


ROUTES = [
    # (request, kind, chart, pin, question)
    ("Add a chart of orders per status", "ask", None, True, "orders per status"),
    ("add a pie chart of sales by category", "ask", "pie", True, "sales by category"),
    ("Can you add a chart of sales per month to the dashboard?", "ask", None, True, "sales per month"),
    ("Please add a bar chart showing orders per city", "ask", "bar", True, "orders per city"),
    ("I want a pie chart of orders by status on my dashboard", "ask", "pie", True, "orders by status"),
    ("Create a chart of orders per product", "ask", None, False, "orders per product"),
    ("Create a bar chart of orders per product and pin it", "ask", "bar", True, "orders per product"),
    ("Draw a line graph of orders per day", "ask", "line", False, "orders per day"),
    ("Plot orders over time", "ask", None, False, "orders over time"),
    ("Visualise orders per status", "ask", None, False, "orders per status"),
    ("Show me a bar chart of orders per city", "ask", "bar", False, "orders per city"),
    ("Show orders per status as a pie chart", "ask", "pie", False, None),
    ("Which product sold the most?", "ask", None, False, None),
    ("Change in sales per month", "ask", None, False, None),
    ("how did delivery status change over time", "ask", None, False, None),
    ("Can you remove the payment method chart?", "change", None, False, None),
    ("Could you please delete the orders by city chart", "change", None, False, None),
    ("get rid of the status chart", "change", None, False, None),
    ("make orders per status a pie chart", "change", None, False, None),
    ("Make the sales over time chart bigger", "change", None, False, None),
    ("switch orders per city to a table", "change", None, False, None),
    ("show the hidden charts", "change", None, False, None),
    ("Replace the status pie with a bar chart", "change", None, False, None),
    ("Rename the status chart to Order status", "change", None, False, None),
    ("remove the status chart and add a chart of orders per product", "change", None, False, None),
    ("add a chart of orders per product and remove the status chart", "change", None, False, None),
]


def test_router_tells_questions_new_charts_and_changes_apart():
    from pamoq.commands import route
    for text, kind, chart, pin, question in ROUTES:
        r = route(text)
        assert r.kind == kind, text
        if kind == "ask":
            assert (r.chart, r.pin) == (chart, pin), text
            assert r.question == (question or text), text


def test_rename_by_rule_and_in_layout():
    from pamoq import layout
    from pamoq.commands import rule_plan
    a = rule_plan(CARDS, "Rename the orders per status chart to “Where orders are”")
    assert [(x.type, x.card, x.title) for x in a] == [("rename", "q1", "Where orders are")]
    lay, done = apply_to_layout(None, CARDS, a)
    assert done == ["Renamed “Orders per status” to “Where orders are”"]
    shown = {c["id"]: c for c in layout.apply([dict(c, width="half") for c in CARDS], lay)}
    assert shown["q1"]["title"] == "Where orders are" and shown["q1"]["custom_title"] == "Where orders are"
    assert shown["a"]["title"] == "Sales by branch" and shown["a"]["custom_title"] is None


def test_replace_is_a_change():
    from pamoq.commands import rule_plan
    a = rule_plan(CARDS, "Replace the sales by branch chart with a pie chart")
    assert [(x.type, x.card, x.chart) for x in a] == [("change", "a", "pie")]


def test_matching_uses_synonyms_question_and_recency():
    from pamoq.commands import rule_plan
    cards = [{"id": "n", "title": "Number of Orders per Branch", "chart": "bar"},
             {"id": "t", "title": "Total Order Amount", "chart": "number"},
             {"id": "r", "title": "Total Revenue per Branch", "chart": "pie",
              "question": "Add a pie chart of total amount per branch"}]
    a = rule_plan(cards, "Rename the amount per branch chart to Branch takings")
    assert [(x.type, x.card) for x in a] == [("rename", "r")]
    a = rule_plan(cards, "remove the revenue by store chart")
    assert [x.card for x in a] == ["r"]


def test_show_hidden_brings_back_every_hidden_card():
    from pamoq.commands import rule_plan
    cards = [{"id": "a", "title": "Sales", "chart": "bar", "hidden": True},
             {"id": "b", "title": "Units", "chart": "bar"},
             {"id": "c", "title": "Orders", "chart": "bar", "hidden": True}]
    assert [(x.type, x.card) for x in rule_plan(cards, "show the hidden charts")] == [("show", "a"), ("show", "c")]
    assert [x.card for x in rule_plan(cards, "bring back the orders chart")] == ["c"]


def test_several_changes_in_one_request():
    from pamoq.commands import clauses, rule_add, rule_plan
    text = "add a chart of orders per product and remove the payment status charts"
    assert clauses(text) == ["add a chart of orders per product", "remove the payment status charts"]
    cards = [{"id": "p1", "title": "Records by Payment Status", "chart": "bar"},
             {"id": "p2", "title": "Total Order Amount by Payment Status", "chart": "bar"},
             {"id": "b", "title": "Orders per Branch", "chart": "bar"}]
    removes = [a for part in clauses(text) for a in rule_plan(cards, part)]
    assert {(a.type, a.card) for a in removes} == {("remove", "p1"), ("remove", "p2")}
    assert [a.question for a in rule_add(clauses(text)[0])] == ["orders per product"]
    assert clauses("sales and units by branch") == ["sales and units by branch"]


def test_titles_in_another_script_are_replaced():
    from pamoq import agents, ask
    p = agents.Presentation(summary="总金额为 9950", title="累计金额随时间变化", subtitle="按天", chart="line")
    agents._validate_presentation(p, ask.Result(columns=["day", "total"], types=["date", "number"], rows=[["2025-02-03", 1], ["2025-02-04", 2]]),
                                  "total amount over time", "Total amount per day")
    assert p.title == "Total amount over time" and p.subtitle == "" and p.summary == "Total amount per day"


def test_invented_dollar_signs_are_removed():
    from pamoq import agents, ask
    r = ask.Result(columns=["week", "total_amount"], types=["date", "number"], rows=[["2025-01-06", 1], ["2025-01-13", 2]])
    p = agents.Presentation(summary="Rose from $7,010 to US$10,836", title="Total amount over time", chart="line")
    agents._validate_presentation(p, r, "Plot total amount over time")
    assert p.summary == "Rose from 7,010 to 10,836"
    p = agents.Presentation(summary="Total is $5", title="Revenue in USD", chart="number")
    agents._validate_presentation(p, ask.Result(columns=["usd"], types=["number"], rows=[[5]]), "revenue in dollars")
    assert p.summary == "Total is $5"
