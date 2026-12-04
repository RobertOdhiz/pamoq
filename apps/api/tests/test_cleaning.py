import datetime as dt

import polars as pl
import pytest

from pamoq.cleaning import clean_column, clean_frame, parse_number


@pytest.mark.parametrize("text,expected", [
    ("KES 1,200", 1200), ("Ksh1200", 1200), ("₦5,000.50", 5000.5), ("(1,500)", -1500),
    ("-250", -250), ("12%", 12), ("1.234,56", 1234.56), ("R 99", 99), ("3,5", 3.5),
    ("1 200 000", 1200000), ("USD 10", 10), ("abc", None), ("12 apples", None),
])
def test_parse_number(text, expected):
    assert parse_number(text) == expected


def kinds(info):
    return [s.kind for s in info.steps]


def test_money_text_becomes_numbers_and_marks_changes():
    out, info = clean_column(["KES 1,200", "KES 950", "N/A", "Ksh 2,000", None])
    assert out == [1200, 950, None, 2000, None]
    assert kinds(info) == ["placeholders", "numbers"] and info.suggested_type == "integer"
    assert info.changed == [True, True, True, True, False]


def test_plain_numbers_with_placeholders_only_mark_the_placeholders():
    out, info = clean_column(["10", "20", "-", "30"])
    assert out == [10, 20, None, 30]
    assert info.changed == [False, False, True, False]


def test_day_first_dates_and_month_first_detection():
    out, info = clean_column(["01/02/2025", "15/03/2025", "28/12/2025"])
    assert out[0] == dt.date(2025, 2, 1) and info.suggested_type == "date"
    assert "day/month/year" in info.steps[-1].description
    out, info = clean_column(["02/15/2025", "03/01/2025"])
    assert out[0] == dt.date(2025, 2, 15) and "month/day/year" in info.steps[-1].description


def test_iso_dates_are_left_alone():
    _, info = clean_column(["2025-01-02", "2025-03-04"])
    assert "dates" not in kinds(info)


def test_yes_no_to_boolean():
    out, info = clean_column(["Yes", "no", "Y", "N"])
    assert out == [True, False, True, False] and info.suggested_type == "boolean"


def test_spelling_and_spaces_unified():
    out, info = clean_column(["Nairobi", "nairobi ", "NAIROBI", "Nairobi", "Mombasa", "  Mombasa"])
    assert out == ["Nairobi"] * 4 + ["Mombasa"] * 2
    assert kinds(info) == ["trim", "spelling"]
    assert info.changed == [False, True, True, False, False, True]


def test_free_text_untouched():
    _, info = clean_column(["Great service", "Slow delivery", "Would buy again"])
    assert info.steps == [] and info.changed_cells == 0


def test_frame_counts_duplicates_and_skips_typed_columns():
    df = pl.DataFrame({"branch": ["A ", "A", "B"], "units": [1, 1, 2]})
    r = clean_frame(df)
    assert r.df["branch"].to_list() == ["A", "A", "B"]
    assert r.duplicate_rows == 1 and r.columns["units"].steps == []


def test_codes_with_leading_zeros_stay_text():
    out, info = clean_column(["0712345678", "0722000111", "0733999888"])
    assert out == ["0712345678", "0722000111", "0733999888"] and "numbers" not in kinds(info)


def test_preview_shows_originals_of_changed_cells():
    from pamoq.cleaning import preview
    raw = pl.DataFrame({"Branch": ["Nairobi", "nairobi", "Mombasa"], "Sales": ["KES 1,200", "KES 900", "N/A"]})
    p = preview(raw)
    sales = p["columns"][1]
    assert sales["original_type"] == "text" and sales["type"] == "integer"
    assert p["rows"][0]["values"] == ["Nairobi", 1200] and p["rows"][0]["originals"] == {1: "KES 1,200"}
    assert p["rows"][1]["originals"] == {0: "nairobi", 1: "KES 900"}
    assert p["rows_with_changes"] == 3


def test_prepare_honours_choices():
    from pamoq.cleaning import ColumnChoice, prepare
    raw = pl.DataFrame({"Branch": ["A ", "A", "B"], "Sales": ["KES 1", "KES 1", "KES 2"], "Notes": ["x", "x", "y"]})
    df, cols = prepare(raw, [ColumnChoice(True, "Branch name", "text", True),
                             ColumnChoice(True, "Sales", "integer", False),   # cleaning undone
                             ColumnChoice(False, "Notes", "text", True)], remove_duplicates=True)
    assert [c.name for c in cols] == ["branch_name", "sales"] and cols[0].label == "Branch name"
    assert df.height == 2                                   # "A"/"KES 1" duplicate removed after cleaning
    assert df["Sales"].to_list() == ["KES 1", "KES 2"]      # raw values kept for that column


def test_mixed_day_and_month_first_dates_each_read_correctly():
    out, info = clean_column(["19/1/2026", "11/13/2025", "11/12/2025", "25/12/2025", "3/4/2026"])
    assert out[0] == dt.date(2026, 1, 19) and out[1] == dt.date(2025, 11, 13)
    assert out[3] == dt.date(2025, 12, 25)
    assert out[2] == dt.date(2025, 12, 11)          # ambiguous → majority (day-first: 2 vs 1)
    assert "mixes day-first and month-first" in info.steps[-1].description


def test_phone_columns_never_become_numbers():
    out, info = clean_column(["723868048", "721921554", "712813691"], "phone")
    assert out == ["723868048", "721921554", "712813691"] and "numbers" not in kinds(info)
    out, _ = clean_column(["4,000", "3,500"], "amount")
    assert out == [4000, 3500]
