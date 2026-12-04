import io

import openpyxl
import pytest
from cryptography.fernet import Fernet

from pamoq import ingest
from pamoq.security import Vault, hash_password, verify_password

CSV = b"""Order ID,Order Date,Customer,Total Revenue (\xe2\x82\xac),Paid
1,2025-01-03,Acme,120.50,yes
2,2025-01-04,Globex,80,no
3,2025-01-05,Initech,,yes
"""


def test_reads_csv_and_detects_types():
    from pamoq import cleaning
    df = ingest.read_file("sales.csv", CSV)
    cols = {c.label: c for c in ingest.describe(df)}
    suggested = {c["label"]: c["type"] for c in cleaning.preview(df)["columns"]}
    assert cols["Order ID"].type == "integer"
    assert cols["Order Date"].type == "text" and suggested["Order Date"] == "date"  # cleaning decides
    assert cols["Total Revenue (€)"].type == "decimal"
    assert cols["Total Revenue (€)"].name == "total_revenue"
    assert cols["Total Revenue (€)"].nulls == 1


def test_semicolon_csv_is_sniffed():
    df = ingest.read_file("eu.csv", b"a;b\n1;2\n3;4\n")
    assert df.columns == ["a", "b"] and df.height == 2


def test_excel():
    wb = openpyxl.Workbook()
    for row in [("Region", "Units"), ("North", 3), ("South", 5)]:
        wb.active.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    df = ingest.read_file("report.xlsx", buf.getvalue())
    assert df.height == 2 and ingest.describe(df)[1].type == "integer"


@pytest.mark.parametrize("name,data,msg", [
    ("notes.pdf", b"x", "CSV and Excel"),
    ("empty.csv", b"   ", "empty"),
    ("blank.csv", b"a,b\n,\n,\n", "any data"),
])
def test_friendly_errors(name, data, msg):
    with pytest.raises(ingest.IngestError, match=msg):
        ingest.read_file(name, data)


def test_safe_identifiers_are_unique_and_valid():
    taken: set[str] = set()
    names = [ingest.safe_identifier(x, taken) for x in ["Name", "name", "2024 Sales", "%%%", "Ünïcode"]]
    assert names == ["name", "name_2", "column_2024_sales", "column", "unicode"]


def test_type_override_reports_unconvertible_values():
    df = ingest.read_file("x.csv", b"code,flag\nA1,yes\n22,no\n33,maybe\n")
    cols = ingest.describe(df)
    cols[0].type = "integer"
    cols[1].type = "boolean"
    typed, failed = ingest.apply_types(df, cols)
    assert typed["code"].to_list() == [None, 22, 33]
    assert typed["flag"].to_list() == [True, False, None]
    assert failed == {"code": 1, "flag": 1}


def test_preview_is_json_safe_and_capped():
    rows = b"d\n" + b"".join(f"2025-01-{i % 28 + 1:02d}\n".encode() for i in range(50))
    p = ingest.preview(ingest.read_file("d.csv", rows))
    assert p["row_count"] == 50 and len(p["rows"]) == ingest.PREVIEW_ROWS
    assert isinstance(p["rows"][0][0], str)


def test_passwords_and_vault():
    h = hash_password("correct horse")
    assert verify_password(h, "correct horse") and not verify_password(h, "wrong")
    v = Vault(Fernet.generate_key().decode())
    assert v.decrypt(v.encrypt("s3cret")) == "s3cret"
    with pytest.raises(ValueError):
        Vault(Fernet.generate_key().decode()).decrypt(v.encrypt("s3cret"))


def test_phone_numbers_keep_leading_zeros():
    df = ingest.read_file("c.csv", b"name,phone,units\nAmina,0712345678,3\nJuma,0722000111,5\n")
    assert df["phone"].to_list() == ["0712345678", "0722000111"]
    assert df["units"].dtype.is_integer()


def test_json_text_columns_are_unpacked():
    import polars as pl

    from pamoq.ingest import expand_json_columns
    df = pl.DataFrame({"id": ["q1", "q2", "q3", "q4"],
                       "orderData": ['{"city":"Juba","productName":"Lamp","quantity":"1"}',
                                     '{"city":"Nairobi","productName":"Lamp","quantity":"2","note":{"a":1}}',
                                     '{"city":"Kisumu","productName":"Fan"}', ""]})
    out = expand_json_columns(df)
    assert out.columns[:5] == ["id", "orderData", "city (orderData)", "productName (orderData)", "quantity (orderData)"]
    assert out["city (orderData)"].to_list() == ["Juba", "Nairobi", "Kisumu", None]
    assert "note (orderData)" in out.columns            # in 1 of 3 rows: >= 20%


def test_plain_text_columns_are_left_alone():
    import polars as pl

    from pamoq.ingest import expand_json_columns
    df = pl.DataFrame({"note": ["{not json", "{also not}", "{nope"], "x": ["1", "2", "3"]})
    assert expand_json_columns(df).columns == ["note", "x"]


MPESA = b"""Organization Name:,ACME TRADERS LTD
Organization Short Code:,600123
Time Period:,01-01-2026 - 31-01-2026
,
Receipt No.,Completion Time,Details,Transaction Status,Paid In,Withdrawn,Balance
TAB1CD2EF3,02-01-2026 10:15:22,Pay Bill from 254712345678 - JOHN DOE Acc. INV001,Completed,"1,500.00",,"152,300.00"
TAB1CD2EF4,02-01-2026 11:02:10,Pay Bill from 254722000111 - MARY W Acc. INV002,Completed,"2,250.00",,"154,550.00"
TAB1CD2EF5,03-01-2026 09:00:00,Business Pay Bill Charge,Completed,,15.00,"154,535.00"
"""


def test_title_block_above_the_table_is_skipped():
    """M-Pesa Org Portal statements (and many bank exports) start with account details."""
    df = ingest.read_file("statement.csv", MPESA)
    assert df.columns[:3] == ["Receipt No.", "Completion Time", "Details"] and df.height == 3


def test_header_row_detection():
    assert ingest.header_row([["a", "b", "c"], ["1", "2", "3"]]) == 0
    assert ingest.header_row([["Report"], ["Period", "Jan"], [], ["a", "b", "c", "d"], ["1", "2", "3", "4"]]) == 3
    assert ingest.header_row([["x", "y"], ["1", "2"]]) == 0          # narrow files: nothing to detect


def test_title_block_in_excel_is_skipped():
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in [["Organization Name:", "ACME"], ["Time Period:", "Jan 2026"], [],
                ["Receipt No.", "Details", "Paid In", "Balance"],
                ["TAB1", "Pay Bill", 1500, 152300], ["TAB2", "Pay Bill", 2250, 154550]]:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    df = ingest.read_file("statement.xlsx", buf.getvalue())
    assert df.columns == ["Receipt No.", "Details", "Paid In", "Balance"] and df.height == 2
