"""Optional PostgreSQL/MySQL engine checks.

They only run when a throwaway server is configured:

    TEST_POSTGRES_DSN=postgresql://user:pass@127.0.0.1:55432/demo pytest -q
    TEST_MYSQL_DSN=mysql://root:pass@127.0.0.1:3306/demo pytest -q

The suite stays green without them.
"""

import os
from urllib.parse import urlparse

import pytest

from db33studio.engines.postgres import open as open_postgres

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_POSTGRES_DSN"),
    reason="TEST_POSTGRES_DSN is not configured",
)

PROBE = "dbclient_pytest_probe"


def _postgres_record() -> dict:
    from psycopg.conninfo import conninfo_to_dict

    info = conninfo_to_dict(os.environ["TEST_POSTGRES_DSN"])
    return {
        "engine": "postgres",
        "host": info.get("host") or "127.0.0.1",
        "port": int(info.get("port") or 5432),
        "username": info.get("user"),
        "password": info.get("password"),
        "database_name": info.get("dbname"),
        "params": "{}",
    }


async def test_postgres_engine_shapes():
    engine = await open_postgres(_postgres_record())
    try:
        await engine.run_sql(
            f"DROP TABLE IF EXISTS {PROBE};"
            f"CREATE TABLE {PROBE} ("
            "  id serial PRIMARY KEY,"
            "  name text NOT NULL,"
            "  amount numeric(10, 2),"
            "  created_at timestamptz NOT NULL DEFAULT now()"
            ");"
            "CREATE INDEX probe_name_idx ON " + PROBE + " (name);"
            f"INSERT INTO {PROBE} (name, amount) VALUES "
            "('alpha', 1.50), ('beta', NULL), ('gamma', 99.99);"
        )

        tree = await engine.tree()
        assert tree.engine == "postgres"
        assert tree.server_version.startswith("PostgreSQL")
        schema_names = {schema.name for schema in tree.schemas}
        assert "public" in schema_names
        public = next(schema for schema in tree.schemas if schema.name == "public")
        assert any(table.name == PROBE for table in public.tables)

        page = await engine.table_data("public", PROBE, limit=10)
        columns = {column.name: column for column in page.columns}
        assert columns["id"].is_primary_key is True
        assert page.total_rows == 3
        assert len(page.rows) == 3
        assert [row["id"] for row in page.rows] == [1, 2, 3]
        assert page.rows[1]["amount"] is None

        structure = await engine.table_structure("public", PROBE)
        assert structure["ddl"]
        assert any(index["name"] == "probe_name_idx" for index in structure["indexes"])
        kinds = {constraint["kind"] for constraint in structure["constraints"]}
        assert "PRIMARY KEY" in kinds

        results = await engine.run_sql(f"SELECT name FROM {PROBE} ORDER BY id")
        assert results[0].rows == [{"name": "alpha"}, {"name": "beta"}, {"name": "gamma"}]
    finally:
        try:
            await engine.run_sql(f"DROP TABLE IF EXISTS {PROBE}")
        finally:
            await engine.close()
