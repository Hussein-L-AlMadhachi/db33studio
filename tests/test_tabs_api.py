"""Workspace tabs persisted per connection through the HTTP API."""

import sqlite3
from typing import Any

from fastapi.testclient import TestClient

from db33studio import db as meta_db
from tests.helpers import create_connection, data_of, error_of

QUERY_TAB: dict[str, Any] = {
    "id": "query-1",
    "kind": "query",
    "title": "Query 1",
    "schema": None,
    "table": None,
    "sql": "select *\nfrom orders\nwhere total_cents > 100",
    "view": None,
    "where": None,
    "order_by": None,
    "limit": None,
    "offset": None,
}

TABLE_TAB: dict[str, Any] = {
    "id": "table-2",
    "kind": "table",
    "title": "public.orders",
    "schema": "public",
    "table": "orders",
    "sql": None,
    "view": "structure",
    "where": "status = 'paid'",
    "order_by": "created_at desc",
    "limit": 50,
    "offset": 100,
}


def tabs_url(connection_id: int) -> str:
    return f"/api/connections/{connection_id}/tabs"


def put_tabs(
    client: TestClient, connection_id: int, tabs: list[dict], active_tab_id=None
):
    return client.put(
        tabs_url(connection_id),
        json={"tabs": tabs, "active_tab_id": active_tab_id},
    )


def stored_rows(connection_id: int) -> tuple[list[tuple], list[tuple]]:
    """Read the metadata tables directly; nothing in the API can prove a cascade."""
    conn = sqlite3.connect(meta_db.DB_PATH)
    try:
        tabs = conn.execute(
            "SELECT id FROM tabs WHERE connection_id = ? ORDER BY position",
            (connection_id,),
        ).fetchall()
        workspaces = conn.execute(
            "SELECT active_tab_id FROM workspaces WHERE connection_id = ?",
            (connection_id,),
        ).fetchall()
    finally:
        conn.close()
    return tabs, workspaces


def test_fresh_connection_has_no_tabs(api_client: TestClient):
    connection = create_connection(api_client, name="Empty", engine="postgres")

    assert data_of(api_client.get(tabs_url(connection["id"]))) == {
        "tabs": [],
        "active_tab_id": None,
    }


def test_put_round_trips_every_field_in_payload_order(api_client: TestClient):
    connection = create_connection(api_client, name="Tabs", engine="postgres")

    response = put_tabs(
        api_client,
        connection["id"],
        [QUERY_TAB, TABLE_TAB],
        active_tab_id="table-2",
    )

    assert data_of(response) == {"saved": 2}
    assert data_of(api_client.get(tabs_url(connection["id"]))) == {
        "tabs": [QUERY_TAB, TABLE_TAB],
        "active_tab_id": "table-2",
    }


def test_second_put_replaces_and_reorders(api_client: TestClient):
    connection = create_connection(api_client, name="Tabs", engine="postgres")
    url = tabs_url(connection["id"])

    assert data_of(put_tabs(api_client, connection["id"], [QUERY_TAB, TABLE_TAB])) == {
        "saved": 2
    }

    assert data_of(put_tabs(api_client, connection["id"], [TABLE_TAB])) == {"saved": 1}
    assert data_of(api_client.get(url))["tabs"] == [TABLE_TAB]

    assert data_of(
        put_tabs(api_client, connection["id"], [TABLE_TAB, QUERY_TAB])
    ) == {"saved": 2}
    assert [tab["id"] for tab in data_of(api_client.get(url))["tabs"]] == [
        "table-2",
        "query-1",
    ]


def test_active_tab_id_round_trips_and_can_be_null(api_client: TestClient):
    connection = create_connection(api_client, name="Tabs", engine="postgres")
    url = tabs_url(connection["id"])

    put_tabs(api_client, connection["id"], [QUERY_TAB, TABLE_TAB], "query-1")
    assert data_of(api_client.get(url))["active_tab_id"] == "query-1"

    put_tabs(api_client, connection["id"], [QUERY_TAB, TABLE_TAB], None)
    assert data_of(api_client.get(url))["active_tab_id"] is None


def test_connections_keep_separate_tabs(api_client: TestClient):
    first = create_connection(api_client, name="First", engine="postgres")
    second = create_connection(api_client, name="Second", engine="redis")

    put_tabs(api_client, first["id"], [QUERY_TAB], "query-1")
    put_tabs(api_client, second["id"], [TABLE_TAB], "table-2")

    assert data_of(api_client.get(tabs_url(first["id"]))) == {
        "tabs": [QUERY_TAB],
        "active_tab_id": "query-1",
    }
    assert data_of(api_client.get(tabs_url(second["id"]))) == {
        "tabs": [TABLE_TAB],
        "active_tab_id": "table-2",
    }


def test_unknown_connection_returns_404(api_client: TestClient):
    missing_get = api_client.get(tabs_url(999))
    assert missing_get.status_code == 404
    assert error_of(missing_get)["errcode"] == "NotFound"

    missing_put = put_tabs(api_client, 999, [QUERY_TAB], "query-1")
    assert missing_put.status_code == 404
    assert error_of(missing_put)["errcode"] == "NotFound"


def test_deleting_a_connection_removes_its_tabs(api_client: TestClient):
    connection = create_connection(api_client, name="Doomed", engine="postgres")
    put_tabs(api_client, connection["id"], [QUERY_TAB, TABLE_TAB], "query-1")
    assert stored_rows(connection["id"]) == ([("query-1",), ("table-2",)], [("query-1",)])

    assert data_of(
        api_client.delete(f"/api/connections/{connection['id']}")
    ) == {"deleted": True}

    assert stored_rows(connection["id"]) == ([], [])


def test_put_validates_tab_fields(api_client: TestClient):
    connection = create_connection(api_client, name="Tabs", engine="postgres")
    url = tabs_url(connection["id"])

    bad_kind = api_client.put(
        url, json={"tabs": [{**QUERY_TAB, "kind": "chart"}], "active_tab_id": None}
    )
    assert bad_kind.status_code == 422

    bad_view = api_client.put(
        url, json={"tabs": [{**TABLE_TAB, "view": "rows"}], "active_tab_id": None}
    )
    assert bad_view.status_code == 422

    bad_id = api_client.put(
        url, json={"tabs": [{**QUERY_TAB, "id": "not an id"}], "active_tab_id": None}
    )
    assert bad_id.status_code == 422

    duplicate = api_client.put(
        url, json={"tabs": [QUERY_TAB, QUERY_TAB], "active_tab_id": None}
    )
    assert duplicate.status_code == 422
