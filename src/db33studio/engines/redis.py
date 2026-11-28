"""Redis engine: key scanning, per-type key detail and command execution.

Redis has no tables, so ``tree()`` only reports the server metadata the shell
needs (logical database, version, memory) and the table endpoints are rejected.
Everything that reads keys goes through ``SCAN``; ``KEYS`` is never used.

All replies are decoded to ``str`` (``decode_responses=True``), so code here
never assumes ``bytes``. Values are truncated before they leave the engine and
key contents are never logged.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import wraps
from typing import Any

import redis.asyncio as redis_asyncio
from redis.exceptions import RedisError

from .base import (
    Engine,
    EngineError,
    SchemaInfo,
    StatementResult,
    TreeResult,
    clamp_int,
    parse_params,
)
from .redis_commands import tokenize_command, validate_command

NAME = "redis"
DEFAULT_HOST = "localhost"
DEFAULT_PORT = 6379
CONNECT_TIMEOUT_SECONDS = 5
DEFAULT_SOCKET_TIMEOUT = 10

MAX_KEY_PAGE = 1000
DEFAULT_KEY_PAGE = 200
MAX_DETAIL_PAGE = 1000
DEFAULT_DETAIL_PAGE = 100
#: Largest rendered value/entry the API returns for a single key element.
MAX_RENDER_CHARS = 32 * 1024
#: Largest array a command result may return before it is truncated.
MAX_ARRAY_ITEMS = 2000

#: RESP simple-string replies; redis-py hands them back as plain ``str``.
STATUS_REPLIES = frozenset({"OK", "PONG", "QUEUED", "RESET", "SAME", "READONLY", "DONE"})


def _translate_errors(method):
    """Report any driver failure as an ``EngineError`` (HTTP 400), never a 500."""

    @wraps(method)
    async def wrapper(self, *args, **kwargs):
        try:
            return await method(self, *args, **kwargs)
        except EngineError:
            raise
        except (RedisError, OSError, asyncio.TimeoutError, UnicodeDecodeError) as exc:
            raise EngineError(_message(exc)) from exc

    return wrapper


def _message(exc: BaseException) -> str:
    text = str(exc).strip()
    return text or exc.__class__.__name__


def _as_text(value: Any) -> str:
    """Decode a reply value to text without assuming it is already a string."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).decode("utf-8", "replace")
    return str(value)


def _truncate(text: str) -> str:
    if len(text) <= MAX_RENDER_CHARS:
        return text
    return text[: MAX_RENDER_CHARS - 1] + "\u2026"


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _ttl_value(raw: Any) -> int | None:
    """PTTL replies: ``-1`` has no expiry, ``-2`` is a missing key."""
    ttl = _int_or_none(raw)
    return ttl if ttl is not None and ttl >= 0 else None


def _cursor_int(cursor: str | int | None) -> int:
    text = str("0" if cursor is None else cursor).strip()
    if not text:
        return 0
    try:
        return max(int(text), 0)
    except ValueError:
        raise EngineError(f"invalid cursor: {text!r}", code="BadRequest") from None


