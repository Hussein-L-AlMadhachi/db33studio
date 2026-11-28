"""Optional MySQL engine checks (see test_postgres_engine for the env vars)."""

import os
from urllib.parse import urlparse

import pytest

from db33studio.engines.mysql import open as open_mysql

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_MYSQL_DSN"),
    reason="TEST_MYSQL_DSN is not configured",
)

PROBE = "dbclient_pytest_probe"


def _mysql_record() -> dict:
    parsed = urlparse(os.environ["TEST_MYSQL_DSN"])
    return {
        "engine": "mysql",
        "host": parsed.hostname or "127.0.0.1",
        "port": parsed.port or 3306,
        "username": parsed.username,
        "password": parsed.password,
        "database_name": parsed.path.lstrip("/"),
        "params": "{}",
    }


async def test_mysql_engine_shapes():
    record = _mysql_record()
    engine = await open_mysql(record)
    database = record["database_name"]
    try:
        await engine.run_sql(
            f"DROP TABLE IF EXISTS `{PROBE}`;"
            f"CREATE TABLE `{PROBE}` ("
            "  id int NOT NULL AUTO_INCREMENT PRIMARY KEY,"
            "  name varchar(100) NOT NULL,"
            "  amount decimal(10, 2) NULL,"
            "  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,"
            "  KEY probe_name_idx (name)"
            ") ENGINE=InnoDB;"
            f"INSERT INTO `{PROBE}` (name, amount) VALUES "
            "('alpha', 1.50), ('beta', NULL), ('gamma', 99.99);"
        )

        tree = await engine.tree()
        assert tree.engine == "mysql"
        assert tree.server_version.startswith("MySQL")

        page = await engine.table_data(database, PROBE, limit=10)
        columns = {column.name: column for column in page.columns}
        assert columns["id"].is_primary_key is True
        assert page.total_rows == 3
        assert [row["id"] for row in page.rows] == [1, 2, 3]
        assert page.rows[1]["amount"] is None

        structure = await engine.table_structure(database, PROBE)
        assert structure["ddl"]
        assert any(index["name"] == "probe_name_idx" for index in structure["indexes"])

        results = await engine.run_sql(f"SELECT name FROM `{PROBE}` ORDER BY id")
        assert results[0].rows == [{"name": "alpha"}, {"name": "beta"}, {"name": "gamma"}]
    finally:
        try:
            await engine.run_sql(f"DROP TABLE IF EXISTS `{PROBE}`")
        finally:
            await engine.close()
