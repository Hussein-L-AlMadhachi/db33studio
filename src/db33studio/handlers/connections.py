from fastapi import APIRouter, Depends
import aiosqlite

from ..db import get_db
from ..engines.registry import test_engine
from ..lib.response import StandardResponse, fail_quiet
from ..model.connections.dto import ConnectionInput, ConnectionOut, ConnectionPatch
from ..model.connections.service import ConnectionsService, record_from_input

router = APIRouter()


def _serialise(connection: ConnectionOut) -> dict:
    return connection.model_dump()


@router.get("")
async def list_connections(conn: aiosqlite.Connection = Depends(get_db)):
    connections = await ConnectionsService(conn).list()
    return StandardResponse(
        "ok", data={"connections": [_serialise(item) for item in connections]}
    ).success()


@router.post("")
async def create_connection(
    payload: ConnectionInput, conn: aiosqlite.Connection = Depends(get_db)
):
    try:
        connection = await ConnectionsService(conn).create(payload)
    except ValueError as exc:
        fail_quiet("BadRequest", str(exc))

    return StandardResponse("ok", data={"connection": _serialise(connection)}).success()


@router.patch("/{connection_id}")
async def update_connection(
    connection_id: int,
    payload: ConnectionPatch,
    conn: aiosqlite.Connection = Depends(get_db),
):
    try:
        connection = await ConnectionsService(conn).update(connection_id, payload)
    except ValueError as exc:
        fail_quiet("BadRequest", str(exc))

    if connection is None:
        fail_quiet("NotFound", f"connection {connection_id} was not found", 404)

    return StandardResponse("ok", data={"connection": _serialise(connection)}).success()


@router.delete("/{connection_id}")
async def delete_connection(
    connection_id: int, conn: aiosqlite.Connection = Depends(get_db)
):
    deleted = await ConnectionsService(conn).delete(connection_id)
    if not deleted:
        fail_quiet("NotFound", f"connection {connection_id} was not found", 404)

    return StandardResponse("ok", data={"deleted": True}).success()


@router.post("/{connection_id}/touch")
async def touch_connection(
    connection_id: int, conn: aiosqlite.Connection = Depends(get_db)
):
    touched = await ConnectionsService(conn).touch(connection_id)
    if not touched:
        fail_quiet("NotFound", f"connection {connection_id} was not found", 404)

    return StandardResponse("ok", data={"ok": True}).success()


@router.post("/test")
async def test_unsaved_connection(payload: ConnectionInput):
    try:
        record = record_from_input(payload)
    except ValueError as exc:
        fail_quiet("BadRequest", str(exc))

    return StandardResponse("ok", data=await test_engine(record)).success()


@router.post("/{connection_id}/test")
async def test_saved_connection(
    connection_id: int, conn: aiosqlite.Connection = Depends(get_db)
):
    record = await ConnectionsService(conn).fetch_record(connection_id)
    if record is None:
        fail_quiet("NotFound", f"connection {connection_id} was not found", 404)

    return StandardResponse("ok", data=await test_engine(record)).success()
