"""Read-only connections to people's own databases: PostgreSQL, MySQL / MariaDB and MongoDB.

pamoq must never be able to change someone's data, even if pamoq itself were compromised or the
credentials leaked. So reading is enforced in layers, any one of which is enough on its own:

1. The account. pamoq refuses to connect with an account that can write: superusers, owners, and
   accounts with INSERT/UPDATE/DELETE/CREATE (or MongoDB write actions) anywhere it can see. The
   person creates a dedicated read-only account (the docs give the exact commands).
2. The session. Every PostgreSQL and MySQL session is read-only and each query runs in a READ ONLY
   transaction that is always rolled back, with a statement timeout. MongoDB is only sent find /
   aggregate commands made of read stages.
3. The query. Only one SELECT, checked by sqlguard, with an allowlist of functions for live
   databases (so no user-defined function can be called), and MongoDB pipelines are validated.
4. The code. Nothing here has a write path: there is no insert/update/delete call to make.

Traffic is always encrypted and the server is always verified: TLS with certificate and host name
checks (PostgreSQL sslmode=verify-full), against public certificate authorities or a CA the person
supplies. A client certificate can be added for mutual TLS. pamoq resolves the host itself, refuses
internal and private addresses (unless a self-hosted install allows private networks), and checks
the address it actually connected to.
"""

import asyncio
import contextlib
import datetime as dt
import decimal
import ipaddress
import os
import re
import socket
import ssl
import tempfile
import time
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, ValidationError, field_validator

from pamoq import mongosql
from pamoq.ask import Result, json_value
from pamoq.ingest import safe_identifier

Engine = Literal["postgres", "mysql", "mongodb"]
ENGINES: dict[str, dict] = {
    "postgres": {"title": "PostgreSQL", "port": 5432},
    "mysql": {"title": "MySQL / MariaDB", "port": 3306},
    "mongodb": {"title": "MongoDB", "port": 27017},
}
CACHE_CHOICES = (0, 5, 15, 60, 360)
STATEMENT_TIMEOUT_MS = 20_000
CONNECT_TIMEOUT_S = 10
MAX_TABLES = 100
MONGO_SAMPLE = 300           # documents read to learn a collection's fields
MAX_FIELDS = 60              # per collection
UI_ROWS = 500


class DbError(ValueError):
    """A problem the person can fix; the message is shown to them."""


# --- What the person enters -------------------------------------------------------------------

class DbSpec(BaseModel):
    engine: Engine
    host: str = Field(min_length=1, max_length=253)
    port: int | None = Field(default=None, ge=1, le=65535)
    database: str = Field(min_length=1, max_length=128)
    db_schema: str | None = Field(default=None, max_length=128, alias="schema")
    user: str = Field(min_length=1, max_length=128)
    srv: bool = False                       # MongoDB Atlas style mongodb+srv:// address
    auth_source: str | None = Field(default=None, max_length=64)
    mode: Literal["live", "replica"] = "live"
    cache_minutes: int = 15
    # Replica, PostgreSQL: follow the database's change log (logical decoding) instead of polling.
    # Needs wal_level=logical, a publication and an account with REPLICATION (see the docs).
    change_log: bool = False
    publication: str = Field(default="pamoq", max_length=63)
    tables: list[str] = Field(default_factory=list, max_length=MAX_TABLES)   # empty = every table

    model_config = {"populate_by_name": True}

    @field_validator("host")
    @classmethod
    def _host(cls, v: str) -> str:
        v = v.strip()
        if "://" in v or "/" in v or "@" in v or not re.fullmatch(r"[A-Za-z0-9.\-]+", v):
            raise ValueError("Enter only the server name, like db.example.com (no scheme, user or path).")
        return v.lower()

    @field_validator("mode", mode="before")
    @classmethod
    def _mode(cls, v):
        return "replica" if v == "copy" else v      # "copy" was the first name for replicas

    @field_validator("publication")
    @classmethod
    def _publication(cls, v: str) -> str:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", v):
            raise ValueError("The publication name can only use letters, digits and underscores.")
        return v

    @field_validator("cache_minutes")
    @classmethod
    def _cache(cls, v: int) -> int:
        if v not in CACHE_CHOICES:
            raise ValueError("Choose how long to keep results: 0, 5, 15, 60 or 360 minutes.")
        return v

    @property
    def schema_name(self) -> str:
        if self.engine == "postgres":
            return self.db_schema or "public"
        return self.database

    @property
    def port_or_default(self) -> int:
        return self.port or ENGINES[self.engine]["port"]


PEM_CERT = re.compile(r"-----BEGIN CERTIFICATE-----[\s\S]+?-----END CERTIFICATE-----")
PEM_KEY = re.compile(r"-----BEGIN (?:RSA |EC |ENCRYPTED )?PRIVATE KEY-----[\s\S]+?-----END (?:RSA |EC |ENCRYPTED )?PRIVATE KEY-----")
SECRET_FIELDS = ("password", "ca_cert", "client_cert", "client_key")


