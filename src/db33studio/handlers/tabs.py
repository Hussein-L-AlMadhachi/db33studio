"""Workspace tabs: the query/table tabs left open per connection."""

import aiosqlite
from fastapi import APIRouter, Depends

from ..db import get_db
from ..lib.response import StandardResponse
from ..model.tabs.dto import TabOut, TabsPayload
from ..model.tabs.service import TabsService
from .deps import require_record

router = APIRouter()


def _serialise(tab: TabOut) -> dict:
    return tab.model_dump(by_alias=True)


@router.get("/{connection_id}/tabs")
async def list_tabs(connection_id: int, conn: aiosqlite.Connection = Depends(get_db)):
    await require_record(conn, connection_id)
    tabs, active_tab_id = await TabsService(conn).list(connection_id)

    return StandardResponse(
        "ok",
        data={
            "tabs": [_serialise(tab) for tab in tabs],
            "active_tab_id": active_tab_id,
        },
    ).success()


@router.put("/{connection_id}/tabs")
async def replace_tabs(
    connection_id: int,
    payload: TabsPayload,
    conn: aiosqlite.Connection = Depends(get_db),
):
    await require_record(conn, connection_id)
    saved = await TabsService(conn).replace(connection_id, payload)

    return StandardResponse("ok", data={"saved": saved}).success()
