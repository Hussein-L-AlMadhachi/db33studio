from typing import Any, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field, model_validator

TabKind = Literal["table", "query"]
TabView = Literal["data", "structure"]

# JSON keys are the words the frontend uses (schema, table, where, limit,
# offset); the python names match the metadata database columns.


class TabInput(BaseModel):
    """One open tab, as the frontend owns and sends it."""

    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    kind: TabKind
    title: str = Field(min_length=1, max_length=200)
    schema_name: str | None = Field(default=None, alias="schema")
    table_name: str | None = Field(default=None, alias="table")
    sql: str | None = Field(default=None, max_length=200000)
    view: TabView | None = None
    where_clause: str | None = Field(default=None, alias="where")
    order_by: str | None = None
    row_limit: int | None = Field(default=None, alias="limit")
    row_offset: int | None = Field(default=None, alias="offset")


class TabsPayload(BaseModel):
    """Body of ``PUT /connections/{id}/tabs``: the whole tab set, in order."""

    tabs: list[TabInput] = Field(default_factory=list, max_length=200)
    active_tab_id: str | None = None

    @model_validator(mode="after")
    def _unique_tab_ids(self) -> "TabsPayload":
        # Duplicate ids would collide on the (connection_id, id) primary key.
        seen: set[str] = set()
        for tab in self.tabs:
            if tab.id in seen:
                raise ValueError(f"duplicate tab id: {tab.id!r}")
            seen.add(tab.id)
        return self


class TabOut(TabInput):
    """A stored tab; same JSON shape as ``TabInput``."""

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "TabOut":
        return cls(
            id=str(record["id"]),
            kind=record["kind"],
            title=str(record["title"]),
            schema_name=record.get("schema_name"),
            table_name=record.get("table_name"),
            sql=record.get("sql"),
            view=record.get("view"),
            where_clause=record.get("where_clause"),
            order_by=record.get("order_by"),
            row_limit=record.get("row_limit"),
            row_offset=record.get("row_offset"),
        )