def split(value: Any) -> tuple[dict, dict]:
    """The submitted database settings → (config to store, secrets to encrypt)."""
    if not isinstance(value, dict):
        raise DbError("Fill in the database details.")
    try:
        spec = DbSpec.model_validate(value)
    except ValidationError as e:
        first = e.errors()[0]
        where = ".".join(str(x) for x in first.get("loc", ()))
        msg = str(first.get("msg", "Check the database details.")).removeprefix("Value error, ")
        raise DbError(f"{where.replace('_', ' ').capitalize()}: {msg}" if where and "Enter" not in msg else msg) from None
    secrets = {k: str(value.get(k) or "").strip() for k in SECRET_FIELDS if str(value.get(k) or "").strip()}
    if not secrets.get("password"):
        raise DbError("Enter the password of the read-only account.")
    if "ca_cert" in secrets and not PEM_CERT.search(secrets["ca_cert"]):
        raise DbError("The CA certificate should be PEM text starting with -----BEGIN CERTIFICATE-----.")
    if "client_cert" in secrets and not PEM_CERT.search(secrets["client_cert"]):
        raise DbError("The client certificate should be PEM text starting with -----BEGIN CERTIFICATE-----.")
    if ("client_cert" in secrets) != ("client_key" in secrets):
        raise DbError("A client certificate needs its private key, and the key needs its certificate.")
    if "client_key" in secrets and not PEM_KEY.search(secrets["client_key"]):
        raise DbError("The client key should be PEM text starting with -----BEGIN PRIVATE KEY-----.")
    config = spec.model_dump(by_alias=True, exclude_none=True)
    config["tables"] = [t.strip() for t in spec.tables if t.strip()][:MAX_TABLES]
    config["tls"] = {"ca": "ca_cert" in secrets, "client_cert": "client_cert" in secrets}
    return config, secrets


def spec_of(config: dict) -> DbSpec:
    return DbSpec.model_validate({k: v for k, v in config.items() if k != "tls"})


def summary(config: dict) -> str:
    """What the connection is, without secrets, e.g. "PostgreSQL · reader@db.example.com:5432/shop"."""
    s = spec_of(config)
    where = f"{s.user}@{s.host}{'' if s.srv else f':{s.port_or_default}'}/{s.database}"
    tls = "TLS, verified" + (" with your CA" if config.get("tls", {}).get("ca") else "") + \
          (", client certificate" if config.get("tls", {}).get("client_cert") else "")
    mode = "live (not copied)" if s.mode == "live" else \
        ("replica in pamoq, from the change log" if s.change_log and s.engine == "postgres" else "replica in pamoq")
    return f"{ENGINES[s.engine]['title']} · {where} · {tls} · {mode}"


# --- Network checks -----------------------------------------------------------------------------

def internal_hosts() -> set[str]:
    """pamoq's own services: never a valid target for someone's database connection."""
    from pamoq.config import get_settings
    s = get_settings()
    hosts = set()
    for url in (s.app_database_url, s.warehouse_database_url, s.llm_base_url):
        h = urlsplit(url).hostname
        if h:
            hosts.add(h.lower())
    return hosts


def check_address(ip_text: str, allow_private: bool, internal_ips: set[str]) -> None:
    ip = ipaddress.ip_address(ip_text.split("%")[0])
    if ip_text in internal_ips:
        raise DbError("That address belongs to pamoq itself, so it can't be used as a data source.")
    if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
        raise DbError("That address points inside pamoq's own network, which isn't allowed. Use the database's own address.")
    if not ip.is_global and not allow_private:
        raise DbError("That database is on a private network that pamoq can't reach. Use its public address, "
                      "or, if you host pamoq yourself next to the database, allow private networks "
                      "(DB_ALLOW_PRIVATE_HOSTS=true).")


def resolve(host: str) -> list[str]:
    try:
        return sorted({info[4][0] for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)})
    except socket.gaierror:
        raise DbError(f"Couldn't find the server “{host}”. Check the host name.") from None


def check_host(host: str, allow_private: bool) -> list[str]:
    """Resolves the host and refuses pamoq-internal, loopback, metadata and (by default) private
    addresses. Returns the addresses that may be used."""
    if host in internal_hosts():
        raise DbError("That address belongs to pamoq itself, so it can't be used as a data source.")
    internal_ips = {ip for h in internal_hosts() for ip in _quiet_resolve(h)}
    addrs = resolve(host)
    for a in addrs:
        check_address(a, allow_private, internal_ips)
    return addrs


def _quiet_resolve(host: str) -> list[str]:
    try:
        return resolve(host)
    except DbError:
        return []


# --- TLS ------------------------------------------------------------------------------------------

