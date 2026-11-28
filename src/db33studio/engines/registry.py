"""Turn a saved connection row into an open engine.

Each engine module is imported lazily so the app boots before every driver is
written: a request that needs a missing module gets
``EngineError("... engine is not available yet")`` instead of a crash at import
time.

Every engine module must expose::

    async def open(record, *, timeout=None) -> Engine
"""

from __future__ import annotations

import importlib
import time
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from typing import Any

from .base import Engine, EngineError, truncate_message

_ENGINE_MODULES = {
    "postgres": "db33studio.engines.postgres",
    "mysql": "db33studio.engines.mysql",
    "sqlite": "db33studio.engines.sqlite",
    "redis": "db33studio.engines.redis",
}

#: Fallbacks for records that predate the defaults in ``ConnectionsService``.
_ENGINE_DEFAULTS: dict[str, dict[str, Any]] = {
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
        "database_name": None,
    },
    "redis": {
        "host": "localhost",
        "port": 6379,
        "username": None,
        "database_name": "0",
    },
    "sqlite": {},
}


def _load_module(engine_name: str):
    module_name = _ENGINE_MODULES.get(engine_name)
    if module_name is None:
        raise EngineError(f"unsupported engine: {engine_name!r}", code="ConnectionFailed")
    try:
        return importlib.import_module(module_name)
    except ImportError as exc:
        raise EngineError(
            f"{engine_name} engine is not available yet", code="ConnectionFailed"
        ) from exc


def _engine_name(record: Mapping[str, Any]) -> str:
    return str(record.get("engine") or "").strip().lower()


def _with_defaults(record: Mapping[str, Any]) -> dict[str, Any]:
    """Fill missing host/port/username/database so an engine never sees nulls."""
    prepared = dict(record)
    defaults = _ENGINE_DEFAULTS.get(_engine_name(record), {})
    for field, value in defaults.items():
        current = prepared.get(field)
        if current is None or (isinstance(current, str) and not current.strip()):
            prepared[field] = value
    return prepared


@asynccontextmanager
async def open_engine(
    record: Mapping[str, Any],
    *,
    timeout: float | None = None,
) -> AsyncGenerator[Engine, None]:
    """Open one engine for ``record`` and always close it again."""
    module = _load_module(_engine_name(record))
    engine = await module.open(_with_defaults(record), timeout=timeout)
    try:
        yield engine
    finally:
        await engine.close()


async def test_engine(record: Mapping[str, Any], *, timeout: float | None = 10.0) -> dict[str, Any]:
    """Connect, read the version, disconnect. Never raises."""
    started = time.perf_counter()

    def elapsed() -> float:
        return round((time.perf_counter() - started) * 1000, 1)

    try:
        async with open_engine(record, timeout=timeout) as engine:
            version = await engine.version()
        return {
            "ok": True,
            "message": "connected",
            "version": version,
            "latency_ms": elapsed(),
        }
    except EngineError as exc:
        return {
            "ok": False,
            "message": truncate_message(exc.message),
            "version": None,
            "latency_ms": elapsed(),
        }
    except Exception as exc:  # a driver error that escaped its engine
        return {
            "ok": False,
            "message": truncate_message(str(exc)),
            "version": None,
            "latency_ms": elapsed(),
        }
