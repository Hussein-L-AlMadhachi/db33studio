"""SQLite engine behaviour: tree, table data, structure and scripts."""

from datetime import datetime
from decimal import Decimal

import pytest

from db33studio.engines.base import EngineError, jsonify_value, split_statements

STATUSES = ("paid", "pending", "cancelled")


async def test_tree_lists_tables_views_and_stats(sqlite_engine):
    tree = await sqlite_engine.tree()

    assert tree.engine == "sqlite"
    assert tree.database == "target.db"
    assert tree.server_version.startswith("SQLite ")
    assert len(tree.schemas) == 1

    schema = tree.schemas[0]
    assert schema.name == "main"

    kinds = {table.name: table.kind for table in schema.tables}
    assert kinds["customers"] == "table"
    assert kinds["orders"] == "table"
    assert kinds["daily_revenue"] == "view"
    assert tree.stats["tables"] == 2
    assert tree.stats["views"] == 1
    assert tree.stats["enums"] == 0
    assert tree.stats["size_bytes"] and tree.stats["size_bytes"] > 0


async def test_table_data_exposes_pk_fk_and_total(sqlite_engine):
    page = await sqlite_engine.table_data(None, "orders", limit=5)

    columns = {column.name: column for column in page.columns}
    assert columns["id"].is_primary_key is True
    assert columns["customer_id"].is_foreign_key is True
    assert columns["customer_id"].references == "customers.id"
    assert columns["status"].nullable is False
    assert columns["notes"].nullable is True

    assert page.total_rows == 40
    assert page.limit == 5
    assert len(page.rows) == 5


async def test_table_data_defaults_to_primary_key_order(sqlite_engine):
    page = await sqlite_engine.table_data(None, "orders", limit=3)
    assert [row["id"] for row in page.rows] == [1, 2, 3]

    explicit = await sqlite_engine.table_data(
        None, "orders", order_by="id DESC", limit=3
    )
    assert [row["id"] for row in explicit.rows] == [40, 39, 38]


async def test_table_data_paging_and_filter(sqlite_engine):
    page = await sqlite_engine.table_data(None, "orders", limit=10, offset=35)
    assert [row["id"] for row in page.rows] == [36, 37, 38, 39, 40]
    assert page.offset == 35
    assert page.total_rows == 40

    filtered = await sqlite_engine.table_data(
        None, "orders", where="status = 'paid'", limit=100
    )
    expected = sum(1 for index in range(1, 41) if STATUSES[index % 3] == "paid")
    assert filtered.total_rows == expected
    assert len(filtered.rows) == expected
    assert all(row["status"] == "paid" for row in filtered.rows)


async def test_table_data_clamps_limit_and_offset(sqlite_engine):
    page = await sqlite_engine.table_data(None, "orders", limit=10**6)
    assert page.limit == 1000
    assert len(page.rows) == 40

    negative = await sqlite_engine.table_data(None, "orders", limit=0, offset=-5)
    assert negative.limit == 1
    assert negative.offset == 0
    assert len(negative.rows) == 1


async def test_table_data_jsonifies_blobs_and_nulls(sqlite_engine):
    page = await sqlite_engine.table_data(None, "customers", where="id = 1")
    row = page.rows[0]
    assert row["avatar"] == "0x000102ff"
    assert row["balance"] == 1.5

    nulls = await sqlite_engine.table_data(None, "orders", where="id = 4")
    assert nulls.rows[0]["notes"] is None

    null_city = await sqlite_engine.table_data(None, "customers", where="id = 3")
    assert null_city.rows[0]["city"] is None


async def test_table_data_rejects_bad_identifiers(sqlite_engine):
    with pytest.raises(EngineError) as bad_table:
        await sqlite_engine.table_data(None, "orders; DROP TABLE orders")
    assert bad_table.value.code == "BadRequest"

    with pytest.raises(EngineError) as missing_table:
        await sqlite_engine.table_data(None, "no_such_table")
    assert missing_table.value.code == "QueryFailed"
    assert "no such table" in missing_table.value.message


async def test_table_structure_columns_constraints_indexes_and_fks(sqlite_engine):
    structure = await sqlite_engine.table_structure(None, "orders")

    assert structure["ddl"] is not None
    assert "CREATE TABLE orders" in structure["ddl"]

    columns = {column["name"]: column for column in structure["columns"]}
    assert columns["id"]["is_primary_key"] is True
    assert columns["customer_id"]["is_foreign_key"] is True
    # SQLite does not index a foreign key automatically; the composite index
    # on (status, created_at) is the only one this table declares.
    assert columns["customer_id"]["is_indexed"] is False
    assert columns["status"]["is_indexed"] is True
    assert columns["status"]["check"] is not None
    assert "status IN" in columns["status"]["check"]

    kinds = {constraint["kind"] for constraint in structure["constraints"]}
    assert {"PRIMARY KEY", "FOREIGN KEY", "CHECK"} <= kinds

    indexes = {index["name"]: index for index in structure["indexes"]}
    assert "idx_orders_status_created" in indexes
    assert indexes["idx_orders_status_created"]["method"] == "btree"
    assert indexes["idx_orders_status_created"]["unique"] is False
    assert "CREATE INDEX" in indexes["idx_orders_status_created"]["definition"]
    assert indexes["idx_orders_status_created"]["size_bytes"] is None

    outgoing = structure["foreign_keys"]["outgoing"]
    assert len(outgoing) == 1
    assert outgoing[0]["columns"] == ["customer_id"]
    assert outgoing[0]["references_table"] == "customers"
    assert outgoing[0]["references_columns"] == ["id"]
    assert outgoing[0]["on_delete"] == "CASCADE"

    incoming = structure["foreign_keys"]["incoming"]
    assert incoming == []

    customers = await sqlite_engine.table_structure(None, "customers")
    customer_kinds = {constraint["kind"] for constraint in customers["constraints"]}
    assert "UNIQUE" in customer_kinds
    customer_incoming = customers["foreign_keys"]["incoming"]
    assert [item["table"] for item in customer_incoming] == ["orders"]
    assert customer_incoming[0]["columns"] == ["customer_id"]
    assert any(
        index["name"].startswith("sqlite_autoindex")
        for index in customers["indexes"]
    )