@contextlib.contextmanager
def tls_files(secrets: dict):
    """Drivers read certificates from files: write them to a private temporary folder (0600) for the
    length of one connection, then delete them."""
    with tempfile.TemporaryDirectory(prefix="pamoq-tls-") as d:
        os.chmod(d, 0o700)
        paths = {}
        for key, name in (("ca_cert", "ca.pem"), ("client_cert", "client.pem"), ("client_key", "client.key")):
            if secrets.get(key):
                p = os.path.join(d, name)
                fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w") as f:
                    f.write(secrets[key].strip() + "\n")
                paths[key] = p
        if paths.get("client_cert"):
            both = os.path.join(d, "client-both.pem")      # MongoDB wants certificate and key in one file
            fd = os.open(both, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(secrets["client_cert"].strip() + "\n" + secrets["client_key"].strip() + "\n")
            paths["client_both"] = both
        yield paths


def ssl_context(secrets: dict, paths: dict) -> ssl.SSLContext:
    """Verified TLS 1.2+: the server's certificate must chain to a trusted CA (public CAs, or the one
    supplied) and match the host name."""
    ctx = ssl.create_default_context(cadata=secrets["ca_cert"]) if secrets.get("ca_cert") else ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    if paths.get("client_cert"):
        ctx.load_cert_chain(paths["client_cert"], paths["client_key"])
    return ctx


def tls_error(e: Exception, host: str) -> DbError | None:
    text = str(e).lower()
    if "certificate verify failed" in text or "self-signed" in text or "self signed" in text or "unable to get local issuer" in text:
        return DbError(f"pamoq couldn't verify {host}'s certificate. If the database uses its own certificate "
                       "authority (Amazon RDS, Supabase, Azure, self-signed), paste its CA certificate under "
                       "Encryption.")
    if "hostname" in text and ("mismatch" in text or "doesn't match" in text or "does not match" in text):
        return DbError(f"The certificate doesn't belong to {host}. Use the host name the certificate was issued for.")
    if "ssl" in text and ("not support" in text or "is not enabled" in text or "server does not support" in text
                          or "unsupported" in text):
        return DbError("The database doesn't accept encrypted connections. Turn on TLS/SSL on the server: pamoq "
                       "never sends credentials or data unencrypted.")
    return None


# --- Results ----------------------------------------------------------------------------------

def _value(v):
    try:
        from bson import Decimal128, ObjectId
        if isinstance(v, Decimal128):
            return float(v.to_decimal())
        if isinstance(v, ObjectId):
            return str(v)
    except ImportError:   # pragma: no cover
        pass
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, (bytes, bytearray)):
        return None
    if isinstance(v, (dict, list)):
        return str(v)[:200]
    return json_value(v)


def _kind(values: list) -> str:
    for v in values:
        if v is None:
            continue
        if isinstance(v, bool):
            return "text"
        if isinstance(v, (int, float, decimal.Decimal)):
            return "number"
        if isinstance(v, (dt.date, dt.datetime)):
            return "date"
        try:
            from bson import Decimal128
            if isinstance(v, Decimal128):
                return "number"
        except ImportError:   # pragma: no cover
            pass
        return "text"
    return "text"


@dataclass
class TableInfo:
    name: str                 # the table / collection in the database
    rows: int                 # an estimate; -1 when the database hasn't counted yet
    columns: list[dict] = field(default_factory=list)   # {name, label, type, remote, path?}

    def public(self) -> dict:
        return {"name": self.name, "rows": self.rows, "columns": len(self.columns),
                "fields": [c["label"] for c in self.columns[:8]]}


def _columns(pairs: list[tuple[str, str]]) -> list[dict]:
    """(remote name, pamoq type) → column records with a safe SQL name pamoq uses internally."""
    out, seen = [], set()
    for remote, typ in pairs:
        if typ is None:
            continue
        name = safe_identifier(remote, seen)
        out.append({"name": name, "label": remote.replace("_", " ").strip() or name, "type": typ, "remote": remote})
    return out[:MAX_FIELDS * 3]


# --- PostgreSQL -------------------------------------------------------------------------------

PG_TYPES = {
    "smallint": "integer", "integer": "integer", "bigint": "integer",
    "real": "decimal", "double precision": "decimal", "numeric": "decimal", "money": "decimal",
    "boolean": "boolean", "date": "date",
    "timestamp without time zone": "timestamp", "timestamp with time zone": "timestamp",
    "text": "text", "character varying": "text", "character": "text", "uuid": "text", "citext": "text",
    "USER-DEFINED": "text", "inet": "text",
}


