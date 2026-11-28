import json
from typing import Any

import aiosqlite

from ...db import DB
from ...engines.base import parse_params
from .dto import ConnectionInput, ConnectionOut, ConnectionPatch

# Defaults applied on create (and reused when a patch clears a scalar field).
ENGINE_DEFAULTS: dict[str, dict[str, Any]] = {
    "postgres": {
        "host": "localhost",
        "port": 5432,
        "username": "postgres",
        "database_name": "postgres",
    },
    "mysql": {
        "host": "localhost",
        "port": 3306,
        "username": "root",
        "database_name": "",
    },
    "sqlite": {
        "host": None,
        "port": None,
        "username": None,
        "database_name": None,
    },
    "redis": {
        "host": "localhost",
        "port": 6379,
        "username": None,
        "database_name": "0",
    },
}

_UPDATE_COLUMNS = (
    "name",
    "engine",
    "host",
    "port",
    "username",
    "password",
    "database_name",
    "file_path",
    "params",
)


def _normalise(values: dict[str, Any]) -> dict[str, Any]:
    """Apply engine defaults and validate one connection before it is stored.

    A ``None`` host/port/username/database means "use the engine default", so
    those values can never be stored as null (except where the default is null).
    SQLite records drop host/port/username/database/password, other engines drop
    ``file_path``.
    """
    engine = str(values.get("engine") or "")
    defaults = ENGINE_DEFAULTS.get(engine)
    if defaults is None:
        raise ValueError(f"unsupported engine: {engine!r}")

    name = str(values.get("name") or "").strip()
    if not name:
        raise ValueError("name is required")

    record: dict[str, Any] = {
        "name": name,
        "engine": engine,
        "host": values.get("host"),
        "port": values.get("port"),
        "username": values.get("username"),
        "password": values.get("password"),
        "database_name": values.get("database_name"),
        "file_path": values.get("file_path"),
        "params": parse_params(values.get("params")),
    }

    for field in ("host", "username", "database_name"):
        if record[field] is None:
            record[field] = defaults[field]

    port = record["port"]
    if port is None:
        port = defaults["port"]
    else:
        try:
            port = int(port)
        except (TypeError, ValueError):
            raise ValueError("port must be an integer") from None
        if not 1 <= port <= 65535:
            raise ValueError("port must be between 1 and 65535")
    record["port"] = port

    if engine == "sqlite":
        file_path = str(record.get("file_path") or "").strip()
        if not file_path:
            raise ValueError("file_path is required for sqlite connections")
        record["file_path"] = file_path
        record["host"] = None
        record["port"] = None
        record["username"] = None
        record["password"] = None
        record["database_name"] = None
    else:
        record["file_path"] = None

    record["params"] = json.dumps(record["params"], sort_keys=True)
    return record


def record_from_input(payload: ConnectionInput) -> dict[str, Any]:
    """An unsaved connection as an engine-ready record (defaults applied)."""
    return _normalise(
        {
            "name": payload.name,
            "engine": payload.engine,
            "host": payload.host,
            "port": payload.port,
            "username": payload.username,
            "password": payload.password,
            "database_name": payload.database,
            "file_path": payload.file_path,
            "params": payload.params or {},
        }
    )


class ConnectionsService:
    """Owns every query against the ``connections`` table."""

    db: DB

    def __init__(self, conn: aiosqlite.Connection):
        self.db = DB(conn)

    async def list(self) -> list[ConnectionOut]:
        rows = await self.db.fetchAll(
            "SELECT * FROM connections ORDER BY name COLLATE NOCASE, id"
        )
        return [ConnectionOut.from_record(row) for row in rows]

    async def get(self, connection_id: int) -> ConnectionOut | None:
        record = await self.fetch_record(connection_id)
        return None if record is None else ConnectionOut.from_record(record)

    async def fetch_record(self, connection_id: int) -> dict[str, Any] | None:
        """Raw row, password included. Only for engine code, never for responses."""
        if connection_id <= 0:
            return None
        return await self.db.fetchOne(
            "SELECT * FROM connections WHERE id = ?", connection_id
        )

    async def create(self, payload: ConnectionInput) -> ConnectionOut:
        values = record_from_input(payload)
        new_id = await self.db.insert("connections", values)
        record = await self.fetch_record(int(new_id))
        if record is None:
            raise RuntimeError("connection was inserted but cannot be read back")
        return ConnectionOut.from_record(record)

    async def update(
        self, connection_id: int, patch: ConnectionPatch
    ) -> ConnectionOut | None:
        """Apply a partial update. Omitted fields keep their stored value.

        Password rule: an absent or ``null`` password keeps the stored one, any
        string (including an empty one) replaces it.
        """
        record = await self.fetch_record(connection_id)
        if record is None:
            return None

        merged: dict[str, Any] = {
            "name": record["name"],
            "engine": record["engine"],
            "host": record["host"],
            "port": record["port"],
            "username": record["username"],
            "password": record["password"],
            "database_name": record["database_name"],
            "file_path": record["file_path"],
            "params": parse_params(record["params"]),
        }

        provided = patch.model_dump(exclude_unset=True)
        for field in ("name", "engine", "host", "port", "username", "file_path", "database"):
            if field in provided:
                key = "database_name" if field == "database" else field
                merged[key] = provided[field]
        if isinstance(provided.get("password"), str):
            merged["password"] = provided["password"]
        if isinstance(provided.get("params"), dict):
            merged["params"] = {**merged["params"], **provided["params"]}

        values = _normalise(merged)
        assignments = ", ".join(f"{column} = ?" for column in _UPDATE_COLUMNS)
        await self.db.execute(
            f"UPDATE connections SET {assignments}, updated_at = datetime('now') "
            "WHERE id = ?",
            *(values[column] for column in _UPDATE_COLUMNS),
            connection_id,
        )
        return await self.get(connection_id)

    async def delete(self, connection_id: int) -> bool:
        cursor = await self.db.execute(
            "DELETE FROM connections WHERE id = ?", connection_id
        )
        try:
            return cursor.rowcount > 0
        finally:
            await cursor.close()

    async def touch(self, connection_id: int) -> bool:
        cursor = await self.db.execute(
            "UPDATE connections SET last_used_at = datetime('now') WHERE id = ?",
            connection_id,
        )
        try:
            return cursor.rowcount > 0
        finally:
            await cursor.close()
