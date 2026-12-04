from pamoq.explain import explain

ORDERS = {"id": "o", "name": "orders", "columns": [{"name": n, "label": n, "type": "text"} for n in
                                                   ("productname", "city", "status", "delivery_date", "totalprice")]}
QUEUE = {"id": "q", "name": "order_queue", "columns": [{"name": n, "label": n, "type": "text"} for n in
                                                       ("queueid", "orderdata", "status", "createdat")]}
GEO = {"id": "g", "name": "regions", "columns": [{"name": "country", "label": "Country", "type": "text"},
                                                 {"name": "product", "label": "Product", "type": "text"}]}


def test_missing_country_points_to_city():
    msg = explain("how each product performed per country in terms of delivery", ORDERS, [ORDERS, QUEUE])
    assert "no country column; the nearest is city" in msg and "product by delivery by city" in msg


def test_points_to_a_dataset_that_has_it():
    msg = explain("products per country", QUEUE, [QUEUE, ORDERS, GEO])
    assert "“order_queue” has no country or product columns" in msg and "“regions” has Country, Product" in msg


def test_generic_when_nothing_is_missing():
    assert "naming the columns" in explain("total price by city", ORDERS, [ORDERS])


def test_stand_ins_are_named():
    from pamoq.explain import substitution_note
    assert substitution_note("deliveries per product per country", [ORDERS]) == \
        "This data has no country column, so the answer uses “city” instead."
    assert substitution_note("deliveries per product per city", [ORDERS]) is None