class Postgres:
    def __init__(self, spec: DbSpec, secrets: dict, allow_private: bool):
        self.spec, self.secrets, self.allow_private = spec, secrets, allow_private

    def conninfo(self, paths: dict, addr: str) -> str:
        from psycopg.conninfo import make_conninfo
        return make_conninfo(
            host=self.spec.host, hostaddr=addr, port=self.spec.port_or_default, dbname=self.spec.database,
            user=self.spec.user, password=self.secrets["password"],
            sslmode="verify-full", sslrootcert=paths.get("ca_cert", "system"),
            **({"sslcert": paths["client_cert"], "sslkey": paths["client_key"]} if paths.get("client_cert") else {}),
            ssl_min_protocol_version="TLSv1.2", connect_timeout=CONNECT_TIMEOUT_S,
            application_name="pamoq (read-only)",
            options=f"-c default_transaction_read_only=on -c statement_timeout={STATEMENT_TIMEOUT_MS} "
                    f"-c idle_in_transaction_session_timeout={STATEMENT_TIMEOUT_MS}")

    @contextlib.asynccontextmanager
    async def connect(self):
        import psycopg
        addrs = await asyncio.to_thread(check_host, self.spec.host, self.allow_private)
        with tls_files(self.secrets) as paths:
            try:
                conn = await psycopg.AsyncConnection.connect(self.conninfo(paths, addrs[0]))
            except psycopg.OperationalError as e:
                raise tls_error(e, self.spec.host) or _pg_error(e, self.spec) from None
        try:
            await conn.set_read_only(True)
            yield conn
        finally:
            await conn.close()

    async def check_read_only(self, allow_replication: bool = False) -> None:
        """allow_replication: a replica that follows the change log needs the REPLICATION attribute.
        It lets the account read the change feed and manage replication slots, but not change data."""
        async with self.connect() as conn:
            r = await (await conn.execute(
                "SELECT rolsuper, rolcreaterole, rolcreatedb, rolreplication AND NOT %s, rolbypassrls "
                "FROM pg_roles WHERE rolname = current_user", (allow_replication,))).fetchone()
            if r and any(r):
                raise DbError("This account is a superuser or can create roles or databases. Create a dedicated "
                              "read-only account for pamoq (see the guide) and use that instead.")
            writable = await (await conn.execute(
                "SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE c.relkind IN ('r','p','v','m','f') AND n.nspname NOT IN ('pg_catalog','information_schema') "
                "AND n.nspname NOT LIKE 'pg\\_%' AND (has_table_privilege(c.oid, 'INSERT') OR "
                "has_table_privilege(c.oid, 'UPDATE') OR has_table_privilege(c.oid, 'DELETE') OR "
                "has_table_privilege(c.oid, 'TRUNCATE')) LIMIT 5")).fetchall()
            if writable:
                raise DbError("This account can change data (for example in " + ", ".join(w[0] for w in writable[:3]) +
                              "). pamoq only connects with read-only accounts: grant it SELECT only (see the guide).")
            creates = await (await conn.execute(
                "SELECT nspname FROM pg_namespace WHERE nspname NOT IN ('pg_catalog','information_schema') "
                "AND nspname NOT LIKE 'pg\\_%' AND has_schema_privilege(oid, 'CREATE') LIMIT 5")).fetchall()
            if creates:
                schemas = ", ".join(c[0] for c in creates)
                raise DbError(f"This account can create tables in {schemas}. Remove that with "
                              f"REVOKE CREATE ON SCHEMA {creates[0][0]} FROM PUBLIC, {self.spec.user}; "
                              "and try again (see the guide).")
            if (await (await conn.execute("SELECT has_database_privilege(current_database(), 'CREATE')")).fetchone())[0]:
                raise DbError("This account can create schemas in the database. Run REVOKE CREATE ON DATABASE "
                              f"{self.spec.database} FROM PUBLIC, {self.spec.user}; and try again.")

    async def tables(self) -> list[TableInfo]:
        async with self.connect() as conn:
            rows = await (await conn.execute(
                "SELECT c.relname, CASE WHEN c.reltuples < 0 THEN -1 ELSE c.reltuples::bigint END FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = %s "
                "AND c.relkind IN ('r','p','v','m','f') AND has_table_privilege(c.oid, 'SELECT') ORDER BY 1",
                (self.spec.schema_name,))).fetchall()
            cols = await (await conn.execute(
                "SELECT table_name, column_name, data_type FROM information_schema.columns "
                "WHERE table_schema = %s ORDER BY table_name, ordinal_position", (self.spec.schema_name,))).fetchall()
        by_table: dict[str, list] = {}
        for t, c, typ in cols:
            by_table.setdefault(t, []).append((c, PG_TYPES.get(typ)))
        return [TableInfo(t, int(n), _columns(by_table.get(t, []))) for t, n in rows]

    async def run_many(self, queries: list[str], explain: bool = False) -> list[Result | str]:
        import psycopg
        out: list[Result | str] = []
        async with self.connect() as conn, conn.transaction(force_rollback=True):
                for q in queries:
                    started = time.perf_counter()
                    try:
                        async with conn.transaction():
                            cur = await conn.execute(("EXPLAIN " if explain else "") + q)
                            rows = await cur.fetchmany(5000) if cur.description else []
                            desc = cur.description or []
                    except psycopg.Error as e:
                        out.append((e.diag.message_primary if e.diag else None) or e.__class__.__name__)
                        continue
                    data = [[_value(v) for v in r] for r in rows]
                    out.append(Result(columns=[d.name for d in desc],
                                      types=[_pg_kind(d.type_code, [r[i] for r in rows[:50]]) for i, d in enumerate(desc)],
                                      rows=data, sql=q, ms=int((time.perf_counter() - started) * 1000)))
        return out


