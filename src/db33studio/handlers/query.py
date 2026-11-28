import asyncio
import time

from fastapi import APIRouter, Depends
import aiosqlite
from pydantic import BaseModel, Field

from ..db import get_db
from ..engines.base import (
    MAX_QUERY_ROWS,
    EngineError,
    assign_statement_ids,
    clamp_int,
)
from ..engines.registry import open_engine
from .deps import query_timeout, raise_engine_error, require_record
from ..lib.response import StandardResponse, fail, fail_quiet

router = APIRouter()


class QueryRequest(BaseModel):
    sql: str = Field(min_length=1)
    limit: int = 1000


@router.post("/connections/{connection_id}/query")
async def run_query(
    connection_id: int,
    payload: QueryRequest,
    conn: aiosqlite.Connection = Depends(get_db),
):
    if not payload.sql.strip():
        fail_quiet("BadRequest", "sql is required")

    record = await require_record(conn, connection_id)
    timeout = query_timeout()
    limit = clamp_int(payload.limit, 1, MAX_QUERY_ROWS, default=1000)
    started = time.perf_counter()

    try:
        async with open_engine(record, timeout=timeout) as engine:
            # A Redis engine treats the body as one command and answers with a
            # single statement result, so the query tab works for both kinds.
            statements = await asyncio.wait_for(
                engine.run_sql(payload.sql, limit), timeout=timeout
            )
            assign_statement_ids(statements, payload.sql)
    except EngineError as exc:
        raise_engine_error(exc)
    except TimeoutError:
        fail("query", "QueryFailed", f"query timed out after {timeout:g}s")

    data = {
        "statements": [statement.to_dict() for statement in statements],
        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
    }
    return StandardResponse("ok", data=data).success()
