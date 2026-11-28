"""The /query endpoint: statements, error mapping and row limits."""

from fastapi.testclient import TestClient

from tests.helpers import create_connection, data_of, error_of


def _run(api_client: TestClient, connection_id: int, sql: str, **extra):
    body = {"sql": sql, **extra}
    return api_client.post(f"/api/connections/{connection_id}/query", json=body)


def test_single_select(api_client: TestClient, sqlite_connection: dict):
    response = _run(
        api_client,
        sqlite_connection["id"],
        "SELECT id, name FROM customers WHERE id <= 2 ORDER BY id",
    )
    data = data_of(response)

    assert data["duration_ms"] >= 0
    assert len(data["statements"]) == 1
    statement = data["statements"][0]
    assert statement["command"] == "SELECT"
    assert [column["name"] for column in statement["columns"]] == ["id", "name"]
    assert statement["rows"] == [
        {"id": 1, "name": "Customer 01"},
        {"id": 2, "name": "Customer 02"},
    ]
    assert statement["row_count"] == 2
    assert statement["truncated"] is False


def test_multiple_statements(api_client: TestClient, sqlite_connection: dict):
    data = data_of(
        _run(
            api_client,
            sqlite_connection["id"],
            "SELECT count(*) AS n FROM orders; "
            "UPDATE orders SET notes = notes WHERE id = 1;",
        )
    )

    assert len(data["statements"]) == 2
    assert data["statements"][0]["rows"] == [{"n": 40}]
    assert data["statements"][1]["columns"] == []
    assert data["statements"][1]["row_count"] == 1
    assert data["statements"][1]["command"] == "UPDATE"


def test_statement_ids_follow_the_statement_text(
    api_client: TestClient, sqlite_connection: dict
):
    first = data_of(
        _run(
            api_client,
            sqlite_connection["id"],
            "SELECT 1 AS one; SELECT count(*) AS n FROM orders;",
        )
    )
    second = data_of(
        _run(
            api_client,
            sqlite_connection["id"],
            "SELECT count(*) AS n FROM orders; SELECT 1 AS one;",
        )
    )

    first_ids = [statement["id"] for statement in first["statements"]]
    second_ids = [statement["id"] for statement in second["statements"]]

    assert all(first_ids)
    assert len(set(first_ids)) == 2
    # The same statements swapped in the script keep their ids, which is what
    # lets the result tabs animate their move instead of fading out and in.
    assert second_ids == list(reversed(first_ids))


def test_duplicate_statements_get_distinct_ids(
    api_client: TestClient, sqlite_connection: dict
):
    data = data_of(
        _run(api_client, sqlite_connection["id"], "SELECT 1 AS one; SELECT 1 AS one;")
    )

    ids = [statement["id"] for statement in data["statements"]]
    assert len(ids) == 2
    assert len(set(ids)) == 2


def test_sql_error_maps_to_400(api_client: TestClient, sqlite_connection: dict):
    response = _run(api_client, sqlite_connection["id"], "SELECT * FROM nope")

    assert response.status_code == 400
    detail = error_of(response)
    assert detail["errcode"] == "QueryFailed"
    assert "no such table" in detail["message"]


def test_second_statement_error_stops_the_script(
    api_client: TestClient, sqlite_connection: dict
):
    response = _run(
        api_client,
        sqlite_connection["id"],
        "SELECT 1 AS one; SELECT * FROM nope; SELECT 3 AS three;",
    )

    assert response.status_code == 400
    assert error_of(response)["errcode"] == "QueryFailed"


def test_limit_is_clamped(api_client: TestClient, sqlite_connection: dict):
    clamped_low = data_of(
        _run(api_client, sqlite_connection["id"], "SELECT id FROM orders", limit=0)
    )
    assert clamped_low["statements"][0]["row_count"] == 1

    capped = data_of(
        _run(api_client, sqlite_connection["id"], "SELECT id FROM orders", limit=2)
    )
    assert capped["statements"][0]["row_count"] == 2
    assert capped["statements"][0]["truncated"] is True

    huge = data_of(
        _run(
            api_client,
            sqlite_connection["id"],
            "SELECT id FROM orders",
            limit=10**9,
        )
    )
    assert huge["statements"][0]["row_count"] == 40
    assert huge["statements"][0]["truncated"] is False


def test_blank_sql_is_rejected(api_client: TestClient, sqlite_connection: dict):
    empty = _run(api_client, sqlite_connection["id"], "")
    assert empty.status_code == 422

    blank = _run(api_client, sqlite_connection["id"], "   ")
    assert blank.status_code == 400
    assert error_of(blank)["errcode"] == "BadRequest"


def test_unknown_connection_returns_404(api_client: TestClient):
    response = _run(api_client, 9999, "SELECT 1")
    assert response.status_code == 404
    assert error_of(response)["errcode"] == "NotFound"


def test_query_on_a_read_only_connection_rejects_writes(
    api_client: TestClient, sqlite_db
):
    connection = create_connection(
        api_client,
        name="RO",
        engine="sqlite",
        file_path=str(sqlite_db),
        params={"read_only": True},
    )

    response = _run(
        api_client, connection["id"], "UPDATE orders SET notes = 'x' WHERE id = 1"
    )
    assert response.status_code == 400
    assert error_of(response)["errcode"] == "QueryFailed"
