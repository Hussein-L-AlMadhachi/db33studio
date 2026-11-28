"""Schema tree, table data and structure endpoints for SQLite."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.helpers import create_connection, data_of, error_of


def test_tree_happy_path(api_client: TestClient, sqlite_connection: dict):
    data = data_of(
        api_client.get(f"/api/connections/{sqlite_connection['id']}/tree")
    )

    assert data["engine"] == "sqlite"
    assert data["schemas"][0]["name"] == "main"
    names = {table["name"] for table in data["schemas"][0]["tables"]}
    assert {"customers", "orders", "daily_revenue"} <= names
    assert data["stats"]["tables"] == 2
    assert data["stats"]["views"] == 1


def test_table_data_happy_path(api_client: TestClient, sqlite_connection: dict):
    data = data_of(
        api_client.get(
            f"/api/connections/{sqlite_connection['id']}/table",
            params={"schema": "main", "table": "orders", "limit": 2, "offset": 1},
        )
    )

    assert data["total_rows"] == 40
    assert data["returned_rows"] == 2
    assert data["limit"] == 2
    assert data["offset"] == 1
    assert [row["id"] for row in data["rows"]] == [2, 3]
    columns = {column["name"]: column for column in data["columns"]}
    assert columns["customer_id"]["is_foreign_key"] is True
    assert columns["customer_id"]["references"] == "customers.id"
    assert "duration_ms" in data


def test_table_data_where_and_clamp(api_client: TestClient, sqlite_connection: dict):
    data = data_of(
        api_client.get(
            f"/api/connections/{sqlite_connection['id']}/table",
            params={
                "table": "orders",
                "where": "status = 'cancelled'",
                "order_by": "id DESC",
                "limit": 99999,
            },
        )
    )

    assert data["limit"] == 1000
    assert data["total_rows"] > 0
    assert all(row["status"] == "cancelled" for row in data["rows"])
    assert data["rows"][0]["id"] > data["rows"][-1]["id"]


def test_table_structure_happy_path(api_client: TestClient, sqlite_connection: dict):
    data = data_of(
        api_client.get(
            f"/api/connections/{sqlite_connection['id']}/table/structure",
            params={"schema": "main", "table": "orders"},
        )
    )

    assert data["ddl"]
    assert data["columns"]
    assert data["indexes"]
    assert data["foreign_keys"]["outgoing"][0]["references_table"] == "customers"

    customers = data_of(
        api_client.get(
            f"/api/connections/{sqlite_connection['id']}/table/structure",
            params={"schema": "main", "table": "customers"},
        )
    )
    assert customers["foreign_keys"]["incoming"][0]["table"] == "orders"


def test_bad_identifiers_are_rejected(api_client: TestClient, sqlite_connection: dict):
    base = f"/api/connections/{sqlite_connection['id']}/table"

    bad_table = api_client.get(base, params={"table": "orders; DROP TABLE orders"})
    assert bad_table.status_code == 400
    assert error_of(bad_table)["errcode"] == "BadRequest"

    bad_schema = api_client.get(
        base, params={"table": "orders", "schema": "main; --"}
    )
    assert bad_schema.status_code == 400
    assert error_of(bad_schema)["errcode"] == "BadRequest"

    bad_structure = api_client.get(
        base + "/structure", params={"table": "orders", "schema": "1main"}
    )
    assert bad_structure.status_code == 400


def test_unknown_table_reports_query_failure(
    api_client: TestClient, sqlite_connection: dict
):
    response = api_client.get(
        f"/api/connections/{sqlite_connection['id']}/table",
        params={"table": "missing"},
    )
    assert response.status_code == 400
    detail = error_of(response)
    assert detail["errcode"] == "QueryFailed"
    assert "no such table" in detail["message"]


def test_unknown_connection_returns_404(api_client: TestClient):
    for path in ("/tree", "/table?table=orders", "/table/structure?table=orders"):
        response = api_client.get(f"/api/connections/4242{path}")
        assert response.status_code == 404, path
        assert error_of(response)["errcode"] == "NotFound"


def test_redis_connection_is_rejected_on_table_endpoints(api_client: TestClient):
    redis = create_connection(api_client, name="Cache", engine="redis")

    for path in ("/table?table=orders", "/table/structure?table=orders"):
        response = api_client.get(f"/api/connections/{redis['id']}{path}")
        assert response.status_code == 400, path
        detail = error_of(response)
        assert detail["errcode"] == "BadRequest"
        assert "redis" in detail["message"].lower()


def test_tree_works_for_a_read_only_sqlite_file(
    api_client: TestClient, sqlite_db: Path
):
    connection = create_connection(
        api_client,
        name="Read only",
        engine="sqlite",
        file_path=str(sqlite_db),
        params={"read_only": True},
    )

    data = data_of(api_client.get(f"/api/connections/{connection['id']}/tree"))
    assert data["engine"] == "sqlite"
    assert data["schemas"]
