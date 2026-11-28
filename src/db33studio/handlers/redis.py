"""Redis endpoints: key scanning, key detail, commands and key mutations.

The handlers only validate input, open an engine and shape the envelope; every
Redis call lives in ``engines/redis.py``.
"""

from __future__ import annotations

import time
from typing import Any

import aiosqlite
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from ..db import get_db
from ..engines.base import EngineError, clamp_int
from ..engines.registry import open_engine
from .deps import query_timeout, raise_engine_error, require_record
from ..lib.response import StandardResponse, fail_quiet
from ..model.connections.service import ConnectionsService

router = APIRouter(tags=["redis"])

MAX_KEYS_PER_SCAN = 1000
DEFAULT_KEYS_PER_SCAN = 200
MAX_ENTRIES_PER_PAGE = 1000
DEFAULT_ENTRIES_PER_PAGE = 100

KEY_TYPES = frozenset({"string", "hash", "list", "set", "zset", "stream", "none"})


class CommandRequest(BaseModel):
    command: str = ""


class TtlRequest(BaseModel):
    key: str = ""
    ttl_seconds: Any = None


class RenameRequest(BaseModel):
    key: str = ""
    new_key: str = ""


async def _require_redis(conn: aiosqlite.Connection, connection_id: int) -> dict[str, Any]:
    """The saved connection row, rejecting engines that are not Redis."""
    record = await require_record(conn, connection_id)
    if str(record.get("engine") or "").strip().lower() != "redis":
        fail_quiet("BadRequest", "this connection is not a redis connection")

    # Any redis request counts as using the connection (recent-use ordering).
    await ConnectionsService(conn).touch(connection_id)
    return record


def _elapsed(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 2)


def _type_filter(raw: str | None) -> str | None:
    value = (raw or "").strip().lower()
    if not value or value == "all":
        return None
    if value not in KEY_TYPES:
        fail_quiet("BadRequest", f"unsupported key type: {raw}")
    return value


def _require_key(value: str, field: str) -> str:
    """Key names may contain spaces, so only blank names are rejected."""
    if not isinstance(value, str) or not value.strip():
        fail_quiet("BadRequest", f"{field} is required")
    return value


@router.get("/connections/{connection_id}/redis/keys")
async def scan_keys(
    connection_id: int,
    pattern: str = Query(default="*"),
    key_type: str | None = Query(default=None, alias="type"),
    cursor: str = Query(default="0"),
    count: int = Query(default=DEFAULT_KEYS_PER_SCAN),
    conn: aiosqlite.Connection = Depends(get_db),
):
    record = await _require_redis(conn, connection_id)
    match = (pattern or "").strip() or "*"
    type_filter = _type_filter(key_type)
    page_size = clamp_int(
        count, 1, MAX_KEYS_PER_SCAN, default=DEFAULT_KEYS_PER_SCAN
    )

    started = time.perf_counter()
    try:
        async with open_engine(record, timeout=query_timeout()) as engine:
            data = await engine.scan_keys(match, type_filter, cursor, page_size)
    except EngineError as exc:
        raise_engine_error(exc)

    data["duration_ms"] = _elapsed(started)
    return StandardResponse("ok", data=data).success()


@router.get("/connections/{connection_id}/redis/key")
async def key_detail(
    connection_id: int,
    key: str = Query(default=""),
    cursor: str = Query(default="0"),
    count: int = Query(default=DEFAULT_ENTRIES_PER_PAGE),
    conn: aiosqlite.Connection = Depends(get_db),
):
    record = await _require_redis(conn, connection_id)
    name = _require_key(key, "key")
    page_size = clamp_int(
        count, 1, MAX_ENTRIES_PER_PAGE, default=DEFAULT_ENTRIES_PER_PAGE
    )

    started = time.perf_counter()
    try:
        async with open_engine(record, timeout=query_timeout()) as engine:
            data = await engine.key_detail(name, cursor, page_size)
    except EngineError as exc:
        raise_engine_error(exc)

    data["duration_ms"] = _elapsed(started)
    return StandardResponse("ok", data=data).success()


@router.post("/connections/{connection_id}/redis/command")
async def run_command(
    connection_id: int,
    payload: CommandRequest,
    conn: aiosqlite.Connection = Depends(get_db),
):
    record = await _require_redis(conn, connection_id)
    command = (payload.command or "").strip()
    if not command:
        fail_quiet("BadRequest", "command is required")

    started = time.perf_counter()
    try:
        async with open_engine(record, timeout=query_timeout()) as engine:
            data = await engine.execute_command(command)
    except EngineError as exc:
        raise_engine_error(exc)

    data["duration_ms"] = _elapsed(started)
    return StandardResponse("ok", data=data).success()


@router.post("/connections/{connection_id}/redis/ttl")
async def set_ttl(
    connection_id: int,
    payload: TtlRequest,
    conn: aiosqlite.Connection = Depends(get_db),
):
    record = await _require_redis(conn, connection_id)
    key = _require_key(payload.key, "key")

    try:
        ttl_seconds = int(payload.ttl_seconds)
    except (TypeError, ValueError):
        fail_quiet("BadRequest", "ttl_seconds must be an integer")

    try:
        async with open_engine(record, timeout=query_timeout()) as engine:
            await engine.set_ttl(key, ttl_seconds)
    except EngineError as exc:
        raise_engine_error(exc)

    return StandardResponse("ok", data={"ok": True}).success()


@router.post("/connections/{connection_id}/redis/rename")
async def rename_key(
    connection_id: int,
    payload: RenameRequest,
    conn: aiosqlite.Connection = Depends(get_db),
):
    record = await _require_redis(conn, connection_id)
    key = _require_key(payload.key, "key")
    new_key = _require_key(payload.new_key, "new_key")

    try:
        async with open_engine(record, timeout=query_timeout()) as engine:
            await engine.rename_key(key, new_key)
    except EngineError as exc:
        raise_engine_error(exc)

    return StandardResponse("ok", data={"ok": True}).success()


@router.delete("/connections/{connection_id}/redis/key")
async def delete_key(
    connection_id: int,
    key: str = Query(default=""),
    conn: aiosqlite.Connection = Depends(get_db),
):
    record = await _require_redis(conn, connection_id)
    name = _require_key(key, "key")

    try:
        async with open_engine(record, timeout=query_timeout()) as engine:
            deleted = await engine.delete_key(name)
    except EngineError as exc:
        raise_engine_error(exc)

    return StandardResponse("ok", data={"deleted": deleted}).success()