def _pg_kind(code: int, sample: list) -> str:
    if code in (20, 21, 23, 700, 701, 1700, 790):
        return "number"
    if code in (1082, 1114, 1184):
        return "date"
    return _kind(sample) if code == 0 else "text"


def _pg_error(e: Exception, spec: DbSpec) -> DbError:
    text = str(e)
    if "password authentication failed" in text or "authentication failed" in text:
        return DbError("The database didn't accept that user name and password.")
    if "does not exist" in text and "database" in text:
        return DbError(f"There is no database called {spec.database} on that server.")
    if "timeout" in text.lower() or "could not connect" in text or "Connection refused" in text:
        return DbError(f"Couldn't reach {spec.host}:{spec.port_or_default}. Check the address and that the "
                       "database accepts connections from pamoq's address (see the guide).")
    if "no pg_hba.conf entry" in text:
        return DbError("The database refused pamoq's address. Allow it in the server's access rules (pg_hba.conf "
                       "or the cloud firewall), with SSL required.")
    return DbError(f"Couldn't connect: {text.splitlines()[0][:200]}")


# --- MySQL / MariaDB ----------------------------------------------------------------------------

MYSQL_TYPES = {
    "tinyint": "integer", "smallint": "integer", "mediumint": "integer", "int": "integer", "integer": "integer",
    "bigint": "integer", "decimal": "decimal", "numeric": "decimal", "float": "decimal", "double": "decimal",
    "date": "date", "datetime": "timestamp", "timestamp": "timestamp",
    "char": "text", "varchar": "text", "text": "text", "tinytext": "text", "mediumtext": "text",
    "longtext": "text", "enum": "text", "set": "text", "year": "integer", "bit": "boolean", "boolean": "boolean",
}
MYSQL_READ_PRIVILEGES = {"SELECT", "SHOW VIEW", "USAGE", "SHOW DATABASES"}


