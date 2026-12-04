import polars as pl

from pamoq.cleaning import clean_frame
from pamoq.realign import kind, realign


def test_kinds():
    assert kind("0712345678") == "phone"
    assert kind("+254 712 345 678") == "phone"
    assert kind("12/01/2026") == "date"
    assert kind("KES 1,200") == "number"
    assert kind("ORD-1043") == "code"
    assert kind("a@b.co") == "email"
    assert kind("Basor Eye Care Combo") == "text"
    assert kind("  ") == "empty"


def _orders(n=8):
    return {
        "order": [f"ORD-{100 + i}" for i in range(n)],
        "product": ["Eye Care Combo", "Hair Oil", "Soap", "Lotion", "Shampoo", "Comb", "Brush", "Gel"][:n],
        "phone": [f"07{i}2345678"[:10] for i in range(n)],
        "amount": [str(1000 + i * 50) for i in range(n)],
        "date": [f"{10 + i}/01/2026" for i in range(n)],
    }


def test_shifted_row_moves_back():
    cols = _orders()
    # Row 3 was pasted one column to the right (the last value fell off the end in the source sheet)
    cols["order"][3], cols["product"][3], cols["phone"][3], cols["amount"][3], cols["date"][3] = \
        None, "ORD-103", "Lotion", "0732345678", "1150"
    r = realign(cols)
    assert r.shifted_rows == 1
    assert [r.columns[c][3] for c in cols] == ["ORD-103", "Lotion", "0732345678", "1150", None]


def test_stray_value_moves_to_the_only_empty_matching_column():
    cols = _orders()
    cols["product"][2], cols["phone"][2] = "0722345678", None   # phone typed into product
    r = realign(cols)
    assert r.columns["phone"][2] == "0722345678"
    assert r.columns["product"][2] is None
    assert len(r.moves) == 1


def test_no_move_when_the_target_is_taken_or_ambiguous():
    cols = _orders()
    cols["product"][2] = "0799999999"            # phone column already has a value in that row
    r = realign(cols)
    assert r.columns["product"][2] == "0799999999" and not r.moves


def test_numbers_in_text_columns_stay():
    cols = _orders()
    cols["product"][1] = "500"                   # could be a product called "500"
    cols["amount"][1] = None
    assert realign(cols).columns["product"][1] == "500"


def test_clean_frame_records_moves_with_examples():
    cols = _orders()
    cols["product"][2], cols["phone"][2] = "0722345678", None
    res = clean_frame(pl.DataFrame(cols))
    step = res.columns["phone"].steps[0]
    assert step.kind == "moved" and step.examples[0]["row"] == 2 and step.examples[0]["from"] == "product"
    assert res.columns["product"].changed[2] and res.columns["phone"].changed[2]


def test_junk_rows_are_left_alone():
    cols = _orders()
    for c in ("product", "phone", "date"):
        cols[c][4] = f"ADLZ{len(c)}9"                  # a row of pasted codes
    cols["order"][4] = None
    r = realign(cols)
    assert r.columns["order"][4] is None and not r.moves
