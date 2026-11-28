"""SQLite engine: schema tree, table data, structure and script execution.

Opened read/write unless ``params.read_only`` is true, in which case the file is
opened with ``mode=ro`` so SQLite itself rejects writes.
"""

from __future__ import annotations

import re
import sqlite3
import time
from collections.abc import Mapping, Sequence
from functools import wraps
from pathlib import Path
from typing import Any

import aiosqlite

from .base import (
    MAX_PAGE_SIZE,
    MAX_QUERY_ROWS,
    ColumnInfo,
    Engine,
    EngineError,
    StatementResult,
    TableData,
    TableSummary,
    TreeResult,
    SchemaInfo,
    clamp_int,
    description_columns,
    parse_params,
    qualified,
    quote_ident,
    rows_from_cursor,
    safe_ident,
    split_statements,
    statement_command,
)

NAME = "sqlite"
DEFAULT_SCHEMA = "main"

_BUSY_TIMEOUT_MS = 5000

_CHECK_RE = re.compile(r"\bCHECK\s*\(", re.IGNORECASE)


def _translate_errors(method):
    """Report any sqlite failure as an ``EngineError`` (HTTP 400), never a 500."""

    @wraps(method)
    async def wrapper(self, *args, **kwargs):
        try:
            return await method(self, *args, **kwargs)
        except sqlite3.Error as exc:
            raise EngineError(str(exc)) from exc

    return wrapper


async def open(record: Mapping[str, Any], *, timeout: float | None = None) -> "SQLiteEngine":
    """Open the database file named by ``file_path``."""
    raw_path = str(record.get("file_path") or "").strip()
    if not raw_path:
        raise EngineError(
            "no file path configured for this sqlite connection",
            code="ConnectionFailed",
        )

    params = parse_params(record.get("params"))
    read_only = bool(params.get("read_only"))
    target = Path(raw_path).expanduser()

    if read_only and not target.is_file():
        raise EngineError(f"database file not found: {raw_path}", code="ConnectionFailed")
    if not read_only:
        parent = target.parent
        if str(parent) not in ("", "."):
            parent.mkdir(parents=True, exist_ok=True)

    connection: aiosqlite.Connection | None = None
    try:
        if read_only:
            uri = f"{target.resolve().as_uri()}?mode=ro"
            connection = await aiosqlite.connect(uri, uri=True, timeout=timeout or 5.0)
        else:
            connection = await aiosqlite.connect(
                str(target), timeout=timeout or 5.0
            )
        connection.row_factory = None
        await connection.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS}")
        await connection.execute("PRAGMA foreign_keys = ON")
        if not read_only:
            await connection.execute("PRAGMA journal_mode = WAL")
        await connection.commit()
    except (sqlite3.Error, OSError) as exc:
        if connection is not None:
            await connection.close()
        raise EngineError(
            f"cannot open sqlite database: {exc}", code="ConnectionFailed"
        ) from exc

    return SQLiteEngine(connection, file_path=str(target), read_only=read_only)


