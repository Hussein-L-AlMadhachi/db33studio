"""Saved-connection CRUD through the HTTP API."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.helpers import create_connection, data_of, error_of, stored_password


def test_list_is_empty_initially(api_client: TestClient):
    assert data_of(api_client.get("/api/connections")) == {"connections": []}


def test_create_postgres_applies_defaults(api_client: TestClient):
    connection = create_connection(api_client, name="Local PG", engine="postgres")

    assert connection["engine"] == "postgres"
    assert connection["host"] == "localhost"
    assert connection["port"] == 5432
    assert connection["username"] == "postgres"
    assert connection["database"] == "postgres"
    assert connection["file_path"] is None
    assert connection["params"] == {}
    assert connection["has_password"] is False
    assert connection["last_used_at"] is None
    assert connection["created_at"]
    assert connection["updated_at"]


def test_create_mysql_and_redis_defaults(api_client: TestClient):
    mysql = create_connection(api_client, name="MySQL", engine="mysql")
    assert (mysql["host"], mysql["port"], mysql["username"]) == (
        "localhost",
        3306,
        "root",
    )
    assert mysql["database"] == ""

    redis = create_connection(api_client, name="Cache", engine="redis")
    assert (redis["host"], redis["port"], redis["database"]) == (
        "localhost",
        6379,
        "0",
    )
    assert redis["username"] is None


def test_create_sqlite_requires_and_keeps_file_path(
    api_client: TestClient, tmp_path: Path
):
    target = tmp_path / "some.db"
    connection = create_connection(
        api_client,
        name="File",
        engine="sqlite",
        file_path=str(target),
        host="ignored",
        port=1234,
        username="ignored",
        password="ignored",
    )

    assert connection["file_path"] == str(target)
    assert connection["host"] is None
    assert connection["port"] is None
    assert connection["username"] is None
    assert connection["database"] is None
    assert connection["has_password"] is False


def test_responses_never_include_the_password(api_client: TestClient):
    created = create_connection(
        api_client, name="PG", engine="postgres", password="s3cret-value"
    )

    assert "password" not in created
    assert created["has_password"] is True

    listed = data_of(api_client.get("/api/connections"))["connections"]
    assert "password" not in listed[0]
    assert listed[0]["has_password"] is True

    patched = data_of(
        api_client.patch(f"/api/connections/{created['id']}", json={"name": "PG 2"})
    )["connection"]
    assert "password" not in patched
    assert patched["has_password"] is True


def test_patch_is_partial_and_keeps_password(api_client: TestClient):
    created = create_connection(
        api_client,
        name="PG",
        engine="postgres",
        password="keep-me",
        database="shop",
    )

    patched = data_of(
        api_client.patch(
            f"/api/connections/{created['id']}", json={"port": 6000}
        )
    )["connection"]

    assert patched["name"] == "PG"
    assert patched["database"] == "shop"
    assert patched["port"] == 6000
    assert patched["has_password"] is True
    assert stored_password(created["id"]) == "keep-me"

    replaced = data_of(
        api_client.patch(
            f"/api/connections/{created['id']}", json={"password": "new-secret"}
        )
    )["connection"]
    assert replaced["has_password"] is True
    assert stored_password(created["id"]) == "new-secret"

    renamed = data_of(
        api_client.patch(
            f"/api/connections/{created['id']}", json={"name": "Renamed"}
        )
    )["connection"]
    assert renamed["name"] == "Renamed"
    assert stored_password(created["id"]) == "new-secret"


def test_patch_clears_params_not_mentioned(api_client: TestClient):
    created = create_connection(
        api_client,
        name="PG",
        engine="postgres",
        params={"ssl": True, "read_only": False},
    )
    assert created["params"] == {"ssl": True, "read_only": False}

    merged = data_of(
        api_client.patch(
            f"/api/connections/{created['id']}", json={"params": {"ssl": False}}
        )
    )["connection"]
    assert merged["params"] == {"ssl": False, "read_only": False}


def test_delete_connection(api_client: TestClient):
    created = create_connection(api_client, name="Temp", engine="postgres")

    assert data_of(
        api_client.delete(f"/api/connections/{created['id']}")
    ) == {"deleted": True}
    assert data_of(api_client.get("/api/connections")) == {"connections": []}

    missing = api_client.delete(f"/api/connections/{created['id']}")
    assert missing.status_code == 404
    assert error_of(missing)["errcode"] == "NotFound"


def test_missing_connection_returns_404(api_client: TestClient):
    assert api_client.get("/api/connections").status_code == 200

    patch = api_client.patch("/api/connections/999", json={"name": "x"})
    assert patch.status_code == 404
    assert error_of(patch)["errcode"] == "NotFound"

    touch = api_client.post("/api/connections/999/touch")
    assert touch.status_code == 404

    test = api_client.post("/api/connections/999/test")
    assert test.status_code == 404


def test_validation_errors(api_client: TestClient):
    missing_name = api_client.post(
        "/api/connections", json={"engine": "postgres"}
    )
    assert missing_name.status_code == 422

    blank_name = api_client.post(
        "/api/connections", json={"name": "", "engine": "postgres"}
    )
    assert blank_name.status_code == 422

    bad_engine = api_client.post(
        "/api/connections", json={"name": "x", "engine": "oracle"}
    )
    assert bad_engine.status_code == 422

    sqlite_without_path = api_client.post(
        "/api/connections", json={"name": "x", "engine": "sqlite"}
    )
    assert sqlite_without_path.status_code == 400
    assert error_of(sqlite_without_path)["errcode"] == "BadRequest"

    bad_port = api_client.post(
        "/api/connections", json={"name": "x", "engine": "postgres", "port": 0}
    )
    assert bad_port.status_code == 400
    assert error_of(bad_port)["errcode"] == "BadRequest"


def test_touch_updates_last_used_at(api_client: TestClient):
    created = create_connection(api_client, name="Used", engine="redis")
    assert created["last_used_at"] is None

    assert data_of(api_client.post(f"/api/connections/{created['id']}/touch")) == {
        "ok": True
    }

    listed = data_of(api_client.get("/api/connections"))["connections"][0]
    assert listed["last_used_at"] is not None


def test_unsaved_connection_test(api_client: TestClient, sqlite_db: Path):
    result = data_of(
        api_client.post(
            "/api/connections/test",
            json={"name": "draft", "engine": "sqlite", "file_path": str(sqlite_db)},
        )
    )

    assert result["ok"] is True
    assert result["message"] == "connected"
    assert result["version"].startswith("SQLite ")
    assert result["latency_ms"] >= 0


def test_unsaved_connection_test_reports_failure(api_client: TestClient, tmp_path: Path):
    result = data_of(
        api_client.post(
            "/api/connections/test",
            json={
                "name": "draft",
                "engine": "sqlite",
                "file_path": str(tmp_path / "nope.db"),
                "params": {"read_only": True},
            },
        )
    )

    assert result["ok"] is False
    assert result["version"] is None
    assert "not found" in result["message"]