class MySQL:
    def __init__(self, spec: DbSpec, secrets: dict, allow_private: bool):
        self.spec, self.secrets, self.allow_private = spec, secrets, allow_private

    def _connect(self):
        import pymysql
        addrs = check_host(self.spec.host, self.allow_private)
        internal_ips = {ip for h in internal_hosts() for ip in _quiet_resolve(h)}
        with tls_files(self.secrets) as paths:
            ctx = ssl_context(self.secrets, paths)
            try:
                conn = pymysql.connect(
                    host=self.spec.host, port=self.spec.port_or_default, user=self.spec.user,
                    password=self.secrets["password"], database=self.spec.database, ssl=ctx,
                    connect_timeout=CONNECT_TIMEOUT_S, read_timeout=STATEMENT_TIMEOUT_MS // 1000 + 5,
                    write_timeout=30, local_infile=False, autocommit=False, charset="utf8mb4",
                    client_flag=0, program_name="pamoq-readonly")
            except pymysql.err.OperationalError as e:
                raise tls_error(e, self.spec.host) or _mysql_error(e, self.spec) from None
            except (ssl.SSLError, OSError) as e:
                raise tls_error(e, self.spec.host) or DbError(f"Couldn't connect securely: {e}") from None
        # The address actually connected to must be one that was checked (no DNS tricks in between)
        peer = conn._sock.getpeername()[0] if getattr(conn, "_sock", None) else None
        if peer and peer not in addrs:
            try:
                check_address(peer, self.allow_private, internal_ips)
            except DbError:
                conn.close()
                raise
        if not conn.get_proto_info() or conn._sock is None or not isinstance(conn._sock, ssl.SSLSocket):
            conn.close()
            raise DbError("The connection wasn't encrypted, so pamoq closed it. Turn on TLS on the database.")
        with conn.cursor() as cur:
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            for stmt in (f"SET SESSION max_execution_time = {STATEMENT_TIMEOUT_MS}",       # MySQL
                         f"SET SESSION max_statement_time = {STATEMENT_TIMEOUT_MS / 1000}"):  # MariaDB
                try:
                    cur.execute(stmt)
                except pymysql.err.MySQLError:
                    pass
        return conn

    def _grants(self, cur, using: list[str] | None = None) -> list[str]:
        if using:
            cur.execute("SHOW GRANTS FOR CURRENT_USER() USING " + ", ".join(using))
        else:
            cur.execute("SHOW GRANTS FOR CURRENT_USER()")
        return [r[0] for r in cur.fetchall()]

    def _check_read_only(self) -> None:
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                grants = self._grants(cur)
                roles = [m.group(0) for g in grants if not g.upper().startswith("GRANT PROXY")
                         for m in [re.match(r"GRANT\s+(`[^`]+`@`[^`]*`(?:\s*,\s*`[^`]+`@`[^`]*`)*)\s+TO", g)] if m]
                if roles:
                    names = re.findall(r"`[^`]+`@`[^`]*`", " ".join(roles))
                    grants = self._grants(cur, names)
        finally:
            conn.close()
        bad = set()
        for g in grants:
            if g.upper().startswith("GRANT PROXY"):
                bad.add("PROXY")
                continue
            m = re.match(r"GRANT\s+(.+?)\s+ON\s+", g, re.IGNORECASE)
            if not m:
                continue
            for p in re.split(r",\s*(?![^()]*\))", m.group(1)):
                p = re.sub(r"\s*\(.*\)", "", p).strip().upper()
                if p and p not in MYSQL_READ_PRIVILEGES:
                    bad.add(p)
            if re.search(r"WITH GRANT OPTION", g, re.IGNORECASE):
                bad.add("GRANT OPTION")
        if bad:
            raise DbError("This account can do more than read (" + ", ".join(sorted(bad))[:120] + "). pamoq only "
                          "connects with read-only accounts: create one with SELECT only (see the guide).")

    def _tables(self) -> list[TableInfo]:
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT TABLE_NAME, COALESCE(TABLE_ROWS, 0) FROM information_schema.TABLES "
                            "WHERE TABLE_SCHEMA = %s ORDER BY 1", (self.spec.database,))
                tables = cur.fetchall()
                cur.execute("SELECT TABLE_NAME, COLUMN_NAME, DATA_TYPE, COLUMN_TYPE FROM information_schema.COLUMNS "
                            "WHERE TABLE_SCHEMA = %s ORDER BY TABLE_NAME, ORDINAL_POSITION", (self.spec.database,))
                cols = cur.fetchall()
        finally:
            conn.close()
        by_table: dict[str, list] = {}
        for t, c, typ, full in cols:
            kind = "boolean" if str(full).lower().startswith("tinyint(1)") else MYSQL_TYPES.get(str(typ).lower())
            by_table.setdefault(t, []).append((c, kind))
        return [TableInfo(t, int(n), _columns(by_table.get(t, []))) for t, n in tables]

    def _run_many(self, queries: list[str], explain: bool) -> list[Result | str]:
        import pymysql
        conn = self._connect()
        out: list[Result | str] = []
        try:
            for q in queries:
                started = time.perf_counter()
                try:
                    with conn.cursor() as cur:
                        cur.execute("START TRANSACTION READ ONLY")
                        try:
                            cur.execute(("EXPLAIN " if explain else "") + q)
                            rows = cur.fetchmany(5000) if cur.description else []
                            desc = cur.description or []
                        finally:
                            conn.rollback()
                except pymysql.err.MySQLError as e:
                    out.append(str(e.args[1]) if len(e.args) > 1 else str(e))
                    continue
                out.append(Result(columns=[d[0] for d in desc],
                                  types=[_mysql_kind(d[1], [r[i] for r in rows[:50]]) for i, d in enumerate(desc)],
                                  rows=[[_value(v) for v in r] for r in rows], sql=q,
                                  ms=int((time.perf_counter() - started) * 1000)))
        finally:
            conn.close()
        return out

    async def check_read_only(self, allow_replication: bool = False) -> None:
        await asyncio.to_thread(self._check_read_only)

    async def tables(self) -> list[TableInfo]:
        return await asyncio.to_thread(self._tables)

    async def run_many(self, queries: list[str], explain: bool = False) -> list[Result | str]:
        return await asyncio.to_thread(self._run_many, queries, explain)


def _mysql_kind(code: int, sample: list) -> str:
    if code in (0, 1, 2, 3, 4, 5, 8, 9, 13, 246):
        return "number"
    if code in (7, 10, 12, 14):
        return "date"
    return "text"


def _mysql_error(e: Exception, spec: DbSpec) -> DbError:
    code = e.args[0] if e.args else 0
    if code == 1045:
        return DbError("The database didn't accept that user name and password.")
    if code == 1049:
        return DbError(f"There is no database called {spec.database} on that server.")
    if code in (2003, 2013):
        return DbError(f"Couldn't reach {spec.host}:{spec.port_or_default}. Check the address and that the "
                       "database accepts connections from pamoq's address (see the guide).")
    return DbError(f"Couldn't connect: {e.args[1] if len(e.args) > 1 else e}"[:200])


