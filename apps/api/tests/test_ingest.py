import io
import time

import jwt
import openpyxl
import pytest
from cryptography.fernet import Fernet

from pamoq import ingest
from pamoq.security import Vault, hash_password, sign_dashboard_embed, verify_password

CSV = b"""Order ID,Order Date,Customer,Total Revenue (\xe2\x82\xac),Paid
1,2025-01-03,Acme,120.50,yes
2,2025-01-04,Globex,80,no
3,2025-01-05,Initech,,yes
"""


def test_reads_csv_and_detects_types():
    df = ingest.read_file("sales.csv", CSV)
    cols = {c.label: c for c in ingest.describe(df)}
    assert cols["Order ID"].type == "integer"
    assert cols["Order Date"].type == "date"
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


def test_embed_token():
    tok = sign_dashboard_embed("k" * 64, 42, ttl_seconds=60)
    payload = jwt.decode(tok, "k" * 64, algorithms=["HS256"])
    assert payload["resource"] == {"dashboard": 42} and payload["exp"] > time.time()
