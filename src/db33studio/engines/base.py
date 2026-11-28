"""Shared engine contract, value helpers and dialect helpers.

An engine wraps exactly one open connection to one target database. Engines are
created by ``engines.registry.open_engine`` and closed by that same context
manager; nothing else may hold one open across requests.

Every engine module (``sqlite.py``, ``postgres.py``, ``mysql.py``, ``redis.py``)
lives next to this file and exposes one entry point::

    async def open(record: Mapping[str, Any], *, timeout: float | None = None) -> Engine

``record`` is a saved connection row: ``engine``, ``host``, ``port``,
``username``, ``password``, ``database_name``, ``file_path`` and ``params``
(JSON text or a dict). ``timeout`` is a connect budget in seconds, or ``None``
for the driver default.

Rules that keep the four engines interchangeable:

- Every driver exception becomes ``EngineError`` with code ``QueryFailed``
  (statement failures) or ``ConnectionFailed`` (cannot connect). Messages are
  shown to the user: never put the password or a DSN that contains it in one.
- Identifiers coming from the UI are validated with ``safe_ident`` and rendered
  with ``quote_ident`` / ``qualified``. Values are always placeholders.
- Values leaving an engine go through ``jsonify_value`` so the response is
  JSON-safe.
- This module must stay framework-free: no FastAPI or HTTP imports.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, ClassVar, Literal
from uuid import UUID

#: Largest page ``/table`` accepts.
MAX_PAGE_SIZE = 1000

#: Largest number of rows ``/query`` ever hands back.
MAX_QUERY_ROWS = 500

#: Bytes previewed from a binary value before truncating.
MAX_BYTES_PREVIEW = 4096

#: Driver messages are echoed to the client, but never longer than this.
MAX_ERROR_LENGTH = 800

ENGINE_NAMES = ("postgres", "mysql", "sqlite", "redis")

IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*\Z")

_DOLLAR_TAG_RE = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*\$|\$\$")

_COMMAND_RE = re.compile(
    r"^\s*(?:--[^\n]*(?:\n|$)|/\*.*?\*/|\s)*([A-Za-z]+)", re.DOTALL
)


class EngineError(Exception):
    """A target-database failure, already safe to show to the user.

    ``code`` is the errcode the API returns: ``QueryFailed`` for statements,
    ``ConnectionFailed`` when the connection cannot be opened, ``BadRequest``
    for rejected input and ``NotFound`` for a missing target object.
    """

    def __init__(self, message: str, code: str = "QueryFailed"):
        super().__init__(message)
        self.message = truncate_message(str(message))
        self.code = code

    def __str__(self) -> str:
        return self.message


def truncate_message(message: str, limit: int = MAX_ERROR_LENGTH) -> str:
    """Trim a driver message so it fits the error envelope."""
    text = " ".join(str(message).split())
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "\u2026"


# -- identifiers -----------------------------------------------------------


def safe_ident(name: str, field: str = "identifier") -> str:
    """Validate an identifier from the UI and return it unchanged."""
    if not isinstance(name, str) or IDENTIFIER_RE.match(name) is None:
        raise EngineError(f"invalid {field}: {name!r}", code="BadRequest")
    return name


def quote_ident(name: str, engine: str = "sqlite") -> str:
    """Quote an identifier for the dialect (backticks for MySQL)."""
    if engine == "mysql":
        return "`" + name.replace("`", "``") + "`"
    return '"' + name.replace('"', '""') + '"'


def qualified(schema: str | None, table: str, engine: str = "sqlite") -> str:
    """Render ``schema.table`` with both parts quoted."""
    if schema:
        return f"{quote_ident(schema, engine)}.{quote_ident(table, engine)}"
    return quote_ident(table, engine)


# -- sql statements --------------------------------------------------------


def _skip_quoted(sql: str, index: int, quote: str) -> int:
    """Return the index just past the closing quote."""
    length = len(sql)
    position = index + 1
    while position < length:
        char = sql[position]
        if char == "\\" and quote != "`":
            position += 2
            continue
        if char == quote:
            if position + 1 < length and sql[position + 1] == quote:
                position += 2
                continue
            return position + 1
        position += 1
    return length


def split_statements(sql: str) -> list[str]:
    """Split a script on top-level semicolons.

    Handles single/double/backtick quotes (with backslash escapes and doubled
    quotes), ``--`` and ``/* */`` comments, and PostgreSQL dollar quoting.
    Empty statements are dropped.
    """
    statements: list[str] = []
    length = len(sql)
    index = 0
    start = 0

    while index < length:
        char = sql[index]

        if sql.startswith("--", index):
            newline = sql.find("\n", index + 2)
            index = length if newline == -1 else newline + 1
            continue

        if sql.startswith("/*", index):
            end = sql.find("*/", index + 2)
            index = length if end == -1 else end + 2
            continue

        if char in ("'", '"', "`"):
            index = _skip_quoted(sql, index, char)
            continue

        if char == "$":
            tag_match = _DOLLAR_TAG_RE.match(sql, index)
            if tag_match is not None:
                tag = tag_match.group(0)
                end = sql.find(tag, tag_match.end())
                index = length if end == -1 else end + len(tag)
                continue

        if char == ";":
            statements.append(sql[start:index])
            start = index + 1

        index += 1

    statements.append(sql[start:])
    return [statement.strip() for statement in statements if statement.strip()]


def statement_command(statement: str) -> str | None:
    """First keyword of a statement, upper-cased, skipping leading comments."""
    match = _COMMAND_RE.match(statement)
    return None if match is None else match.group(1).upper()


# -- values ----------------------------------------------------------------


def jsonify_value(value: Any) -> Any:
    """Convert a driver value into something ``json.dumps`` accepts."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        text = "0x" + raw[:MAX_BYTES_PREVIEW].hex()
        return text + "\u2026" if len(raw) > MAX_BYTES_PREVIEW else text
    if isinstance(value, (dict, list, tuple, set)):
        payload = list(value) if isinstance(value, set) else value
        return json.dumps(payload, default=str)
    return str(value)