def _format_number(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return _as_text(value)
    if number.is_integer():
        return str(int(number))
    return f"{number:g}"


def _pretty_json(text: str) -> tuple[str, bool]:
    """Pretty-print a JSON object/array, else return the raw value."""
    stripped = text.strip()
    if stripped[:1] in ("{", "["):
        try:
            parsed = json.loads(stripped)
        except (ValueError, RecursionError):
            return _truncate(text), False
        if isinstance(parsed, (dict, list)):
            return _truncate(json.dumps(parsed, indent=2, ensure_ascii=False)), True
    return _truncate(text), False


def _inline(value: Any) -> str:
    """One-line rendering for a nested value inside a dict reply."""
    if isinstance(value, str):
        return _truncate(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return _truncate(_as_text(value))
    if isinstance(value, (dict, list, tuple, set)):
        payload = list(value) if isinstance(value, set) else value
        try:
            return _truncate(json.dumps(payload, ensure_ascii=False, default=_as_text))
        except (TypeError, ValueError):
            return _truncate(_as_text(payload))
    if value is None:
        return "nil"
    return _as_text(value)


def _normalise_reply(value: Any) -> tuple[str, Any, bool]:
    """Map a redis-py reply onto the contract's result_type/value pair."""
    if value is None:
        return "nil", None, False
    if isinstance(value, bool):
        return "integer", int(value), False
    if isinstance(value, int):
        return "integer", value, False
    if isinstance(value, float):
        return "string", _format_number(value), False
    if isinstance(value, (bytes, bytearray, memoryview)):
        return "string", _truncate(_as_text(value)), False
    if isinstance(value, str):
        if value in STATUS_REPLIES:
            return "status", value, False
        return "string", _truncate(value), False
    if isinstance(value, Mapping):
        # HGETALL and INFO arrive as dicts; render them as "field: value" lines.
        items = [f"{_as_text(key)}: {_inline(item)}" for key, item in value.items()]
        return "array", _cap_array(items), len(items) > MAX_ARRAY_ITEMS
    if isinstance(value, (list, tuple, set)):
        items = [item for item in value]
        rendered = [_normalise_reply(item)[1] for item in items[:MAX_ARRAY_ITEMS]]
        if len(items) > MAX_ARRAY_ITEMS:
            rendered.append(f"\u2026 {len(items) - MAX_ARRAY_ITEMS} more items")
        return "array", rendered, len(items) > MAX_ARRAY_ITEMS
    return "string", _truncate(_as_text(value)), False


def _cap_array(items: list[Any]) -> list[Any]:
    if len(items) <= MAX_ARRAY_ITEMS:
        return items
    return items[:MAX_ARRAY_ITEMS] + [f"\u2026 {len(items) - MAX_ARRAY_ITEMS} more items"]


@dataclass
class _Page:
    """One page of key entries plus the cursor that continues it."""

    columns: list[str] = field(default_factory=list)
    entries: list[dict[str, str]] = field(default_factory=list)
    has_more: bool = False
    cursor: str = ""
    length: int | None = None


async def open(record: Mapping[str, Any], *, timeout: float | None = None) -> "RedisEngine":
    """Open one connection to the logical database named by ``record``."""
    params = parse_params(record.get("params"))
    try:
        db_index = int(str(record.get("database_name") or "0").strip() or "0")
    except (TypeError, ValueError):
        raise EngineError(
            "redis logical database must be an integer", code="ConnectionFailed"
        ) from None
    try:
        port = int(record.get("port") or DEFAULT_PORT)
    except (TypeError, ValueError):
        port = DEFAULT_PORT

    client = redis_asyncio.Redis(
        host=str(record.get("host") or DEFAULT_HOST),
        port=port,
        username=record.get("username") or None,
        password=record.get("password") or None,
        db=max(db_index, 0),
        socket_connect_timeout=CONNECT_TIMEOUT_SECONDS,
        socket_timeout=max(float(timeout or DEFAULT_SOCKET_TIMEOUT), DEFAULT_SOCKET_TIMEOUT),
        decode_responses=True,
        # Binary values must not break the browser: decode lossily instead of
        # raising UnicodeDecodeError while the reply is parsed.
        encoding_errors="replace",
        ssl=True if params.get("ssl") else False,
    )

    try:
        # Redis() connects lazily, so verify credentials and reachability now.
        await asyncio.wait_for(client.ping(), timeout=CONNECT_TIMEOUT_SECONDS + 1)
    except (RedisError, OSError, asyncio.TimeoutError, UnicodeDecodeError) as exc:
        await _close_client(client)
        raise EngineError(f"cannot connect to redis: {_message(exc)}", code="ConnectionFailed") from exc

    return RedisEngine(client, db_index=max(db_index, 0))


async def _close_client(client: redis_asyncio.Redis) -> None:
    try:
        await client.aclose()
    except Exception:
        pass


class RedisEngine(Engine):
    name = NAME

    def __init__(self, client: redis_asyncio.Redis, *, db_index: int):
        super().__init__(database=f"db{db_index}", server_version="")
        self._client: redis_asyncio.Redis | None = client
        self._db_index = db_index

    # -- lifecycle ---------------------------------------------------------

    @property
    def _conn(self) -> redis_asyncio.Redis:
        if self._client is None:
            raise EngineError("connection is closed", code="ConnectionFailed")
        return self._client

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is None:
            return
        await _close_client(client)

    # -- server metadata ---------------------------------------------------

    @_translate_errors
    async def version(self) -> str:
        info = await self._conn.info("server")
        version = _as_text(info.get("redis_version")) if isinstance(info, Mapping) else ""
        self._server_version = f"Redis {version}" if version else "Redis"
        return self._server_version

    @_translate_errors
    async def tree(self) -> TreeResult:
        info = await self._conn.info()
        if not isinstance(info, Mapping):
            info = {}
        version = _as_text(info.get("redis_version"))
        if version:
            self._server_version = f"Redis {version}"
        name = f"db{self._db_index}"
        return TreeResult(
            engine=NAME,
            database=name,
            server_version=self._server_version or "Redis",
            schemas=[SchemaInfo(name=name)],
            stats={
                "tables": 0,
                "views": 0,
                "enums": 0,
                "size_bytes": _int_or_none(info.get("used_memory")),
            },
        )

    # -- tables do not exist in redis --------------------------------------

    async def table_data(self, *args: Any, **kwargs: Any):
        raise EngineError(
            "Redis connections do not support table browsing", code="BadRequest"
        )

    async def table_structure(self, *args: Any, **kwargs: Any):
        raise EngineError(
            "Redis connections do not support table browsing", code="BadRequest"
        )

    # -- query editor compatibility ----------------------------------------

    async def run_sql(self, sql: str, limit: int = 1000) -> list[StatementResult]:
        """Run one Redis command so the generic query tab still works.

        ``limit`` does not apply: a command produces exactly one reply row.
        """
        tokens = validate_command(tokenize_command(sql))
        started = time.perf_counter()
        result_type, value, truncated = await self._run(tokens)
        return [
            StatementResult(
                columns=[{"name": "result", "data_type": result_type}],
                rows=[{"result": value}],
                row_count=1,
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
                command=tokens[0].upper(),
                truncated=truncated,
            )
        ]

    # -- command bar -------------------------------------------------------

    async def execute_command(self, command: str) -> dict[str, Any]:
        tokens = validate_command(tokenize_command(command))
        started = time.perf_counter()
        result_type, value, _ = await self._run(tokens)
        return {
            "result_type": result_type,
            "value": value,
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        }

    async def _run(self, tokens: list[str]) -> tuple[str, Any, bool]:
        try:
            raw = await self._conn.execute_command(*tokens)
        except EngineError:
            raise
        except (RedisError, OSError, asyncio.TimeoutError, UnicodeDecodeError) as exc:
            raise EngineError(_message(exc)) from exc
        return _normalise_reply(raw)

    # -- key scanning ------------------------------------------------------

    @_translate_errors
    async def scan_keys(
        self,
        pattern: str = "*",
        type_filter: str | None = None,
        cursor: str = "0",
        count: int = DEFAULT_KEY_PAGE,
    ) -> dict[str, Any]:
        page_size = clamp_int(count, 1, MAX_KEY_PAGE, default=DEFAULT_KEY_PAGE)
        match = (pattern or "*").strip() or "*"

        next_cursor, keys = await self._conn.scan(
            cursor=_cursor_int(cursor), match=match, count=page_size
        )
        keys = [key for key in keys or ()]

        ttl_ms: list[Any] = []
        if keys:
            # One pipeline keeps TYPE/PTTL at two round trips per page instead
            # of two per key.
            pipe = self._conn.pipeline(transaction=False)
            for key in keys:
                pipe.type(key)
                pipe.pttl(key)
            ttl_ms = await pipe.execute()

        entries: list[dict[str, Any]] = []
        for position, key in enumerate(keys):
            key_type = _as_text(ttl_ms[position * 2]) or "none"
            if type_filter and key_type != type_filter:
                continue
            entries.append(
                {
                    "key": key,
                    "type": key_type,
                    "ttl_ms": _ttl_value(ttl_ms[position * 2 + 1]),
                }
            )
        entries.sort(key=lambda entry: entry["key"])

        total_keys: int | None = None
        try:
            total_keys = int(await self._conn.dbsize())
        except (RedisError, TypeError, ValueError):
            total_keys = None

        used_memory_human: str | None = None
        version: str | None = None
        try:
            info = await self._conn.info()
            if isinstance(info, Mapping):
                used_memory_human = _as_text(info.get("used_memory_human")) or None
                version = _as_text(info.get("redis_version")) or None
        except RedisError:
            pass

        return {
            "cursor": str(next_cursor),
            "keys": entries,
            "scanned": len(keys),
            "total_keys": total_keys,
            "used_memory_human": used_memory_human,
            "version": version,
        }

    # -- key detail --------------------------------------------------------

    @_translate_errors
    async def key_detail(
        self, key: str, cursor: str = "0", count: int = DEFAULT_DETAIL_PAGE
    ) -> dict[str, Any]:
        page_size = clamp_int(count, 1, MAX_DETAIL_PAGE, default=DEFAULT_DETAIL_PAGE)
        key_type = _as_text(await self._conn.type(key)) or "none"
        if key_type == "none":
            return {
                "key": key,
                "type": "none",
                "ttl_ms": None,
                "encoding": None,
                "memory_bytes": None,
                "length": None,
                "columns": [],
                "entries": [],
                "has_more": False,
                "cursor": "",
            }

        ttl_raw = await self._conn.pttl(key)
        try:
            encoding_raw = await self._conn.object("encoding", key)
        except RedisError:
            # OBJECT does not exist on very old servers and can be denied by
            # ACLs; the metadata row degrades to "encoding unavailable".
            encoding_raw = None

        memory_bytes: int | None = None
        try:
            memory_raw = await self._conn.memory_usage(key)
            memory_bytes = _int_or_none(memory_raw)
        except RedisError:
            # MEMORY USAGE needs Redis 4.0 and may be restricted by ACLs.
            memory_bytes = None

        page = await self._page(key_type, key, cursor, page_size)

        return {
            "key": key,
            "type": key_type,
            "ttl_ms": _ttl_value(ttl_raw),
            "encoding": _as_text(encoding_raw) or None,
            "memory_bytes": memory_bytes,
            "length": page.length,
            "columns": page.columns,
            "entries": page.entries,
            "has_more": page.has_more,
            "cursor": page.cursor,
        }

    async def _page(
        self, key_type: str, key: str, cursor: str, count: int
    ) -> _Page:
        handlers = {
            "string": self._string_page,
            "hash": self._hash_page,
            "list": self._list_page,
            "set": self._set_page,
            "zset": self._zset_page,
            "stream": self._stream_page,
        }
        handler = handlers.get(key_type)
        if handler is None:
            return _Page(length=None)
        return await handler(key, cursor, count)

    async def _string_page(self, key: str, cursor: str, count: int) -> _Page:
        pipe = self._conn.pipeline(transaction=False)
        pipe.get(key)
        pipe.strlen(key)
        raw, length = await pipe.execute()

        text = _as_text(raw)
        value, is_json = _pretty_json(text)
        return _Page(
            columns=["Format", "Value"],
            entries=[{"a": "json" if is_json else "text", "b": value}],
            length=_int_or_none(length),
        )

    async def _hash_page(self, key: str, cursor: str, count: int) -> _Page:
        next_cursor, mapping = await self._conn.hscan(
            key, _cursor_int(cursor), count=count
        )
        fields = mapping if isinstance(mapping, Mapping) else {}
        entries = [
            {"a": _truncate(_as_text(field)), "b": _truncate(_as_text(value))}
            for field, value in sorted(fields.items(), key=lambda item: str(item[0]))
        ]
        return _Page(
            columns=["Field", "Value"],
            entries=entries,
            has_more=str(next_cursor) != "0",
            cursor=str(next_cursor),
            length=_int_or_none(await self._conn.hlen(key)),
        )

    async def _list_page(self, key: str, cursor: str, count: int) -> _Page:
        offset = _cursor_int(cursor)
        length = _int_or_none(await self._conn.llen(key)) or 0
        values = await self._conn.lrange(key, offset, offset + count - 1) if length else []
        entries = [
            {"a": str(offset + index), "b": _truncate(_as_text(value))}
            for index, value in enumerate(values)
        ]
        next_offset = offset + len(values)
        return _Page(
            columns=["Index", "Value"],
            entries=entries,
            has_more=next_offset < length,
            cursor=str(next_offset),
            length=length,
        )

    async def _set_page(self, key: str, cursor: str, count: int) -> _Page:
        next_cursor, members = await self._conn.sscan(
            key, _cursor_int(cursor), count=count
        )
        ordered = sorted(_as_text(member) for member in members or ())
        # SSCAN cursors are hashed bucket indexes, not offsets, so the row
        # number restarts on every page.
        entries = [
            {"a": str(index + 1), "b": _truncate(member)}
            for index, member in enumerate(ordered)
        ]
        return _Page(
            columns=["#", "Member"],
            entries=entries,
            has_more=str(next_cursor) != "0",
            cursor=str(next_cursor),
            length=_int_or_none(await self._conn.scard(key)),
        )

    async def _zset_page(self, key: str, cursor: str, count: int) -> _Page:
        offset = _cursor_int(cursor)
        length = _int_or_none(await self._conn.zcard(key)) or 0
        pairs = (
            await self._conn.zrevrange(key, offset, offset + count - 1, withscores=True)
            if length
            else []
        )
        entries = [
            {"a": _format_number(score), "b": _truncate(_as_text(member))}
            for member, score in pairs
        ]
        next_offset = offset + len(pairs)
        return _Page(
            columns=["Score", "Member"],
            entries=entries,
            has_more=next_offset < length,
            cursor=str(next_offset),
            length=length,
        )

    async def _stream_page(self, key: str, cursor: str, count: int) -> _Page:
        length = _int_or_none(await self._conn.xlen(key)) or 0
        if str(cursor or "0") not in ("", "0"):
            # Streams are only shown one page deep; there is no cursor to resume.
            return _Page(columns=["Entry ID", "Fields"], length=length)

        rows = await self._conn.xrevrange(key, max="+", min="-", count=count)
        entries = []
        for entry_id, fields in rows:
            rendered = "  ".join(
                f"{_as_text(name)}={_as_text(value)}"
                for name, value in (fields or {}).items()
            )
            entries.append(
                {"a": _truncate(_as_text(entry_id)), "b": _truncate(rendered)}
            )
        return _Page(
            columns=["Entry ID", "Fields"],
            entries=entries,
            has_more=length > count,
            cursor="",
            length=length,
        )

    # -- key mutations -----------------------------------------------------

    @_translate_errors
    async def set_ttl(self, key: str, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            changed = await self._conn.persist(key)
        else:
            changed = await self._conn.expire(key, int(ttl_seconds))
        if not changed:
            raise EngineError(f"no such key: {key}", code="QueryFailed")

    @_translate_errors
    async def rename_key(self, key: str, new_key: str) -> None:
        if key == new_key:
            raise EngineError(
                "the new key name is the same as the current one", code="BadRequest"
            )
        if not await self._conn.exists(key):
            raise EngineError(f"no such key: {key}", code="QueryFailed")
        if await self._conn.exists(new_key):
            raise EngineError(f"key already exists: {new_key}", code="QueryFailed")
        await self._conn.rename(key, new_key)

    @_translate_errors
    async def delete_key(self, key: str) -> bool:
        return int(await self._conn.delete(key)) > 0