# --- MongoDB ----------------------------------------------------------------------------------

# What MongoDB's built-in "read" role allows. Any other action (insert, update, remove, createIndex,
# dropCollection…) means the account can change something, and pamoq won't use it.
MONGO_READ_ACTIONS = {"find", "listCollections", "listIndexes", "collStats", "dbStats", "killCursors",
                      "changeStream", "dbHash", "listSearchIndexes", "planCacheRead", "indexStats",
                      "listDatabases", "connPoolStats", "serverStatus"}


class Mongo:
    def __init__(self, spec: DbSpec, secrets: dict, allow_private: bool):
        self.spec, self.secrets, self.allow_private = spec, secrets, allow_private

    def _seeds(self) -> tuple[list[tuple[str, int]], dict]:
        """Hosts to connect to. For mongodb+srv addresses pamoq looks up the SRV and TXT records itself,
        so every real server address is checked before any credentials are sent."""
        if not self.spec.srv:
            check_host(self.spec.host, self.allow_private)
            return [(self.spec.host, self.spec.port_or_default)], {}
        import dns.resolver
        try:
            answers = dns.resolver.resolve(f"_mongodb._tcp.{self.spec.host}", "SRV", lifetime=CONNECT_TIMEOUT_S)
        except Exception:  # noqa: BLE001
            raise DbError(f"Couldn't find the MongoDB servers for {self.spec.host}. Check the address.") from None
        parent = self.spec.host.split(".", 1)[1] if "." in self.spec.host else self.spec.host
        seeds = []
        for a in answers:
            target = str(a.target).rstrip(".").lower()
            if not target.endswith("." + parent):     # same rule MongoDB drivers apply
                raise DbError("The MongoDB address lists servers outside its own domain, so pamoq won't use it.")
            check_host(target, self.allow_private)
            seeds.append((target, int(a.port)))
        options = {}
        try:
            for txt in dns.resolver.resolve(self.spec.host, "TXT", lifetime=CONNECT_TIMEOUT_S):
                for part in b"".join(txt.strings).decode().split("&"):
                    k, _, v = part.partition("=")
                    if k in ("replicaSet", "authSource", "loadBalanced"):
                        options[k] = v
        except Exception:  # noqa: BLE001, S110 - TXT records are optional
            pass
        return seeds, options

    def _client(self, paths: dict):
        from pymongo import MongoClient
        seeds, options = self._seeds()
        kwargs = {
            "host": [f"{h}:{p}" for h, p in seeds], "username": self.spec.user, "password": self.secrets["password"],
            "authSource": self.spec.auth_source or options.get("authSource") or "admin",
            "tls": True, "tlsAllowInvalidCertificates": False, "tlsAllowInvalidHostnames": False,
            "serverSelectionTimeoutMS": CONNECT_TIMEOUT_S * 1000, "connectTimeoutMS": CONNECT_TIMEOUT_S * 1000,
            "socketTimeoutMS": STATEMENT_TIMEOUT_MS + 5000, "readPreference": "secondaryPreferred",
            "retryWrites": False, "appname": "pamoq-readonly"}
        if options.get("replicaSet"):
            kwargs["replicaSet"] = options["replicaSet"]
        if paths.get("ca_cert"):
            kwargs["tlsCAFile"] = paths["ca_cert"]
        if paths.get("client_both"):
            kwargs["tlsCertificateKeyFile"] = paths["client_both"]
        return MongoClient(**{k: v for k, v in kwargs.items() if v is not None})

    @contextlib.contextmanager
    def connect(self):
        from pymongo.errors import PyMongoError
        with tls_files(self.secrets) as paths:
            client = self._client(paths)
            try:
                db = client[self.spec.database]
                try:
                    db.command("ping")
                except PyMongoError as e:
                    raise tls_error(e, self.spec.host) or _mongo_error(e, self.spec) from None
                yield db
            finally:
                client.close()

    def _check_read_only(self) -> None:
        with self.connect() as db:
            status = db.command({"connectionStatus": 1, "showPrivileges": True})
        info = status.get("authInfo", {})
        actions = {a for p in info.get("authenticatedUserPrivileges", []) for a in p.get("actions", [])}
        roles = {r.get("role") for r in info.get("authenticatedUserRoles", [])}
        if not info.get("authenticatedUsers"):
            raise DbError("pamoq couldn't sign in to MongoDB with that account.")
        bad = sorted(actions - MONGO_READ_ACTIONS)
        if bad or roles & {"root", "dbOwner", "readWrite", "readWriteAnyDatabase", "dbAdmin", "userAdmin",
                           "clusterAdmin", "atlasAdmin"}:
            what = ", ".join(bad[:6]) or ", ".join(sorted(roles))
            raise DbError(f"This account can do more than read ({what}). pamoq only connects with read-only "
                          "accounts: create one with the read role only (see the guide).")

    def _tables(self) -> list[TableInfo]:
        out = []
        with self.connect() as db:
            names = sorted(n for n in db.list_collection_names(filter={"type": "collection"}) if not n.startswith("system."))
            for n in names[:MAX_TABLES]:
                coll = db[n]
                docs = list(coll.aggregate([{"$sample": {"size": MONGO_SAMPLE}}], maxTimeMS=STATEMENT_TIMEOUT_MS))
                out.append(TableInfo(n, coll.estimated_document_count(maxTimeMS=STATEMENT_TIMEOUT_MS),
                                     mongo_columns(docs)))
        return out

    def _run_many(self, pipelines: list[mongosql.Pipeline | str]) -> list[Result | str]:
        from pymongo.errors import PyMongoError
        out: list[Result | str] = []
        with self.connect() as db:
            for p in pipelines:
                if isinstance(p, str):           # a translation error, passed through
                    out.append(p)
                    continue
                started = time.perf_counter()
                try:
                    mongosql.validate(p.stages)
                    docs = list(db[p.collection].aggregate(p.stages, maxTimeMS=STATEMENT_TIMEOUT_MS, allowDiskUse=False))
                except (PyMongoError, mongosql.Unsupported) as e:
                    out.append(str(e).split(", full error")[0][:300])
                    continue
                rows = [[d.get(f) for f in p.fields] for d in docs]
                out.append(Result(columns=p.columns,
                                  types=[_kind([r[i] for r in rows[:50]]) for i in range(len(p.fields))],
                                  rows=[[_value(v) for v in r] for r in rows], sql=str(p.stages)[:2000],
                                  ms=int((time.perf_counter() - started) * 1000)))
        return out

    async def check_read_only(self, allow_replication: bool = False) -> None:
        await asyncio.to_thread(self._check_read_only)

    async def tables(self) -> list[TableInfo]:
        return await asyncio.to_thread(self._tables)

    async def run_many(self, pipelines: list, explain: bool = False) -> list[Result | str]:
        if explain:     # a pipeline that translated and validated is as far as a dry run can check
            return [p if isinstance(p, str) else Result() for p in pipelines]
        return await asyncio.to_thread(self._run_many, pipelines)