def clamp_int(
    value: Any,
    low: int,
    high: int,
    default: int | None = None,
) -> int:
    """Coerce ``value`` to an int inside ``[low, high]``."""
    fallback = low if default is None else default
    if value is None or isinstance(value, bool):
        number = fallback
    else:
        try:
            number = int(value)
        except (TypeError, ValueError):
            number = fallback
    return max(low, min(high, number))


def parse_params(raw: Any) -> dict[str, Any]:
    """Read the stored ``params`` JSON column (or an already-parsed dict)."""
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, (str, bytes, bytearray)) and raw:
        try:
            data = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            return {}
        return dict(data) if isinstance(data, dict) else {}
    return {}


def description_columns(
    description: Sequence[Sequence[Any]] | None,
) -> list[dict[str, str]]:
    """Turn a DB-API ``cursor.description`` into ``[{name, data_type}]``.

    SQLite reports no type code, so those columns fall back to ``text``.
    """
    columns: list[dict[str, str]] = []
    for item in description or ():
        name = str(item[0])
        type_code = item[1] if len(item) > 1 else None
        data_type = type_code if isinstance(type_code, str) and type_code else "text"
        columns.append({"name": name, "data_type": data_type})
    return columns


def rows_from_cursor(
    rows: Sequence[Sequence[Any]],
    description: Sequence[Sequence[Any]] | None,
) -> list[dict[str, Any]]:
    """Map cursor rows onto ``{column_name: jsonified value}`` dicts."""
    names = [str(item[0]) for item in description or ()]
    result: list[dict[str, Any]] = []
    for row in rows:
        values = tuple(row)
        result.append(
            {
                name: jsonify_value(values[position]) if position < len(values) else None
                for position, name in enumerate(names)
            }
        )
    return result


# -- result shapes ---------------------------------------------------------


@dataclass
class ColumnInfo:
    """One column, covering both the data and the structure response shapes."""

    name: str
    data_type: str
    nullable: bool = True
    default: str | None = None
    is_primary_key: bool = False
    is_foreign_key: bool = False
    references: str | None = None
    is_indexed: bool = False
    check: str | None = None
    comment: str | None = None

    def as_table_column(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "data_type": self.data_type,
            "nullable": self.nullable,
            "default": self.default,
            "is_primary_key": self.is_primary_key,
            "is_foreign_key": self.is_foreign_key,
            "references": self.references,
        }

    def as_structure_column(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "data_type": self.data_type,
            "nullable": self.nullable,
            "default": self.default,
            "is_primary_key": self.is_primary_key,
            "is_foreign_key": self.is_foreign_key,
            "is_indexed": self.is_indexed,
            "check": self.check,
            "comment": self.comment,
        }