class SQLiteEngine(Engine):
    name = NAME

    def __init__(
        self,
        connection: aiosqlite.Connection,
        *,
        file_path: str,
        read_only: bool = False,
    ):
        super().__init__(
            database=Path(file_path).name,
            server_version=f"SQLite {sqlite3.sqlite_version}",
        )
        self._connection: aiosqlite.Connection | None = connection
        self.file_path = file_path
        self.read_only = read_only

    # -- lifecycle ---------------------------------------------------------

    @property
    def _conn(self) -> aiosqlite.Connection:
        if self._connection is None:
            raise EngineError("connection is closed", code="ConnectionFailed")
        return self._connection

    async def version(self) -> str:
        return self.server_version

    async def close(self) -> None:
        connection, self._connection = self._connection, None
        if connection is None:
            return
        try:
            await connection.interrupt()
        except Exception:
            pass
        await connection.close()

    # -- small helpers -----------------------------------------------------

    async def _query(
        self, sql: str, parameters: Sequence[Any] = ()
    ) -> tuple[list[Sequence[Any]], Sequence[Sequence[Any]] | None]:
        cursor = await self._conn.execute(sql, tuple(parameters))
        try:
            rows = await cursor.fetchall()
            return list(rows), cursor.description
        finally:
            await cursor.close()

    def _pragma(
        self, name: str, schema: str, argument: str | None = None
    ) -> str:
        statement = f"PRAGMA {quote_ident(schema, NAME)}.{name}"
        if argument is not None:
            statement += f"({quote_ident(argument, NAME)})"
        return statement

    def _schema_name(self, schema: str | None) -> str:
        return safe_ident(schema or DEFAULT_SCHEMA, field="schema")

    def _size_bytes(self) -> int | None:
        try:
            return Path(self.file_path).stat().st_size
        except OSError:
            return None

    async def _table_names(self, schema: str) -> list[str]:
        rows, _ = await self._query(
            f"SELECT name FROM {quote_ident(schema, NAME)}.sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
        return [str(row[0]) for row in rows]

    async def _primary_key_columns(self, schema: str, table: str) -> list[str]:
        rows, _ = await self._query(self._pragma("table_info", schema, table))
        primary = [(int(row[5]), str(row[1])) for row in rows if int(row[5]) > 0]
        primary.sort()
        return [name for _, name in primary]

    async def _index_rows(self, schema: str, table: str) -> list[dict[str, Any]]:
        rows, _ = await self._query(self._pragma("index_list", schema, table))
        indexes: list[dict[str, Any]] = []
        for row in rows:
            index_name = str(row[1])
            columns, _ = await self._query(self._pragma("index_info", schema, index_name))
            indexes.append(
                {
                    "name": index_name,
                    "unique": bool(row[2]),
                    "origin": str(row[3]) if len(row) > 3 else "c",
                    "partial": bool(row[4]) if len(row) > 4 else False,
                    "columns": [str(column[2]) for column in columns if column[2] is not None],
                }
            )
        return indexes

    async def _indexed_columns(self, schema: str, table: str) -> set[str]:
        indexed: set[str] = set()
        for index in await self._index_rows(schema, table):
            indexed.update(index["columns"])
        return indexed

    async def _foreign_keys(self, schema: str, table: str) -> list[dict[str, Any]]:
        """``PRAGMA foreign_key_list`` grouped per constraint."""
        rows, _ = await self._query(self._pragma("foreign_key_list", schema, table))
        groups: dict[int, dict[str, Any]] = {}

        for row in rows:
            identifier = int(row[0])
            group = groups.setdefault(
                identifier,
                {
                    "columns": [],
                    "references_table": str(row[2]),
                    "references_columns": [],
                    "on_update": str(row[5]),
                    "on_delete": str(row[6]),
                },
            )
            group["columns"].append(str(row[3]))
            group["references_columns"].append(None if row[4] is None else str(row[4]))

        for group in groups.values():
            if any(column is None for column in group["references_columns"]):
                # A NULL target column means "the target table's primary key".
                target = await self._primary_key_columns(
                    schema, group["references_table"]
                )
                group["references_columns"] = [
                    column if column is not None else (target[position] if position < len(target) else None)
                    for position, column in enumerate(group["references_columns"])
                ]

        return list(groups.values())

    async def _columns(self, schema: str, table: str) -> list[ColumnInfo]:
        rows, _ = await self._query(self._pragma("table_info", schema, table))
        if not rows:
            raise EngineError(f"no such table: {table}", code="QueryFailed")

        indexed = await self._indexed_columns(schema, table)
        references: dict[str, str] = {}
        for foreign_key in await self._foreign_keys(schema, table):
            for position, column in enumerate(foreign_key["columns"]):
                target = (
                    foreign_key["references_columns"][position]
                    if position < len(foreign_key["references_columns"])
                    else None
                )
                references[column] = (
                    f"{foreign_key['references_table']}.{target}"
                    if target
                    else str(foreign_key["references_table"])
                )

        columns: list[ColumnInfo] = []
        for row in rows:
            name = str(row[1])
            is_primary = int(row[5]) > 0
            columns.append(
                ColumnInfo(
                    name=name,
                    data_type=str(row[2]) or "text",
                    nullable=not bool(row[3]),
                    default=None if row[4] is None else str(row[4]),
                    is_primary_key=is_primary,
                    is_foreign_key=name in references,
                    references=references.get(name),
                    is_indexed=name in indexed or is_primary,
                )
            )
        return columns

    # -- schema tree -------------------------------------------------------

    @_translate_errors
    async def tree(self) -> TreeResult:
        rows, _ = await self._query(
            "SELECT name, type FROM sqlite_master "
            "WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
        tables: list[TableSummary] = []
        views = 0
        for name, kind in rows:
            if kind not in ("table", "view"):
                continue
            if kind == "view":
                views += 1
            tables.append(TableSummary(name=str(name), kind=kind, row_estimate=None))

        return TreeResult(
            engine=NAME,
            database=self.database,
            server_version=self.server_version,
            schemas=[SchemaInfo(name=DEFAULT_SCHEMA, tables=tables, enums=[])],
            stats={
                "tables": len(tables) - views,
                "views": views,
                "enums": 0,
                "size_bytes": self._size_bytes(),
            },
        )

    # -- table data --------------------------------------------------------

    @_translate_errors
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
        started = time.perf_counter()
        schema_name = self._schema_name(schema)
        table_name = safe_ident(table, field="table")
        page_size = clamp_int(limit, 1, MAX_PAGE_SIZE, default=100)
        page_offset = clamp_int(offset, 0, 2**31 - 1, default=0)

        columns = await self._columns(schema_name, table_name)
        target = qualified(schema_name, table_name, NAME)
        filter_sql = f" WHERE {where.strip()}" if where and where.strip() else ""

        ordering = order_by.strip() if order_by and order_by.strip() else None
        if ordering is None:
            primary = await self._primary_key_columns(schema_name, table_name)
            if primary:
                ordering = ", ".join(quote_ident(name, NAME) for name in primary) + " ASC"

        sql = f"SELECT * FROM {target}{filter_sql}"
        if ordering:
            sql += f" ORDER BY {ordering}"
        sql += " LIMIT ? OFFSET ?"

        rows, description = await self._query(sql, (page_size, page_offset))
        count_rows, _ = await self._query(f"SELECT COUNT(*) FROM {target}{filter_sql}")

        return TableData(
            columns=columns,
            rows=rows_from_cursor(rows, description),
            total_rows=int(count_rows[0][0]) if count_rows else 0,
            limit=page_size,
            offset=page_offset,
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
        )

    # -- table structure ---------------------------------------------------

    @_translate_errors
    async def table_structure(self, schema: str | None, table: str) -> dict[str, Any]:
        schema_name = self._schema_name(schema)
        table_name = safe_ident(table, field="table")
        master = quote_ident(schema_name, NAME) + ".sqlite_master"

        master_rows, _ = await self._query(
            f"SELECT type, sql FROM {master} WHERE name = ? AND type IN ('table', 'view')",
            (table_name,),
        )
        if not master_rows:
            raise EngineError(f"no such table: {table_name}", code="QueryFailed")

        ddl = None if master_rows[0][1] is None else str(master_rows[0][1])
        columns = await self._columns(schema_name, table_name)
        checks = _extract_checks(ddl)
        checks_by_column = _checks_by_column([column.name for column in columns], checks)
        for column in columns:
            column.check = checks_by_column.get(column.name)

        index_rows = await self._index_rows(schema_name, table_name)
        index_sql, _ = await self._query(
            f"SELECT name, sql FROM {master} WHERE type = 'index' AND tbl_name = ?",
            (table_name,),
        )
        index_ddl = {
            str(name): (None if sql is None else str(sql)) for name, sql in index_sql
        }

        constraints: list[dict[str, Any]] = []
        primary = [column.name for column in columns if column.is_primary_key]
        if primary:
            constraints.append(
                {
                    "name": f"{table_name}_pkey",
                    "kind": "PRIMARY KEY",
                    "definition": f"PRIMARY KEY ({', '.join(primary)})",
                }
            )

        indexes: list[dict[str, Any]] = []
        for index in index_rows:
            column_list = ", ".join(index["columns"])
            definition = index_ddl.get(index["name"])
            if not definition:
                unique = "UNIQUE " if index["unique"] else ""
                definition = (
                    f"CREATE {unique}INDEX {quote_ident(index['name'], NAME)} "
                    f"ON {qualified(schema_name, table_name, NAME)} ({column_list})"
                )
            indexes.append(
                {
                    "name": index["name"],
                    "method": "btree",
                    "unique": index["unique"],
                    "definition": definition,
                    "size_bytes": None,
                }
            )
            if index["origin"] == "u":
                name = index["name"]
                if name.startswith("sqlite_autoindex"):
                    name = f"{table_name}_{'_'.join(index['columns'])}_key"
                constraints.append(
                    {
                        "name": name,
                        "kind": "UNIQUE",
                        "definition": f"UNIQUE ({column_list})",
                    }
                )

        outgoing: list[dict[str, Any]] = []
        for foreign_key in await self._foreign_keys(schema_name, table_name):
            label = "_".join(foreign_key["columns"])
            outgoing.append(
                {
                    "name": f"{table_name}_{label}_fkey",
                    "columns": list(foreign_key["columns"]),
                    "references_table": foreign_key["references_table"],
                    "references_columns": [
                        column for column in foreign_key["references_columns"] if column
                    ],
                    "on_delete": foreign_key["on_delete"],
                    "on_update": foreign_key["on_update"],
                }
            )
            constraints.append(
                {
                    "name": f"{table_name}_{label}_fkey",
                    "kind": "FOREIGN KEY",
                    "definition": (
                        f"FOREIGN KEY ({', '.join(foreign_key['columns'])}) REFERENCES "
                        f"{foreign_key['references_table']} "
                        f"({', '.join(column for column in foreign_key['references_columns'] if column)})"
                    ),
                }
            )

        for position, expression in enumerate(checks, start=1):
            constraints.append(
                {
                    "name": f"{table_name}_check_{position}",
                    "kind": "CHECK",
                    "definition": f"CHECK ({expression})",
                }
            )

        incoming: list[dict[str, Any]] = []
        for other in await self._table_names(schema_name):
            if other == table_name:
                continue
            for foreign_key in await self._foreign_keys(schema_name, other):
                if foreign_key["references_table"] != table_name:
                    continue
                label = "_".join(foreign_key["columns"])
                incoming.append(
                    {
                        "name": f"{other}_{label}_fkey",
                        "table": other,
                        "columns": list(foreign_key["columns"]),
                        "on_delete": foreign_key["on_delete"],
                    }
                )

        return {
            "ddl": ddl,
            "columns": [column.as_structure_column() for column in columns],
            "constraints": constraints,
            "indexes": indexes,
            "foreign_keys": {"outgoing": outgoing, "incoming": incoming},
        }

    # -- scripts -----------------------------------------------------------

    async def run_sql(self, sql: str, limit: int = 1000) -> list[StatementResult]:
        statements = split_statements(sql)
        if not statements:
            raise EngineError("no sql statements to execute", code="BadRequest")

        cap = clamp_int(limit, 1, MAX_QUERY_ROWS, default=1000)
        results: list[StatementResult] = []

        for statement in statements:
            started = time.perf_counter()
            command = statement_command(statement)
            try:
                cursor = await self._conn.execute(statement)
                try:
                    if cursor.description is not None:
                        fetched = await cursor.fetchmany(cap + 1)
                        truncated = len(fetched) > cap
                        if truncated:
                            fetched = fetched[:cap]
                        columns = description_columns(cursor.description)
                        rows = rows_from_cursor(fetched, cursor.description)
                        row_count = len(rows)
                    else:
                        columns = []
                        rows = []
                        truncated = False
                        row_count = max(cursor.rowcount, 0)
                    await self._conn.commit()
                finally:
                    await cursor.close()
            except sqlite3.Error as exc:
                try:
                    await self._conn.rollback()
                except sqlite3.Error:
                    pass
                raise EngineError(str(exc)) from exc

            results.append(
                StatementResult(
                    columns=columns,
                    rows=rows,
                    row_count=row_count,
                    duration_ms=round((time.perf_counter() - started) * 1000, 2),
                    command=command,
                    truncated=truncated,
                )
            )

        return results


def _extract_checks(ddl: str | None) -> list[str]:
    """Best-effort list of ``CHECK (...)`` expressions from a CREATE statement."""
    if not ddl:
        return []

    expressions: list[str] = []
    for match in _CHECK_RE.finditer(ddl):
        opening = match.end() - 1
        depth = 0
        for position in range(opening, len(ddl)):
            if ddl[position] == "(":
                depth += 1
            elif ddl[position] == ")":
                depth -= 1
                if depth == 0:
                    expressions.append(ddl[opening + 1 : position].strip())
                    break
    return expressions


def _checks_by_column(
    column_names: Sequence[str], expressions: Sequence[str]
) -> dict[str, str]:
    """Attach each CHECK expression to the first column it names."""
    mapping: dict[str, str] = {}
    for expression in expressions:
        tokens = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", expression))
        for column in column_names:
            if column in tokens and column not in mapping:
                mapping[column] = expression
                break
    return mapping
