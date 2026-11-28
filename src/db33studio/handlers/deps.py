"""Helpers shared by the handlers that talk to a target database."""

import os
from typing import Any

import aiosqlite

from ..engines.base import EngineError, truncate_message
from ..lib.response import fail, fail_quiet
from ..model.connections.service import ConnectionsService

DEFAULT_QUERY_TIMEOUT_SECONDS = 30.0


def query_timeout() -> float:
    raw = os.getenv("QUERY_TIMEOUT_SECONDS")
    if not raw:
        return DEFAULT_QUERY_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_QUERY_TIMEOUT_SECONDS
    return value if value > 0 else DEFAULT_QUERY_TIMEOUT_SECONDS


async def require_record(
    conn: aiosqlite.Connection, connection_id: int
) -> dict[str, Any]:
    """The saved connection row, or a 404."""
    record = await ConnectionsService(conn).fetch_record(connection_id)
    if record is None:
        fail_quiet("NotFound", f"connection {connection_id} was not found", 404)
    return record


async def require_sql_record(
    conn: aiosqlite.Connection, connection_id: int
) -> dict[str, Any]:
    """Like ``require_record`` but rejects Redis, which has no tables or SQL."""
    record = await require_record(conn, connection_id)
    if str(record.get("engine")) == "redis":
        fail_quiet("BadRequest", "redis connections do not expose tables or sql")
    return record


def raise_engine_error(exc: EngineError):
    """Map an engine failure onto the error envelope (400 by contract)."""
    known = {"QueryFailed", "ConnectionFailed", "BadRequest", "NotFound"}
    code = exc.code if exc.code in known else "QueryFailed"
    status_code = 404 if code == "NotFound" else 400
    fail("engine", code, truncate_message(exc.message), status_code)
