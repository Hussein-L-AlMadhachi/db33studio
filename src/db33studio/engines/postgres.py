"""PostgreSQL engine: schema tree, table data, structure and script execution.

All catalog access is plain ``pg_catalog``. Identifiers from the UI are
validated and quoted with double quotes; every value goes through a ``%s``
placeholder. ``where`` / ``order_by`` / the query script are raw SQL by design.

The connection runs with ``autocommit=True`` and a server-side
``statement_timeout``, so a slow statement is cancelled by PostgreSQL itself
instead of leaving the client waiting.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping, Sequence
from functools import wraps
from typing import Any

import psycopg
import psycopg.postgres

from .base import (
    MAX_PAGE_SIZE,
    MAX_QUERY_ROWS,
    ColumnInfo,
    Engine,
    EngineError,
    EnumType,
    StatementResult,
    TableData,
    TableSummary,
    TreeResult,
    SchemaInfo,
    clamp_int,
    jsonify_value,
    parse_params,
    qualified,
    quote_ident,
    safe_ident,
    split_statements,
    statement_command,
)

NAME = "postgres"
DEFAULT_SCHEMA = "public"
DEFAULT_HOST = "localhost"
DEFAULT_PORT = 5432
DEFAULT_USER = "postgres"
DEFAULT_DATABASE = "postgres"
DEFAULT_STATEMENT_TIMEOUT = 30.0
CONNECT_TIMEOUT_SECONDS = 10

#: confdeltype / confupdtype codes.
_ACTION_NAMES = {
    "a": "NO ACTION",
    "r": "RESTRICT",
    "c": "CASCADE",
    "n": "SET NULL",
    "d": "SET DEFAULT",
}

#: pg_constraint.contype -> contract constraint kind.
_CONSTRAINT_KINDS = {
    "p": "PRIMARY KEY",
    "u": "UNIQUE",
    "f": "FOREIGN KEY",
    "c": "CHECK",
}

#: pg_class.relkind -> contract table kind.
_RELKIND = {"r": "table", "p": "table", "f": "table", "v": "view", "m": "view"}

_SCHEMA_FILTER = "n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'"


def _translate_errors(method):
    """Report any driver failure as an ``EngineError`` (HTTP 400), never a 500."""

    @wraps(method)
    async def wrapper(self, *args, **kwargs):
        try:
            return await method(self, *args, **kwargs)
        except EngineError:
            raise
        except psycopg.Error as exc:
            raise EngineError(str(exc)) from exc

    return wrapper


async def open(record: Mapping[str, Any], *, timeout: float | None = None) -> "PostgresEngine":
    """Open one autocommit connection with server-side statement timeouts."""
    params = parse_params(record.get("params"))
    budget = CONNECT_TIMEOUT_SECONDS if timeout is None else max(1, int(timeout))

    try:
        connection = await asyncio.wait_for(
            psycopg.AsyncConnection.connect(
                host=str(record.get("host") or DEFAULT_HOST),
                port=int(record.get("port") or DEFAULT_PORT),
                user=str(record.get("username") or DEFAULT_USER),
                password=record.get("password") or None,
                dbname=str(record.get("database_name") or DEFAULT_DATABASE),
                connect_timeout=budget,
                sslmode="require" if params.get("ssl") else "prefer",
                autocommit=True,
            ),
            timeout=None if timeout is None else timeout + 5,
        )
    except EngineError:
        raise
    except (psycopg.Error, OSError, TimeoutError) as exc:
        raise EngineError(f"cannot connect to postgres: {exc}", code="ConnectionFailed") from exc

    statement_timeout_ms = int(max(1.0, timeout or DEFAULT_STATEMENT_TIMEOUT) * 1000)
    try:
        async with connection.cursor() as cursor:
            await cursor.execute(f"SET statement_timeout = {statement_timeout_ms}")
            await cursor.execute("SET idle_in_transaction_session_timeout = 30000")
            await cursor.execute("SHOW server_version")
            row = await cursor.fetchone()
    except psycopg.Error as exc:
        await connection.close()
        raise EngineError(str(exc), code="ConnectionFailed") from exc

    server_version = f"PostgreSQL {row[0]}" if row and row[0] else "PostgreSQL"
    return PostgresEngine(
        connection,
        database=str(record.get("database_name") or DEFAULT_DATABASE),
        server_version=server_version,
    )


class PostgresEngine(Engine):
    name = NAME

    def __init__(
        self,
        connection: psycopg.AsyncConnection,
        *,
        database: str,
        server_version: str,
    ):
        super().__init__(database=database, server_version=server_version)
        self._connection: psycopg.AsyncConnection | None = connection
        #: attrelid -> {attnum: column name}; catalog lookups repeat across tables.
        self._attnames: dict[int, dict[int, str]] = {}

    # -- lifecycle ---------------------------------------------------------

    @property
    def _conn(self) -> psycopg.AsyncConnection:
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
            await connection.close()
        except psycopg.Error:
            pass

    # -- small helpers -----------------------------------------------------

    async def _fetch(
        self, sql: str, params: Sequence[Any] | None = None
    ) -> list[Sequence[Any]]:
        async with self._conn.cursor() as cursor:
            await cursor.execute(sql, params)
            return list(await cursor.fetchall())

    async def _fetch_rows(
        self, sql: str, params: Sequence[Any] | None, cap: int
    ) -> list[dict[str, Any]]:
        async with self._conn.cursor() as cursor:
            await cursor.execute(sql, params)
            rows = await cursor.fetchmany(cap)
            names = [column.name for column in cursor.description or ()]
            return [
                {
                    name: jsonify_value(value)
                    for name, value in zip(names, tuple(row))
                }
                for row in rows
            ]

    async def _relation(self, schema: str, table: str) -> tuple[int, str]:
        """The ``pg_class`` oid and relkind for ``schema.table`` or a friendly error."""
        rows = await self._fetch(
            "SELECT c.oid, c.relkind FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = %s AND c.relname = %s",
            (schema, table),
        )
        if not rows:
            raise EngineError(f"no such table: {schema}.{table}", code="QueryFailed")
        return int(rows[0][0]), str(rows[0][1])

    async def _attribute_names(self, relid: int) -> dict[int, str]:
        cached = self._attnames.get(relid)
        if cached is not None:
            return cached
        rows = await self._fetch(
            "SELECT attnum, attname FROM pg_attribute "
            "WHERE attrelid = %s AND attnum > 0 AND NOT attisdropped",
            (relid,),
        )
        names = {int(row[0]): str(row[1]) for row in rows}
        self._attnames[relid] = names
        return names

    def _schema_name(self, schema: str | None) -> str:
        return safe_ident(schema or DEFAULT_SCHEMA, field="schema")

    # -- catalog reads -----------------------------------------------------

    async def _columns(self, relid: int) -> list[ColumnInfo]:
        rows = await self._fetch(
            """
            SELECT
                a.attname,
                format_type(a.atttypid, a.atttypmod) AS data_type,
                NOT a.attnotnull AS nullable,
                pg_get_expr(d.adbin, d.adrelid) AS default_expr,
                col_description(a.attrelid, a.attnum) AS comment,
                EXISTS (
                    SELECT 1 FROM pg_index i
                    WHERE i.indrelid = a.attrelid
                      AND a.attnum = ANY(i.indkey)
                      AND i.indisprimary
                ) AS is_primary_key,
                EXISTS (
                    SELECT 1 FROM pg_index i
                    WHERE i.indrelid = a.attrelid AND a.attnum = ANY(i.indkey)
                ) AS is_indexed
            FROM pg_attribute a
            LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
            WHERE a.attrelid = %s AND a.attnum > 0 AND NOT a.attisdropped
            ORDER BY a.attnum
            """,
            (relid,),
        )
        if not rows:
            raise EngineError("table has no readable columns", code="QueryFailed")

        references: dict[str, str] = {}
        for foreign_key in await self._foreign_keys_outgoing(relid):
            for position, column in enumerate(foreign_key["columns"]):
                target = (
                    foreign_key["references_columns"][position]
                    if position < len(foreign_key["references_columns"])
                    else ""
                )
                references[column] = (
                    f"{foreign_key['references_table']}.{target}"
                    if target
                    else str(foreign_key["references_table"])
                )

        columns: list[ColumnInfo] = []
        for row in rows:
            name = str(row[0])
            columns.append(
                ColumnInfo(
                    name=name,
                    data_type=str(row[1]) or "text",
                    nullable=bool(row[2]),
                    default=None if row[3] is None else str(row[3]),
                    is_primary_key=bool(row[5]),
                    is_foreign_key=name in references,
                    references=references.get(name),
                    is_indexed=bool(row[6]),
                    comment=None if row[4] is None else str(row[4]),
                )
            )
        return columns

    async def _foreign_keys_outgoing(self, relid: int) -> list[dict[str, Any]]:
        rows = await self._fetch(
            """
            SELECT con.conname,
                   con.conkey,
                   con.confkey,
                   con.confrelid,
                   fn.nspname AS references_schema,
                   fc.relname AS references_table,
                   con.confdeltype,
                   con.confupdtype
            FROM pg_constraint con
            JOIN pg_class fc ON fc.oid = con.confrelid
            JOIN pg_namespace fn ON fn.oid = fc.relnamespace
            WHERE con.contype = 'f' AND con.conrelid = %s
            ORDER BY con.conname
            """,
            (relid,),
        )
        own_names = await self._attribute_names(relid)
        result: list[dict[str, Any]] = []
        for row in rows:
            target_names = await self._attribute_names(int(row[3]))
            result.append(
                {
                    "name": str(row[0]),
                    "columns": [
                        own_names.get(int(attnum), str(attnum))
                        for attnum in _attnums(row[1])
                    ],
                    "references_schema": str(row[4]),
                    "references_table": str(row[5]),
                    "references_columns": [
                        target_names.get(int(attnum), str(attnum))
                        for attnum in _attnums(row[2])
                    ],
                    "on_delete": _ACTION_NAMES.get(str(row[6]), str(row[6])),
                    "on_update": _ACTION_NAMES.get(str(row[7]), str(row[7])),
                }
            )
        return result

    async def _incoming_foreign_keys(self, relid: int) -> list[dict[str, Any]]:
        rows = await self._fetch(
            """
            SELECT con.conname,
                   sn.nspname AS table_schema,
                   src.relname AS table_name,
                   con.conkey,
                   con.confdeltype
            FROM pg_constraint con
            JOIN pg_class src ON src.oid = con.conrelid
            JOIN pg_namespace sn ON sn.oid = src.relnamespace
            WHERE con.contype = 'f' AND con.confrelid = %s
            ORDER BY sn.nspname, src.relname, con.conname
            """,
            (relid,),
        )
        result: list[dict[str, Any]] = []
        for row in rows:
            source_relid, _ = await self._relation(str(row[1]), str(row[2]))
            source_names = await self._attribute_names(source_relid)
            result.append(
                {
                    "name": str(row[0]),
                    "table": str(row[2]),
                    "columns": [
                        source_names.get(int(attnum), str(attnum))
                        for attnum in _attnums(row[3])
                    ],
                    "on_delete": _ACTION_NAMES.get(str(row[4]), str(row[4])),
                }
            )
        return result

    # -- schema tree -------------------------------------------------------

    @_translate_errors
    async def tree(self) -> TreeResult:
        schema_rows = await self._fetch(
            f"SELECT n.nspname FROM pg_namespace n WHERE {_SCHEMA_FILTER} "
            "ORDER BY (n.nspname <> 'public'), n.nspname"
        )
        schemas = [SchemaInfo(name=str(row[0])) for row in schema_rows]
        by_name = {schema.name: schema for schema in schemas}

        table_rows = await self._fetch(
            f"""
            SELECT n.nspname, c.relname, c.relkind, c.reltuples
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE {_SCHEMA_FILTER} AND c.relkind IN ('r', 'p', 'f', 'v', 'm')
            ORDER BY n.nspname, c.relname
            """
        )
        for row in table_rows:
            schema = by_name.get(str(row[0]))
            if schema is None:
                continue
            kind = _RELKIND.get(str(row[2]), "table")
            estimate = float(row[3]) if row[3] is not None else -1.0
            schema.tables.append(
                TableSummary(
                    name=str(row[1]),
                    kind=kind,
                    row_estimate=int(estimate) if estimate >= 0 else None,
                )
            )

        enum_rows = await self._fetch(
            f"""
            SELECT n.nspname, t.typname, e.enumlabel
            FROM pg_type t
            JOIN pg_namespace n ON n.oid = t.typnamespace
            JOIN pg_enum e ON e.enumtypid = t.oid
            WHERE {_SCHEMA_FILTER}
            ORDER BY n.nspname, t.typname, e.enumsortorder
            """
        )
        enum_values: dict[tuple[str, str], list[str]] = {}
        for row in enum_rows:
            enum_values.setdefault((str(row[0]), str(row[1])), []).append(str(row[2]))
        for (schema_name, type_name), values in enum_values.items():
            schema = by_name.get(schema_name)
            if schema is not None:
                schema.enums.append(EnumType(name=type_name, values=values))

        tables = sum(1 for schema in schemas for table in schema.tables if table.kind == "table")
        views = sum(1 for schema in schemas for table in schema.tables if table.kind == "view")
        enum_count = sum(len(schema.enums) for schema in schemas)

        size_bytes: int | None = None
        try:
            size_rows = await self._fetch("SELECT pg_database_size(current_database())")
            if size_rows and size_rows[0][0] is not None:
                size_bytes = int(size_rows[0][0])
        except psycopg.Error:
            size_bytes = None

        return TreeResult(
            engine=NAME,
            database=self.database,
            server_version=self.server_version,
            schemas=schemas,
            stats={
                "tables": tables,
                "views": views,
                "enums": enum_count,
                "size_bytes": size_bytes,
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

        relid, _ = await self._relation(schema_name, table_name)
        columns = await self._columns(relid)

        target = qualified(schema_name, table_name, NAME)
        filter_sql = f" WHERE {where.strip()}" if where and where.strip() else ""
        ordering = order_by.strip() if order_by and order_by.strip() else None
        if ordering is None:
            primary = [column.name for column in columns if column.is_primary_key]
            if primary:
                ordering = ", ".join(quote_ident(name, NAME) for name in primary) + " ASC"

        sql = f"SELECT * FROM {target}{filter_sql}"
        if ordering:
            sql += f" ORDER BY {ordering}"
        sql += " LIMIT %s OFFSET %s"

        rows = await self._fetch_rows(sql, (page_size, page_offset), page_size)
        count_rows = await self._fetch(f"SELECT COUNT(*) FROM {target}{filter_sql}")

        return TableData(
            columns=columns,
            rows=rows,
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
        relid, relkind = await self._relation(schema_name, table_name)

        columns = await self._columns(relid)
        constraint_rows = await self._fetch(
            """
            SELECT con.conname,
                   con.contype,
                   pg_get_constraintdef(con.oid) AS definition,
                   con.conkey
            FROM pg_constraint con
            WHERE con.conrelid = %s AND con.contype IN ('p', 'u', 'f', 'c')
            ORDER BY CASE con.contype
                         WHEN 'p' THEN 0 WHEN 'u' THEN 1 WHEN 'f' THEN 2 ELSE 3
                     END,
                     con.conname
            """,
            (relid,),
        )

        constraints: list[dict[str, Any]] = []
        checks_by_attnum: dict[int, str] = {}
        for row in constraint_rows:
            name = str(row[0])
            contype = str(row[1])
            definition = str(row[2])
            constraints.append(
                {
                    "name": name,
                    "kind": _CONSTRAINT_KINDS.get(contype, "CHECK"),
                    "definition": definition,
                }
            )
            if contype == "c":
                for attnum in _attnums(row[3]):
                    checks_by_attnum.setdefault(int(attnum), definition)

        names = await self._attribute_names(relid)
        attnum_by_name = {name: attnum for attnum, name in names.items()}
        for column in columns:
            column.check = checks_by_attnum.get(attnum_by_name.get(column.name, -1))

        index_rows = await self._fetch(
            """
            SELECT ic.relname AS name,
                   am.amname AS method,
                   i.indisunique AS is_unique,
                   pg_get_indexdef(i.indexrelid) AS definition,
                   pg_relation_size(i.indexrelid) AS size_bytes
            FROM pg_index i
            JOIN pg_class ic ON ic.oid = i.indexrelid
            JOIN pg_am am ON am.oid = ic.relam
            WHERE i.indrelid = %s
            ORDER BY ic.relname
            """,
            (relid,),
        )
        indexes = [
            {
                "name": str(row[0]),
                "method": str(row[1]),
                "unique": bool(row[2]),
                "definition": str(row[3]),
                "size_bytes": None if row[4] is None else int(row[4]),
            }
            for row in index_rows
        ]

        outgoing = [
            {
                "name": foreign_key["name"],
                "columns": foreign_key["columns"],
                "references_table": foreign_key["references_table"],
                "references_columns": foreign_key["references_columns"],
                "on_delete": foreign_key["on_delete"],
                "on_update": foreign_key["on_update"],
            }
            for foreign_key in await self._foreign_keys_outgoing(relid)
        ]

        return {
            # A view has no CREATE TABLE worth reconstructing.
            "ddl": None
            if _RELKIND.get(relkind) == "view"
            else self._build_ddl(schema_name, table_name, columns, constraints),
            "columns": [column.as_structure_column() for column in columns],
            "constraints": constraints,
            "indexes": indexes,
            "foreign_keys": {
                "outgoing": outgoing,
                "incoming": await self._incoming_foreign_keys(relid),
            },
        }

    def _build_ddl(
        self,
        schema: str,
        table: str,
        columns: Sequence[ColumnInfo],
        constraints: Sequence[Mapping[str, Any]],
    ) -> str | None:
        """Reconstruct a readable CREATE TABLE from the catalog. Best effort."""
        try:
            lines: list[str] = []
            for column in columns:
                piece = f"  {quote_ident(column.name, NAME)} {column.data_type}"
                if column.default is not None:
                    piece += f" DEFAULT {column.default}"
                if not column.nullable:
                    piece += " NOT NULL"
                lines.append(piece)
            for constraint in constraints:
                lines.append(
                    f"  CONSTRAINT {quote_ident(str(constraint['name']), NAME)} "
                    f"{constraint['definition']}"
                )
            if not lines:
                return None
            body = ",\n".join(lines)
            return f"CREATE TABLE {qualified(schema, table, NAME)} (\n{body}\n);"
        except Exception:
            # A catalog entry the user cannot read must not break the response.
            return None

    # -- scripts -----------------------------------------------------------

    async def run_sql(self, sql: str, limit: int = 1000) -> list[StatementResult]:
        statements = split_statements(sql)
        if not statements:
            raise EngineError("no sql statements to execute", code="BadRequest")

        cap = clamp_int(limit, 1, MAX_QUERY_ROWS, default=1000)
        results: list[StatementResult] = []

        for statement in statements:
            started = time.perf_counter()
            try:
                async with self._conn.cursor() as cursor:
                    await cursor.execute(statement)
                    if cursor.description is not None:
                        fetched = await cursor.fetchmany(cap + 1)
                        truncated = len(fetched) > cap
                        if truncated:
                            fetched = fetched[:cap]
                        names = [column.name for column in cursor.description]
                        columns = [
                            {"name": column.name, "data_type": _psycopg_type_name(column.type_code)}
                            for column in cursor.description
                        ]
                        rows = [
                            {
                                name: jsonify_value(value)
                                for name, value in zip(names, tuple(row))
                            }
                            for row in fetched
                        ]
                        row_count = len(rows)
                    else:
                        columns = []
                        rows = []
                        truncated = False
                        row_count = max(cursor.rowcount, 0)
                    status = (cursor.statusmessage or "").strip()
            except psycopg.Error as exc:
                raise EngineError(str(exc)) from exc

            command = status.split()[0].upper() if status else statement_command(statement)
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


def _attnums(value: Any) -> list[int]:
    """``conkey`` arrives as a list of ints; be tolerant of a string form."""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [int(item) for item in value]
    text = str(value).strip().strip("{}[]()")
    return [int(part) for part in text.replace(",", " ").split() if part.lstrip("-").isdigit()]


def _psycopg_type_name(type_code: Any) -> str:
    """Readable type name from a psycopg type oid, falling back to the number."""
    try:
        info = psycopg.postgres.types.get(int(type_code))
    except (TypeError, ValueError):
        return str(type_code)
    name = getattr(info, "name", None)
    return str(name) if name else str(type_code)
