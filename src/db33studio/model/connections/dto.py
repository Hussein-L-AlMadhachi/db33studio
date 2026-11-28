from typing import Any, Literal

from pydantic import BaseModel, Field

from ...engines.base import parse_params

EngineName = Literal["postgres", "mysql", "sqlite", "redis"]


class ConnectionInput(BaseModel):
    """Body of ``POST /connections`` and ``POST /connections/test``."""

    name: str = Field(min_length=1, max_length=200)
    engine: EngineName
    host: str | None = None
    port: int | None = None
    username: str | None = None
    password: str | None = None
    database: str | None = None
    file_path: str | None = None
    params: dict[str, Any] | None = None


class ConnectionPatch(BaseModel):
    """Body of ``PATCH /connections/{id}``; every field is optional."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    engine: EngineName | None = None
    host: str | None = None
    port: int | None = None
    username: str | None = None
    password: str | None = None
    database: str | None = None
    file_path: str | None = None
    params: dict[str, Any] | None = None


class ConnectionOut(BaseModel):
    """A saved connection as the API shows it. Never carries the password."""

    id: int
    name: str
    engine: EngineName
    host: str | None = None
    port: int | None = None
    username: str | None = None
    database: str | None = None
    file_path: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    has_password: bool = False
    last_used_at: str | None = None
    created_at: str
    updated_at: str

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "ConnectionOut":
        return cls(
            id=int(record["id"]),
            name=str(record["name"]),
            engine=record["engine"],
            host=record.get("host"),
            port=record.get("port"),
            username=record.get("username"),
            database=record.get("database_name"),
            file_path=record.get("file_path"),
            params=parse_params(record.get("params")),
            has_password=bool(record.get("password")),
            last_used_at=record.get("last_used_at"),
            created_at=str(record["created_at"]),
            updated_at=str(record["updated_at"]),
        )