def mongo_columns(docs: list[dict]) -> list[dict]:
    """Fields seen in sampled documents, nested ones as dotted paths, with the type most values have."""
    seen: dict[str, dict[str, int]] = {}
    order: list[str] = []

    def walk(d: dict, prefix: str, depth: int):
        for k, v in d.items():
            if k == "_id" and not prefix:
                continue
            path = f"{prefix}{k}"
            if isinstance(v, dict) and depth < 3:
                walk(v, path + ".", depth + 1)
                continue
            kind = _mongo_type(v)
            if kind is None:
                continue
            if path not in seen:
                seen[path] = {}
                order.append(path)
            seen[path][kind] = seen[path].get(kind, 0) + 1

    for d in docs:
        walk(d, "", 0)
    cols, used = [], set()
    for path in order[:MAX_FIELDS]:
        counts = seen[path]
        kind = max(counts, key=counts.get)
        if kind in ("integer", "decimal") and "decimal" in counts:
            kind = "decimal"
        name = safe_identifier(path.replace(".", "_"), used, fallback="field")
        cols.append({"name": name, "label": path.replace(".", " ").replace("_", " "), "type": kind,
                     "remote": path, "path": path})
    return cols


def _mongo_type(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, int):
        return "integer"
    if isinstance(v, float):
        return "decimal"
    if isinstance(v, dt.datetime):
        return "timestamp"
    if isinstance(v, str):
        return "text"
    try:
        from bson import Decimal128, ObjectId
        if isinstance(v, Decimal128):
            return "decimal"
        if isinstance(v, ObjectId):
            return "text"
    except ImportError:   # pragma: no cover
        pass
    return None            # arrays, binary: not analysed


def _mongo_error(e: Exception, spec: DbSpec) -> DbError:
    text = str(e)
    if "Authentication failed" in text or "auth failed" in text.lower():
        return DbError("MongoDB didn't accept that user name and password (check the auth database too).")
    if "timed out" in text.lower() or "No servers" in text or "ServerSelectionTimeout" in text:
        return DbError(f"Couldn't reach {spec.host}. Check the address and that MongoDB allows pamoq's address "
                       "(Network Access in Atlas).")
    return DbError(f"Couldn't connect: {text.split(', Timeout')[0][:200]}")


def engine_for(config: dict, secrets: dict, allow_private: bool):
    spec = spec_of(config)
    return {"postgres": Postgres, "mysql": MySQL, "mongodb": Mongo}[spec.engine](spec, secrets, allow_private)
