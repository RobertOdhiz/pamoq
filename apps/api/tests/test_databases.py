"""Database connections: what's accepted, what's refused, and how queries are translated."""

import pytest
import sqlglot

from pamoq import dbconnect, mongosql, sqlguard
from pamoq.sources import _to_mysql

CA = "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----"
KEY = "-----BEGIN PRIVATE KEY-----\nMIIE\n-----END PRIVATE KEY-----"
BASE = {"engine": "postgres", "host": "db.example.com", "database": "shop", "user": "reader", "password": "pw"}


def test_split_keeps_secrets_out_of_config():
    config, secrets = dbconnect.split({**BASE, "ca_cert": CA, "tables": ["orders", " "]})
    assert secrets == {"password": "pw", "ca_cert": CA}
    assert "password" not in config and "ca_cert" not in config
    assert config["tables"] == ["orders"] and config["tls"] == {"ca": True, "client_cert": False}
    assert config["mode"] == "live" and config["cache_minutes"] == 15


@pytest.mark.parametrize("change, message", [
    ({"host": "postgres://reader:pw@db.example.com/shop"}, "server name"),
    ({"password": ""}, "password"),
    ({"ca_cert": "not a cert"}, "CA certificate"),
    ({"client_cert": CA}, "private key"),
    ({"client_cert": CA, "client_key": "nope"}, "client key"),
    ({"engine": "oracle"}, ""),
    ({"cache_minutes": 7}, "how long"),
])
def test_split_refuses_bad_input(change, message):
    with pytest.raises(dbconnect.DbError) as e:
        dbconnect.split({**BASE, **change})
    assert message.lower() in str(e.value).lower()


def test_summary_never_shows_secrets():
    config, _ = dbconnect.split({**BASE, "password": "hunter2-secret", "ca_cert": CA})
    text = dbconnect.summary(config)
    assert "hunter2" not in text and "reader@db.example.com:5432/shop" in text and "verified" in text


@pytest.mark.parametrize("ip, private_ok", [
    ("127.0.0.1", False), ("169.254.169.254", False), ("0.0.0.0", False), ("::1", False),
    ("10.0.0.5", True), ("192.168.1.10", True), ("172.18.0.4", True),
])
def test_addresses(ip, private_ok):
    with pytest.raises(dbconnect.DbError):
        dbconnect.check_address(ip, allow_private=False, internal_ips=set())
    if private_ok:
        dbconnect.check_address(ip, allow_private=True, internal_ips=set())
    else:
        with pytest.raises(dbconnect.DbError):
            dbconnect.check_address(ip, allow_private=True, internal_ips=set())
    dbconnect.check_address("8.8.8.8", allow_private=False, internal_ips=set())
    with pytest.raises(dbconnect.DbError):     # pamoq's own services, even when private networks are allowed
        dbconnect.check_address("172.18.0.2", allow_private=True, internal_ips={"172.18.0.2"})


def test_live_queries_only_use_builtin_functions():
    sqlguard.check_live_functions("SELECT date_trunc('month', d)::date, ROUND(SUM(x)::numeric, 2), "
                                  "COALESCE(a::text, '-') FROM t WHERE c ILIKE '%a%' AND d > now() - interval '3 days'")
    for bad in ("SELECT my_func(1)", "SELECT pg_sleep(1)", "SELECT dblink('a', 'b')", "SELECT nextval('s')"):
        with pytest.raises(sqlguard.UnsafeSQL):
            sqlguard.check_live_functions(bad)


def test_mysql_translation_keeps_decimals_and_real_months():
    tree = sqlglot.parse_one("SELECT date_trunc('month', order_date)::date AS month, ROUND(SUM(amount)::numeric, 2) AS total "
                             "FROM s.orders GROUP BY 1 ORDER BY 2 DESC NULLS LAST", read="postgres")
    out = _to_mysql(tree)
    assert "DATE_FORMAT(order_date, '%Y-%m-01')" in out and "0000" not in out
    assert "DOUBLE" in out and "DECIMAL)" not in out and "NULLS" not in out


COLS = {"orders": {"order_date": mongosql.Column("order_date", "orderedAt", "timestamp"),
                   "city": mongosql.Column("city", "customer.city"), "status": mongosql.Column("status", "status"),
                   "amount": mongosql.Column("amount", "total.amount", "decimal")}}


