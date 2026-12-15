"""Loopback Supabase management API with a small in-memory SQL fixture."""
import re
import sqlite3
from contextlib import closing

REF = "atlasqzxvbfkpmcnhjrw"
ORG = dict(id="atlasorg", name="Atlas", plan="free", allowed_release_channels=[],
           opt_in_tags=[])
PROJECT = dict(id=REF, ref=REF, organization_id=ORG["id"], organization_slug=ORG["id"],
               name="Atlas", status="ACTIVE_HEALTHY", region="eu-west-2",
               created_at="2026-04-01T10:00:00Z")
SCHEMA = {
    "products": {"sku": "text", "name": "text", "price": "numeric", "stock": "integer"},
    "orders": {"id": "integer", "city": "text", "total": "numeric", "status": "text"},
}


def config(url):
    return {"SUPABASE_ACCESS_TOKEN": "sbp_local_atlas_fixture"}


def args(url):
    return ["--api-url", url, "--content-api-url", url]


def seed():
    return {
        "products": [
            dict(sku="H1", name="Headphones", price=45.50, stock=12),
            dict(sku="R2", name="Radio", price=32.00, stock=4),
            dict(sku="L3", name="Lamp", price=18.75, stock=23),
        ],
        "orders": [
            dict(id=101, city="Leeds", total=45.50, status="paid"),
            dict(id=102, city="York", total=32.00, status="pending"),
            dict(id=103, city="Leeds", total=37.50, status="paid"),
            dict(id=104, city="York", total=64.00, status="paid"),
            dict(id=105, city="Leeds", total=18.75, status="pending"),
            dict(id=106, city="York", total=83.00, status="paid"),
        ],
    }


def describe(state):
    tables = []
    for oid, (table, schema) in enumerate(SCHEMA.items(), start=16401):
        columns = []
        for pos, (name, kind) in enumerate(schema.items(), start=1):
            columns.append(dict(
                table_id=oid, schema="public", table=table, id=f"{oid}.{pos}",
                ordinal_position=pos, name=name, default_value=None, data_type=kind,
                format="int4" if kind == "integer" else kind, is_identity=False,
                identity_generation=None, is_generated=False, is_nullable=False,
                is_updatable=True, is_unique=pos == 1, enums=[], check=None, comment=None))
        key = dict(schema="public", table_name=table, name=columns[0]["name"], table_id=oid)
        tables.append(dict(
            id=oid, schema="public", name=table, rls_enabled=True, rls_forced=False,
            replica_identity="DEFAULT", bytes=8192, size="8192 bytes",
            live_rows_estimate=len(state[table]), dead_rows_estimate=0, comment=None,
            columns=columns, primary_keys=[key], relationships=[]))
    return tables


def load(db, state):
    db.row_factory = sqlite3.Row
    db.executescript("""
        ATTACH ':memory:' AS public;
        ATTACH ':memory:' AS information_schema;
        CREATE TABLE public.products(sku TEXT PRIMARY KEY,name TEXT NOT NULL,
            price REAL NOT NULL,stock INTEGER NOT NULL CHECK(typeof(stock)='integer'));
        CREATE TABLE public.orders(id INTEGER PRIMARY KEY,city TEXT NOT NULL,
            total REAL NOT NULL,status TEXT NOT NULL);
        CREATE TABLE information_schema.tables(table_schema TEXT, table_name TEXT, table_type TEXT);
        CREATE TABLE information_schema.columns(table_schema TEXT, table_name TEXT, column_name TEXT,
            data_type TEXT, ordinal_position INTEGER, is_nullable TEXT, udt_name TEXT);
    """)
    for meta in describe(state):
        table = meta["name"]
        db.executemany(f"INSERT INTO public.{table} VALUES(?,?,?,?)",
                       [[row[k] for k in SCHEMA[table]] for row in state[table]])
        db.execute("INSERT INTO information_schema.tables VALUES('public',?,'BASE TABLE')", (table,))
        for col in meta["columns"]:
            db.execute("INSERT INTO information_schema.columns VALUES('public',?,?,?,?,'NO',?)",
                       (table, col["name"], col["data_type"], col["ordinal_position"], col["format"]))
    db.commit()


def execute(body, state):
    sql = body["query"]
    params = body.get("parameters") or []
    if "columns.table_id = tables.id" in sql and "array_agg(row_to_json" in sql:
        if ("public" in params) == ("schema not in" in sql):
            return []
        return describe(state)
    if "pg_available_extensions" in sql:
        return []

    # Accommodate common PostgreSQL syntax used for these two tables.
    sql = re.sub(r"::(?:integer|int|bigint|numeric|decimal|text|float|real)\b", "", sql, flags=re.I)
    sql = re.sub(r"\bilike\b", "LIKE", sql, flags=re.I)

    def authorize(action, table, column, schema, source):
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ and table in ("products", "orders", "tables", "columns"):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_FUNCTION and column not in ("load_extension", "readfile", "writefile"):
            return sqlite3.SQLITE_OK
        if (action == sqlite3.SQLITE_UPDATE and not body.get("read_only")
                and (schema, table, column) == ("public", "products", "stock")):
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    with closing(sqlite3.connect(":memory:", isolation_level=None)) as db:
        load(db, state)
        db.set_authorizer(authorize)
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1000000)
        budget = iter(range(100))
        db.set_progress_handler(lambda: next(budget, None) is None, 1000)
        cursor = db.execute(sql, params)
        rows = [dict(row) for row in cursor.fetchmany(1000)]
        state["products"] = [dict(r) for r in db.execute("SELECT * FROM public.products")]
        return rows


def handle(method, path, q, body, state):
    if not state:
        state.update(seed())
    path = path.rstrip("/")
    if not path and method == "GET":
        if "schema" in q.get("query", ""):
            return {"data": {"schema": (
                "type Query { schema: String! searchDocs(query: String!, limit: Int): Results } "
                "type Results { nodes: [Document!]! } "
                "type Document { title: String! href: String! content: String! }")}}
        return {"data": {"searchDocs": {"nodes": []}}}
    if method == "GET":
        routes = {
            "/v1/projects": [PROJECT], "/v1/projects/" + REF: PROJECT,
            "/v1/organizations": [ORG], "/v1/organizations/" + ORG["id"]: ORG,
            f"/v1/projects/{REF}/database/migrations": [],
        }
        if path in routes:
            return routes[path]
    if method == "POST" and path == f"/v1/projects/{REF}/database/query":
        try:
            return execute(body, state)
        except (sqlite3.Error, ValueError, TypeError, KeyError) as exc:
            return 400, {"message": str(exc)}
    return 404, {"message": "Project or resource not found"}
