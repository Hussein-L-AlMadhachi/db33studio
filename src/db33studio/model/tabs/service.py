import aiosqlite

from ...db import DB
from .dto import TabOut, TabsPayload

_INSERT_TAB = """
insert into tabs (
    connection_id, id, position, kind, title, schema_name, table_name, sql,
    view, where_clause, order_by, row_limit, row_offset
) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

_UPSERT_WORKSPACE = """
insert into workspaces (connection_id, active_tab_id) values (?, ?)
on conflict(connection_id) do update
set active_tab_id = excluded.active_tab_id, updated_at = datetime('now')
"""


class TabsService:
    """Owns every query against the ``tabs`` and ``workspaces`` tables."""

    db: DB

    def __init__(self, conn: aiosqlite.Connection):
        self.db = DB(conn)

    async def list(self, connection_id: int) -> tuple[list[TabOut], str | None]:
        rows = await self.db.fetchAll(
            "SELECT * FROM tabs WHERE connection_id = ? ORDER BY position ASC",
            connection_id,
        )
        workspace = await self.db.fetchOne(
            "SELECT active_tab_id FROM workspaces WHERE connection_id = ?",
            connection_id,
        )
        active_tab_id = None if workspace is None else workspace["active_tab_id"]
        return [TabOut.from_record(row) for row in rows], active_tab_id

    async def replace(self, connection_id: int, payload: TabsPayload) -> int:
        """Swap the whole tab set; position comes from the order of the array."""
        async with self.db.transaction() as tx:
            await tx.execute("DELETE FROM tabs WHERE connection_id = ?", connection_id)
            for position, tab in enumerate(payload.tabs):
                await tx.execute(
                    _INSERT_TAB,
                    connection_id,
                    tab.id,
                    position,
                    tab.kind,
                    tab.title,
                    tab.schema_name,
                    tab.table_name,
                    tab.sql,
                    tab.view,
                    tab.where_clause,
                    tab.order_by,
                    tab.row_limit,
                    tab.row_offset,
                )
            await tx.execute(_UPSERT_WORKSPACE, connection_id, payload.active_tab_id)

        return len(payload.tabs)