def test_mongo_grouping_and_wrapper():
    p = mongosql.translate("SELECT * FROM (SELECT city, SUM(amount) AS total FROM t.orders WHERE status = 'Delivered' "
                           "GROUP BY city ORDER BY total DESC LIMIT 3) AS answer LIMIT 5000", COLS)
    assert p.columns == ["city", "total"]
    group = next(s["$group"] for s in p.stages if "$group" in s)
    assert group["_id"] == {"k0": "$customer.city"} and group["a0"] == {"$sum": "$total.amount"}
    assert {"$sort": {"c1": -1}} in p.stages and {"$limit": 3} in p.stages


def test_mongo_dates_compare_as_dates():
    import datetime as dt
    p = mongosql.translate("SELECT COUNT(*) FROM orders WHERE order_date >= '2025-02-01'", COLS)
    cond = p.stages[0]["$match"]["$expr"]["$gte"]
    assert cond == ["$orderedAt", dt.datetime(2025, 2, 1)]


@pytest.mark.parametrize("sql", [
    "SELECT * FROM orders o JOIN orders p ON o.city = p.city",
    "SELECT city FROM orders WHERE amount > (SELECT AVG(amount) FROM orders)",
    "WITH x AS (SELECT city FROM orders) SELECT * FROM x",
    "SELECT city, ROW_NUMBER() OVER () FROM orders",
    "SELECT city, amount FROM orders GROUP BY city",
])
def test_mongo_refuses_what_it_cant_translate(sql):
    with pytest.raises(mongosql.Unsupported):
        mongosql.translate(sql, COLS)


@pytest.mark.parametrize("stage", [{"$out": "x"}, {"$merge": {"into": "x"}}, {"$lookup": {}},
                                   {"$match": {"$where": "sleep(1)"}}, {"$addFields": {"a": {"$function": {}}}}])
def test_mongo_pipeline_can_never_write_or_run_code(stage):
    with pytest.raises(mongosql.Unsupported):
        mongosql.validate([{"$match": {}}, stage])


def test_mongo_columns_flatten_documents():
    import datetime as dt
    cols = dbconnect.mongo_columns([{"_id": 1, "orderedAt": dt.datetime(2025, 1, 1), "customer": {"city": "Nairobi"},
                                     "total": {"amount": 1.5}, "items": [1, 2], "paid": True}])
    assert [(c["name"], c["path"], c["type"]) for c in cols] == [
        ("orderedat", "orderedAt", "timestamp"), ("customer_city", "customer.city", "text"),
        ("total_amount", "total.amount", "decimal"), ("paid", "paid", "boolean")]


class _Vault:
    def decrypt(self, s):
        return s


class _Settings:
    db_allow_private_hosts = False


class _Svc:
    vault = _Vault()
    settings = _Settings()


def _live(engine: str):
    import json

    from pamoq.sources import LiveSource
    config, secrets = dbconnect.split({**BASE, "engine": engine, "schema": "shop" if engine == "postgres" else None})
    ds = {"table_name": "conn_orders", "remote": {"table": "Orders", "schema": "shop"}, "status": "ready",
          "columns": [{"name": "city", "label": "City", "type": "text", "remote": "City"},
                      {"name": "amount", "label": "amount", "type": "decimal", "remote": "amount"},
                      {"name": "order_date", "label": "Order Date", "type": "date", "remote": "Order Date"}]}
    conn = {"id": "c1", "config": config, "secret_enc": json.dumps(secrets)}
    return LiveSource(_Svc(), {"slug": "t_abc"}, conn, [ds])


def test_live_postgres_maps_names_to_the_real_table():
    sql = sqlguard.check("SELECT city, SUM(amount) AS total FROM t_abc.conn_orders o WHERE o.order_date > '2025-01-01' GROUP BY city",
                         schema="t_abc", allowed_tables={"conn_orders"}).sql
    out = _live("postgres").prepare(sql)
    assert '"shop"."Orders"' in out and '"City"' in out and '"Order Date"' in out and "t_abc" not in out


def test_live_mysql_uses_backticks_and_real_names():
    out = _live("mysql").prepare("SELECT date_trunc('month', order_date) AS m, COUNT(*) FROM t_abc.conn_orders GROUP BY 1")
    assert "`shop`.`Orders`" in out and "`Order Date`" in out and "DATE_FORMAT" in out


def test_live_refuses_user_functions_before_anything_runs():
    with pytest.raises(sqlguard.UnsafeSQL):
        _live("postgres").check("SELECT drop_everything() FROM t_abc.conn_orders")
