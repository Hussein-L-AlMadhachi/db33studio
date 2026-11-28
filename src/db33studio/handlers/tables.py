from fastapi import APIRouter, Depends, Query
import aiosqlite

from ..db import get_db
from ..engines.base import EngineError
from ..engines.registry import open_engine
from .deps import (
    query_timeout,
    raise_engine_error,
    require_record,
    require_sql_record,
)
from ..lib.response import StandardResponse

router = APIRouter()


@router.get("/connections/{connection_id}/tree")
async def connection_tree(
    connection_id: int, conn: aiosqlite.Connection = Depends(get_db)
):
    # Redis has no tables, but its tree still carries the server metadata the
    # shell displays, so only the table endpoints reject it.
    record = await require_record(conn, connection_id)
    try:
        async with open_engine(record, timeout=query_timeout()) as engine:
            tree = await engine.tree()
    except EngineError as exc:
        raise_engine_error(exc)

    return StandardResponse("ok", data=tree.to_dict()).success()


@router.get("/connections/{connection_id}/table")
async def table_data(
    connection_id: int,
    table: str = Query(..., min_length=1),
    schema: str | None = Query(default=None),
    where: str | None = Query(default=None),
    order_by: str | None = Query(default=None),
    limit: int = Query(default=100),
    offset: int = Query(default=0),
    conn: aiosqlite.Connection = Depends(get_db),
):
    record = await require_sql_record(conn, connection_id)
    try:
        async with open_engine(record, timeout=query_timeout()) as engine:
            data = await engine.table_data(
                schema,
                table,
                where=where,
                order_by=order_by,
                limit=limit,
                offset=offset,
            )
    except EngineError as exc:
        raise_engine_error(exc)

    return StandardResponse("ok", data=data.to_dict()).success()


@router.get("/connections/{connection_id}/table/structure")
async def table_structure(
    connection_id: int,
    table: str = Query(..., min_length=1),
    schema: str | None = Query(default=None),
    conn: aiosqlite.Connection = Depends(get_db),
):
    record = await require_sql_record(conn, connection_id)
    try:
        async with open_engine(record, timeout=query_timeout()) as engine:
            structure = await engine.table_structure(schema, table)
    except EngineError as exc:
        raise_engine_error(exc)

    return StandardResponse("ok", data=structure).success()
