"""Small helpers shared by the API tests."""

from typing import Any

from fastapi.testclient import TestClient

from db33studio import db as meta_db


def data_of(response) -> Any:
    """Assert a 2xx envelope and return its ``detail.data`` payload."""
    assert response.status_code < 300, response.text
    return response.json()["detail"]["data"]


def error_of(response) -> dict[str, Any]:
    """Return the error envelope of a failed response."""
    payload = response.json()
    assert "detail" in payload, payload
    return payload["detail"]


def create_connection(client: TestClient, **fields: Any) -> dict[str, Any]:
    response = client.post("/api/connections", json=fields)
    return data_of(response)["connection"]


def stored_password(connection_id: int) -> str | None:
    """Read the metadata row directly; the API never exposes the password."""
    import sqlite3

    conn = sqlite3.connect(meta_db.DB_PATH)
    try:
        row = conn.execute(
            "SELECT password FROM connections WHERE id = ?", (connection_id,)
        ).fetchone()
    finally:
        conn.close()
    return None if row is None else row[0]