async def test_table_structure_unknown_table(sqlite_engine):
    with pytest.raises(EngineError) as error:
        await sqlite_engine.table_structure(None, "missing")
    assert error.value.code == "QueryFailed"
    assert "no such table" in error.value.message


async def test_run_sql_single_select(sqlite_engine):
    results = await sqlite_engine.run_sql("SELECT id, name FROM customers WHERE id = 1")

    assert len(results) == 1
    statement = results[0]
    assert statement.command == "SELECT"
    assert [column["name"] for column in statement.columns] == ["id", "name"]
    assert statement.rows == [{"id": 1, "name": "Customer 01"}]
    assert statement.row_count == 1
    assert statement.truncated is False


async def test_run_sql_multiple_statements(sqlite_engine):
    results = await sqlite_engine.run_sql(
        "SELECT count(*) AS n FROM orders; SELECT 2 AS two;"
    )

    assert len(results) == 2
    assert results[0].rows == [{"n": 40}]
    assert results[1].rows == [{"two": 2}]


async def test_run_sql_non_row_statement(sqlite_engine):
    results = await sqlite_engine.run_sql(
        "UPDATE orders SET notes = notes WHERE id = 1"
    )

    assert len(results) == 1
    assert results[0].columns == []
    assert results[0].rows == []
    assert results[0].row_count == 1
    assert results[0].command == "UPDATE"


async def test_run_sql_truncates_rows(sqlite_engine):
    results = await sqlite_engine.run_sql("SELECT id FROM orders ORDER BY id", limit=5)

    assert results[0].row_count == 5
    assert results[0].truncated is True


async def test_run_sql_reports_sqlite_errors(sqlite_engine):
    with pytest.raises(EngineError) as error:
        await sqlite_engine.run_sql("SELECT * FROM missing_table")

    assert error.value.code == "QueryFailed"
    assert "no such table" in error.value.message


async def test_run_sql_rejects_empty_script(sqlite_engine):
    with pytest.raises(EngineError) as error:
        await sqlite_engine.run_sql("   ;  ")
    assert error.value.code == "BadRequest"


def test_split_statements_edge_cases():
    assert split_statements("") == []
    assert split_statements("  ; ;; ") == []

    assert split_statements("SELECT 1; SELECT 2;") == ["SELECT 1", "SELECT 2"]

    quoted = split_statements("INSERT INTO t VALUES ('a;b'); SELECT 1")
    assert quoted == ["INSERT INTO t VALUES ('a;b')", "SELECT 1"]

    doubled = split_statements("SELECT 'it''s; fine'; SELECT 2")
    assert doubled == ["SELECT 'it''s; fine'", "SELECT 2"]

    line_comment = split_statements("SELECT 1 -- trailing ; comment\n; SELECT 2")
    assert line_comment == ["SELECT 1 -- trailing ; comment", "SELECT 2"]

    block_comment = split_statements("/* a; b */ SELECT 1;;")
    assert block_comment == ["/* a; b */ SELECT 1"]

    dollar = split_statements(
        "DO $$ BEGIN RAISE NOTICE 'a;b'; END $$; SELECT 1;"
    )
    assert dollar == ["DO $$ BEGIN RAISE NOTICE 'a;b'; END $$", "SELECT 1"]

    tagged = split_statements("SELECT $tag$ a; b $tag$; SELECT 2")
    assert tagged == ["SELECT $tag$ a; b $tag$", "SELECT 2"]


def test_jsonify_value_variants():
    assert jsonify_value(None) is None
    assert jsonify_value(True) is True
    assert jsonify_value(3) == 3
    assert jsonify_value(1.25) == 1.25
    assert jsonify_value(float("inf")) == "inf"
    assert jsonify_value(datetime(2026, 1, 2, 3, 4, 5)) == "2026-01-02T03:04:05"
    assert jsonify_value(Decimal("12.50")) == "12.50"
    assert jsonify_value(b"\x00\xff") == "0x00ff"
    assert jsonify_value({"a": 1}) == '{"a": 1}'
    assert jsonify_value([1, 2]) == "[1, 2]"


def test_jsonify_value_truncates_large_binary():
    rendered = jsonify_value(b"x" * 5000)
    assert rendered.startswith("0x")
    assert rendered.endswith("\u2026")
    assert len(rendered) == 2 + 4096 * 2 + 1