@dataclass
class TableSummary:
    name: str
    kind: Literal["table", "view"] = "table"
    row_estimate: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "row_estimate": self.row_estimate,
        }


@dataclass
class EnumType:
    name: str
    values: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "values": list(self.values)}


@dataclass
class SchemaInfo:
    name: str
    tables: list[TableSummary] = field(default_factory=list)
    enums: list[EnumType] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "tables": [table.to_dict() for table in self.tables],
            "enums": [enum.to_dict() for enum in self.enums],
        }


@dataclass
class TreeResult:
    engine: str
    database: str | None
    server_version: str
    schemas: list[SchemaInfo] = field(default_factory=list)
    stats: dict[str, Any] = field(
        default_factory=lambda: {"tables": 0, "views": 0, "enums": 0, "size_bytes": None}
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "engine": self.engine,
            "database": self.database,
            "server_version": self.server_version,
            "schemas": [schema.to_dict() for schema in self.schemas],
            "stats": dict(self.stats),
        }


@dataclass
class TableData:
    columns: list[ColumnInfo]
    rows: list[dict[str, Any]]
    total_rows: int
    limit: int
    offset: int
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "columns": [column.as_table_column() for column in self.columns],
            "rows": self.rows,
            "total_rows": self.total_rows,
            "returned_rows": len(self.rows),
            "limit": self.limit,
            "offset": self.offset,
            "duration_ms": self.duration_ms,
        }


@dataclass
class StatementResult:
    columns: list[dict[str, str]] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)
    row_count: int = 0
    duration_ms: float = 0.0
    command: str | None = None
    truncated: bool = False
    id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "columns": list(self.columns),
            "rows": self.rows,
            "row_count": self.row_count,
            "duration_ms": self.duration_ms,
            "command": self.command,
            "truncated": self.truncated,
        }


def assign_statement_ids(statements: list[StatementResult], sql: str) -> None:
    """Stamp each result with an id derived from the statement that produced it.

    The UI keys its result tabs by these ids. Deriving them from the statement
    text rather than from the run or the position means a re-run of an edited
    script keeps the nodes of the statements it still contains, so the ones
    that moved can animate. Identical statements are numbered in order of
    appearance to keep the ids unique.
    """
    sources = split_statements(sql)
    seen: dict[str, int] = {}

    for index, result in enumerate(statements):
        text = sources[index] if index < len(sources) else ""
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
        occurrence = seen.get(digest, 0)
        seen[digest] = occurrence + 1
        result.id = f"{digest}-{occurrence}"



# -- the engine ------------------------------------------------------------


class Engine(ABC):
    """One open connection to a target database.

    ``server_version`` is the display string used by the schema tree;
    ``version()`` returns the same string, kept async because networked drivers
    query it. Implementations should set ``self._server_version`` before their
    module-level ``open()`` returns.
    """

    name: ClassVar[str] = ""

    def __init__(self, *, database: str | None = None, server_version: str = "") -> None:
        self.database = database
        self._server_version = server_version

    @property
    def engine(self) -> str:
        return self.name

    @property
    def server_version(self) -> str:
        return self._server_version

    async def version(self) -> str:
        return self._server_version

    @abstractmethod
    async def close(self) -> None:
        """Release the connection. Must be safe to call twice."""

    @abstractmethod
    async def tree(self) -> TreeResult:
        """Schemas, tables, views and enum types visible to the user."""

    @abstractmethod
    async def table_data(
        self,
        schema: str | None,
        table: str,
        *,
        where: str | None = None,
        order_by: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> TableData:
        """A page of rows, the column header and the count for the same filter."""

    @abstractmethod
    async def table_structure(self, schema: str | None, table: str) -> dict[str, Any]:
        """DDL, columns, constraints, indexes and foreign keys as plain dicts."""

    @abstractmethod
    async def run_sql(self, sql: str, limit: int = 1000) -> list[StatementResult]:
        """Run a script; one result per statement, rows capped at ``limit``."""
