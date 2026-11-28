"""MySQL / MariaDB engine: schema tree, table data, structure and scripts.

"Schema" here means a MySQL database: ``table_data`` / ``table_structure``
accept a database name and default to the connected one. Identifiers are quoted
with backticks; values always use ``%s`` placeholders.

``information_schema`` is not identical across MySQL 5.7, 8.x and MariaDB, so
queries stick to columns present in all three and the optional ones (CHECK
constraints, ``max_execution_time``) fail soft instead of failing the request.
"""

from __future__ import annotations

import asyncio
import ssl as ssl_module
import time
from collections.abc import Mapping, Sequence
from functools import wraps
from typing import Any

import aiomysql

try:  # pymysql ships with aiomysql; the map is only used for column labels.
    from pymysql.constants import FIELD_TYPE as _FIELD_TYPE
except ImportError:  # pragma: no cover - aiomysql always pulls pymysql in
    _FIELD_TYPE = None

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

NAME = "mysql"
DEFAULT_HOST = "localhost"
DEFAULT_PORT = 3306
DEFAULT_USER = "root"
DEFAULT_EXECUTION_TIMEOUT = 30.0
CONNECT_TIMEOUT_SECONDS = 10

_SYSTEM_SCHEMAS = ("information_schema", "performance_schema", "mysql", "sys")

#: FIELD_TYPE code -> readable name for ``Column.type_code``.
_TYPE_NAMES: dict[int, str] = {}
if _FIELD_TYPE is not None:
    _TYPE_NAMES = {
        value: name.lower()
        for name, value in vars(_FIELD_TYPE).items()
        if name.isupper() and isinstance(value, int)
    }


def _translate_errors(method):
    """Report any driver failure as an ``EngineError`` (HTTP 400), never a 500."""

    @wraps(method)
    async def wrapper(self, *args, **kwargs):
        try:
            return await method(self, *args, **kwargs)
        except EngineError:
            raise
        except aiomysql.Error as exc:
            raise EngineError(str(exc)) from exc

    return wrapper


def _ssl_context() -> ssl_module.SSLContext:
    """Encrypt without checking the certificate chain (``sslmode=require``)."""
    context = ssl_module.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl_module.CERT_NONE
    return context


async def open(record: Mapping[str, Any], *, timeout: float | None = None) -> "MySQLEngine":
    """Open one autocommit connection with a server-side execution cap."""
    params = parse_params(record.get("params"))
    database = str(record.get("database_name") or "").strip() or None
    budget = CONNECT_TIMEOUT_SECONDS if timeout is None else max(1, int(timeout))

    try:
        connection = await asyncio.wait_for(
            aiomysql.connect(
                host=str(record.get("host") or DEFAULT_HOST),
                port=int(record.get("port") or DEFAULT_PORT),
                user=str(record.get("username") or DEFAULT_USER),
                password=record.get("password") or "",
                db=database,
                charset="utf8mb4",
                autocommit=True,
                connect_timeout=budget,
                cursorclass=aiomysql.DictCursor,
                ssl=_ssl_context() if params.get("ssl") else None,
            ),
            timeout=None if timeout is None else timeout + 5,
        )
    except (aiomysql.Error, OSError, TimeoutError) as exc:
        raise EngineError(f"cannot connect to mysql: {exc}", code="ConnectionFailed") from exc

    statement_timeout_ms = int(max(1.0, timeout or DEFAULT_EXECUTION_TIMEOUT) * 1000)
    try:
        async with connection.cursor() as cursor:
            # MariaDB and MySQL < 5.7.8 do not know max_execution_time; the
            # client-side wait_for in this engine still bounds the request.
            try:
                await cursor.execute(
                    f"SET SESSION max_execution_time = {statement_timeout_ms}"
                )
            except aiomysql.Error:
                pass
            await cursor.execute("SELECT VERSION()")
            row = await cursor.fetchone()
    except aiomysql.Error as exc:
        await connection.ensure_closed()
        raise EngineError(str(exc), code="ConnectionFailed") from exc

    version = ""
    if isinstance(row, Mapping):
        values = list(row.values())
        version = str(values[0]) if values else ""
    server_version = f"MySQL {version}".strip()
    return MySQLEngine(
        connection,
        database=database,
        server_version=server_version,
        timeout=timeout,
    )


class MySQLEngine(Engine):
    name = NAME

    def __init__(
        self,
        connection: aiomysql.Connection,
        *,
        database: str | None,
        server_version: str,
        timeout: float | None = None,
    ):
        super().__init__(database=database, server_version=server_version)
        self._connection: aiomysql.Connection | None = connection
        self._timeout = timeout

    # -- lifecycle ---------------------------------------------------------

    @property
    def _conn(self) -> aiomysql.Connection:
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
            await connection.ensure_closed()
        except Exception:
            pass

    # -- small helpers -----------------------------------------------------

    async def _with_timeout(self, coroutine):
        if self._timeout is None or self._timeout <= 0:
            return await coroutine
        try:
            return await asyncio.wait_for(coroutine, timeout=self._timeout)
        except TimeoutError as exc:
            raise EngineError(f"query timed out after {self._timeout:g}s") from exc

    async def _fetch(
        self, sql: str, params: Sequence[Any] | None = None
    ) -> list[dict[str, Any]]:
        async def run() -> list[dict[str, Any]]:
            async with self._conn.cursor() as cursor:
                await cursor.execute(sql, params)
                return list(await cursor.fetchall())

        return await self._with_timeout(run())

    async def _fetch_rows(
        self, sql: str, params: Sequence[Any] | None, cap: int
    ) -> list[dict[str, Any]]:
        async def run() -> list[dict[str, Any]]:
            async with self._conn.cursor() as cursor:
                await cursor.execute(sql, params)
                rows = await cursor.fetchmany(cap)
                return [
                    {name: jsonify_value(value) for name, value in dict(row).items()}
                    for row in rows
                ]

        return await self._with_timeout(run())

    def _schema_name(self, schema: str | None) -> str:
        name = schema or self.database
        if not name:
            raise EngineError(
                "schema is required for mysql connections", code="BadRequest"
            )
        return safe_ident(name, field="schema")

    # -- catalog reads -----------------------------------------------------

    async def _columns(self, schema: str, table: str) -> list[dict[str, Any]]:
        rows = await self._fetch(
            """
            SELECT COLUMN_NAME,
                   COLUMN_TYPE,
                   IS_NULLABLE,
                   COLUMN_DEFAULT,
                   COLUMN_KEY,
                   COLUMN_COMMENT,
                   EXTRA
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
            ORDER BY ORDINAL_POSITION
            """,
            (schema, table),
        )
        if not rows:
            raise EngineError(f"no such table: {schema}.{table}", code="QueryFailed")
        return rows

    async def _indexed_columns(self, schema: str, table: str) -> set[str]:
        rows = await self._fetch(
            "SELECT DISTINCT COLUMN_NAME FROM information_schema.STATISTICS "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s",
            (schema, table),
        )
        return {str(row["COLUMN_NAME"]) for row in rows}

    async def _foreign_key_rows(
        self, schema: str, table: str
    ) -> list[dict[str, Any]]:
        return await self._fetch(
            """
            SELECT k.CONSTRAINT_NAME,
                   k.COLUMN_NAME,
                   k.ORDINAL_POSITION,
                   k.REFERENCED_TABLE_SCHEMA,
                   k.REFERENCED_TABLE_NAME,
                   k.REFERENCED_COLUMN_NAME,
                   r.DELETE_RULE,
                   r.UPDATE_RULE
            FROM information_schema.KEY_COLUMN_USAGE k
            JOIN information_schema.REFERENTIAL_CONSTRAINTS r
              ON r.CONSTRAINT_SCHEMA = k.CONSTRAINT_SCHEMA
             AND r.CONSTRAINT_NAME = k.CONSTRAINT_NAME
            WHERE k.TABLE_SCHEMA = %s
              AND k.TABLE_NAME = %s
              AND k.REFERENCED_TABLE_NAME IS NOT NULL
            ORDER BY k.CONSTRAINT_NAME, k.ORDINAL_POSITION
            """,
            (schema, table),
        )

    async def _column_infos(self, schema: str, table: str) -> list[ColumnInfo]:
        rows = await self._columns(schema, table)
        indexed = await self._indexed_columns(schema, table)

        references: dict[str, str] = {}
        for foreign_key in _group_foreign_keys(await self._foreign_key_rows(schema, table)):
            for position, column in enumerate(foreign_key["columns"]):
                referenced = foreign_key["references_columns"]
                target = referenced[position] if position < len(referenced) else ""
                references[column] = (
                    f"{foreign_key['references_table']}.{target}"
                    if target
                    else str(foreign_key["references_table"])
                )

        columns: list[ColumnInfo] = []
        for row in rows:
            name = str(row["COLUMN_NAME"])
            is_primary = str(row.get("COLUMN_KEY") or "") == "PRI"
            columns.append(
                ColumnInfo(
                    name=name,
                    data_type=str(row.get("COLUMN_TYPE") or row.get("DATA_TYPE") or "text"),
                    nullable=str(row.get("IS_NULLABLE") or "YES").upper() == "YES",
                    default=None
                    if row.get("COLUMN_DEFAULT") is None
                    else str(row["COLUMN_DEFAULT"]),
                    is_primary_key=is_primary,
                    is_foreign_key=name in references,
                    references=references.get(name),
                    is_indexed=name in indexed or is_primary,
                    comment=None
                    if row.get("COLUMN_COMMENT") in (None, "")
                    else str(row["COLUMN_COMMENT"]),
                )
            )
        return columns

    # -- schema tree -------------------------------------------------------

    @_translate_errors
    async def tree(self) -> TreeResult:
        placeholders = ", ".join(["%s"] * len(_SYSTEM_SCHEMAS))
        schema_rows = await self._fetch(
            "SELECT SCHEMA_NAME FROM information_schema.SCHEMATA "
            f"WHERE SCHEMA_NAME NOT IN ({placeholders}) ORDER BY SCHEMA_NAME",
            _SYSTEM_SCHEMAS,
        )
        schemas = [SchemaInfo(name=str(row["SCHEMA_NAME"])) for row in schema_rows]
        by_name = {schema.name: schema for schema in schemas}

        table_rows = await self._fetch(
            "SELECT TABLE_SCHEMA, TABLE_NAME, TABLE_TYPE, TABLE_ROWS "
            "FROM information_schema.TABLES "
            f"WHERE TABLE_SCHEMA NOT IN ({placeholders}) "
            "ORDER BY TABLE_SCHEMA, TABLE_NAME",
            _SYSTEM_SCHEMAS,
        )
        for row in table_rows:
            schema = by_name.get(str(row["TABLE_SCHEMA"]))
            if schema is None:
                continue
            is_view = "VIEW" in str(row.get("TABLE_TYPE") or "").upper()
            estimate = row.get("TABLE_ROWS")
            schema.tables.append(
                TableSummary(
                    name=str(row["TABLE_NAME"]),
                    kind="view" if is_view else "table",
                    row_estimate=None if estimate is None else max(int(estimate), 0),
                )
            )

        enum_rows = await self._fetch(
            "SELECT TABLE_SCHEMA, TABLE_NAME, COLUMN_NAME, COLUMN_TYPE "
            "FROM information_schema.COLUMNS "
            f"WHERE DATA_TYPE = 'enum' AND TABLE_SCHEMA NOT IN ({placeholders}) "
            "ORDER BY TABLE_SCHEMA, TABLE_NAME, ORDINAL_POSITION",
            _SYSTEM_SCHEMAS,
        )
        for row in enum_rows:
            schema = by_name.get(str(row["TABLE_SCHEMA"]))
            if schema is None:
                continue
            # MySQL has no named enum type; the column is the type.
            schema.enums.append(
                EnumType(
                    name=f"{row['TABLE_NAME']}.{row['COLUMN_NAME']}",
                    values=_parse_enum_values(str(row.get("COLUMN_TYPE") or "")),
                )
            )

        tables = sum(1 for schema in schemas for table in schema.tables if table.kind == "table")
        views = sum(1 for schema in schemas for table in schema.tables if table.kind == "view")
        enum_count = sum(len(schema.enums) for schema in schemas)

        size_bytes: int | None = None
        if self.database:
            size_rows = await self._fetch(
                "SELECT COALESCE(SUM(DATA_LENGTH + INDEX_LENGTH), 0) AS total "
                "FROM information_schema.TABLES WHERE TABLE_SCHEMA = %s",
                (self.database,),
            )
            if size_rows and size_rows[0].get("total") is not None:
                size_bytes = int(size_rows[0]["total"])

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

        columns = await self._column_infos(schema_name, table_name)

        target = qualified(schema_name, table_name, NAME)
        filter_sql = f" WHERE {where.strip()}" if where and where.strip() else ""
        ordering = order_by.strip() if order_by and order_by.strip() else None
        if ordering is None:
            primary = [column.name for column in columns if column.is_primary_key]
            if len(primary) == 1:
                ordering = f"{quote_ident(primary[0], NAME)} ASC"

        sql = f"SELECT * FROM {target}{filter_sql}"
        if ordering:
            sql += f" ORDER BY {ordering}"
        # pymysql %-interpolates the whole statement when parameters are given,
        # so a raw ``where`` holding a lone '%' would break the bind. These two
        # values are already clamped ints and are safe to inline.
        sql += f" LIMIT {page_size} OFFSET {page_offset}"

        rows = await self._fetch_rows(sql, None, page_size)
        count_rows = await self._fetch(f"SELECT COUNT(*) AS total FROM {target}{filter_sql}")

        return TableData(
            columns=columns,
            rows=rows,
            total_rows=int(count_rows[0]["total"]) if count_rows else 0,
            limit=page_size,
            offset=page_offset,
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
        )

    # -- table structure ---------------------------------------------------

    @_translate_errors
    async def table_structure(self, schema: str | None, table: str) -> dict[str, Any]:
        schema_name = self._schema_name(schema)
        table_name = safe_ident(table, field="table")

        columns = await self._column_infos(schema_name, table_name)
        checks = await self._check_constraints(schema_name, table_name)

        for column in columns:
            column.check = _check_for_column(column.name, checks)

        key_rows = await self._fetch(
            """
            SELECT CONSTRAINT_NAME,
                   COLUMN_NAME,
                   ORDINAL_POSITION,
                   REFERENCED_TABLE_SCHEMA,
                   REFERENCED_TABLE_NAME,
                   REFERENCED_COLUMN_NAME
            FROM information_schema.KEY_COLUMN_USAGE
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
            ORDER BY CONSTRAINT_NAME, ORDINAL_POSITION
            """,
            (schema_name, table_name),
        )
        keys: dict[str, list[dict[str, Any]]] = {}
        for row in key_rows:
            keys.setdefault(str(row["CONSTRAINT_NAME"]), []).append(row)

        constraint_rows = await self._fetch(
            """
            SELECT tc.CONSTRAINT_NAME,
                   tc.CONSTRAINT_TYPE,
                   rc.UPDATE_RULE,
                   rc.DELETE_RULE
            FROM information_schema.TABLE_CONSTRAINTS tc
            LEFT JOIN information_schema.REFERENTIAL_CONSTRAINTS rc
              ON rc.CONSTRAINT_SCHEMA = tc.CONSTRAINT_SCHEMA
             AND rc.CONSTRAINT_NAME = tc.CONSTRAINT_NAME
            WHERE tc.TABLE_SCHEMA = %s AND tc.TABLE_NAME = %s
            ORDER BY tc.CONSTRAINT_TYPE, tc.CONSTRAINT_NAME
            """,
            (schema_name, table_name),
        )

        constraints: list[dict[str, Any]] = []
        for row in constraint_rows:
            name = str(row["CONSTRAINT_NAME"])
            kind = str(row.get("CONSTRAINT_TYPE") or "").upper()
            definition = _constraint_definition(kind, name, keys.get(name, []), checks)
            if definition is None:
                continue
            constraints.append({"name": name, "kind": kind, "definition": definition})

        index_rows = await self._fetch(
            """
            SELECT INDEX_NAME, NON_UNIQUE, INDEX_TYPE, SEQ_IN_INDEX,
                   COLUMN_NAME, SUB_PART
            FROM information_schema.STATISTICS
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
            ORDER BY INDEX_NAME, SEQ_IN_INDEX
            """,
            (schema_name, table_name),
        )
        indexes: list[dict[str, Any]] = []
        for name, rows in _group_by(index_rows, "INDEX_NAME").items():
            index_columns = [str(row.get("COLUMN_NAME") or "") for row in rows]
            first = rows[0]
            indexes.append(
                {
                    "name": name,
                    "method": str(first.get("INDEX_TYPE") or "BTREE"),
                    "unique": not bool(int(first.get("NON_UNIQUE") or 0)),
                    "definition": f"{name} ({', '.join(index_columns)})",
                    # information_schema carries no per-index size on MySQL.
                    "size_bytes": None,
                }
            )

        outgoing: list[dict[str, Any]] = []
        for foreign_key in _group_foreign_keys(
            await self._foreign_key_rows(schema_name, table_name)
        ):
            outgoing.append(
                {
                    "name": foreign_key["name"],
                    "columns": foreign_key["columns"],
                    "references_table": foreign_key["references_table"],
                    "references_columns": foreign_key["references_columns"],
                    "on_delete": foreign_key["on_delete"],
                    "on_update": foreign_key["on_update"],
                }
            )

        incoming_rows = await self._fetch(
            """
            SELECT k.CONSTRAINT_NAME,
                   k.TABLE_SCHEMA,
                   k.TABLE_NAME,
                   k.COLUMN_NAME,
                   k.ORDINAL_POSITION,
                   r.DELETE_RULE
            FROM information_schema.KEY_COLUMN_USAGE k
            JOIN information_schema.REFERENTIAL_CONSTRAINTS r
              ON r.CONSTRAINT_SCHEMA = k.CONSTRAINT_SCHEMA
             AND r.CONSTRAINT_NAME = k.CONSTRAINT_NAME
            WHERE k.REFERENCED_TABLE_SCHEMA = %s AND k.REFERENCED_TABLE_NAME = %s
            ORDER BY k.TABLE_SCHEMA, k.TABLE_NAME, k.CONSTRAINT_NAME, k.ORDINAL_POSITION
            """,
            (schema_name, table_name),
        )
        incoming: list[dict[str, Any]] = []
        groups: dict[tuple[str, str, str], dict[str, Any]] = {}
        for row in incoming_rows:
            group_key = (
                str(row["TABLE_SCHEMA"]),
                str(row["TABLE_NAME"]),
                str(row["CONSTRAINT_NAME"]),
            )
            group = groups.setdefault(
                group_key,
                {
                    "name": group_key[2],
                    "table": (
                        group_key[1]
                        if group_key[0] == schema_name
                        else f"{group_key[0]}.{group_key[1]}"
                    ),
                    "columns": [],
                    "on_delete": str(row.get("DELETE_RULE") or "NO ACTION"),
                },
            )
            group["columns"].append(str(row["COLUMN_NAME"]))
        incoming = list(groups.values())

        return {
            "ddl": await self._create_table_ddl(schema_name, table_name),
            "columns": [column.as_structure_column() for column in columns],
            "constraints": constraints,
            "indexes": indexes,
            "foreign_keys": {"outgoing": outgoing, "incoming": incoming},
        }

    async def _check_constraints(
        self, schema: str, table: str
    ) -> list[dict[str, str]]:
        """CHECK clauses by constraint name; empty on MySQL 5.7 / old MariaDB."""
        try:
            rows = await self._fetch(
                """
                SELECT tc.CONSTRAINT_NAME, cc.CHECK_CLAUSE
                FROM information_schema.TABLE_CONSTRAINTS tc
                JOIN information_schema.CHECK_CONSTRAINTS cc
                  ON cc.CONSTRAINT_SCHEMA = tc.CONSTRAINT_SCHEMA
                 AND cc.CONSTRAINT_NAME = tc.CONSTRAINT_NAME
                WHERE tc.TABLE_SCHEMA = %s
                  AND tc.TABLE_NAME = %s
                  AND tc.CONSTRAINT_TYPE = 'CHECK'
                ORDER BY tc.CONSTRAINT_NAME
                """,
                (schema, table),
            )
        except aiomysql.Error:
            return []
        return [
            {
                "name": str(row["CONSTRAINT_NAME"]),
                "clause": str(row.get("CHECK_CLAUSE") or ""),
            }
            for row in rows
        ]

    async def _create_table_ddl(self, schema: str, table: str) -> str | None:
        """``SHOW CREATE TABLE`` second column, or None when it is not readable."""
        try:
            rows = await self._fetch(f"SHOW CREATE TABLE {qualified(schema, table, NAME)}")
        except aiomysql.Error:
            return None
        if not rows:
            return None
        values = list(rows[0].values())
        if len(values) < 2 or values[1] is None:
            return None
        return str(values[1])

    # -- scripts -----------------------------------------------------------

    async def run_sql(self, sql: str, limit: int = 1000) -> list[StatementResult]:
        statements = split_statements(sql)
        if not statements:
            raise EngineError("no sql statements to execute", code="BadRequest")

        cap = clamp_int(limit, 1, MAX_QUERY_ROWS, default=1000)
        results: list[StatementResult] = []

        for statement in statements:
            result = await self._with_timeout(self._run_statement(statement, cap))
            results.append(result)

        return results

    async def _run_statement(self, statement: str, cap: int) -> StatementResult:
        started = time.perf_counter()
        try:
            async with self._conn.cursor() as cursor:
                await cursor.execute(statement)
                if cursor.description is not None:
                    fetched = await cursor.fetchmany(cap + 1)
                    truncated = len(fetched) > cap
                    if truncated:
                        fetched = fetched[:cap]
                    description = cursor.description
                    columns = [
                        {
                            "name": str(item[0]),
                            "data_type": _mysql_type_name(item[1]),
                        }
                        for item in description
                    ]
                    rows = [
                        {name: jsonify_value(value) for name, value in dict(row).items()}
                        for row in fetched
                    ]
                    row_count = len(rows)
                else:
                    columns = []
                    rows = []
                    truncated = False
                    row_count = max(cursor.rowcount, 0)
        except aiomysql.Error as exc:
            raise EngineError(str(exc)) from exc

        return StatementResult(
            columns=columns,
            rows=rows,
            row_count=row_count,
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
            command=statement_command(statement),
            truncated=truncated,
        )


def _group_by(rows: Sequence[Mapping[str, Any]], key: str) -> dict[str, list[dict[str, Any]]]:
    """Group information_schema rows by one column, keeping the query order."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(str(row.get(key)), []).append(dict(row))
    return grouped


def _group_foreign_keys(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Collapse KEY_COLUMN_USAGE rows into one entry per constraint."""
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        name = str(row["CONSTRAINT_NAME"])
        group = grouped.setdefault(
            name,
            {
                "name": name,
                "columns": [],
                "references_table": str(row.get("REFERENCED_TABLE_NAME") or ""),
                "references_columns": [],
                "on_delete": str(row.get("DELETE_RULE") or "NO ACTION"),
                "on_update": str(row.get("UPDATE_RULE") or "NO ACTION"),
            },
        )
        group["columns"].append(str(row["COLUMN_NAME"]))
        group["references_columns"].append(str(row.get("REFERENCED_COLUMN_NAME") or ""))
    return list(grouped.values())


def _constraint_definition(
    kind: str,
    name: str,
    key_rows: Sequence[Mapping[str, Any]],
    checks: Sequence[Mapping[str, str]],
) -> str | None:
    """Readable definition for one TABLE_CONSTRAINTS row."""
    columns = [str(row.get("COLUMN_NAME") or "") for row in key_rows]
    if kind == "PRIMARY KEY":
        return f"PRIMARY KEY ({', '.join(columns)})"
    if kind == "UNIQUE":
        return f"UNIQUE ({', '.join(columns)})"
    if kind == "FOREIGN KEY" and key_rows:
        first = key_rows[0]
        target = str(first.get("REFERENCED_TABLE_NAME") or "")
        referenced = [
            str(row.get("REFERENCED_COLUMN_NAME") or "") for row in key_rows
        ]
        return (
            f"FOREIGN KEY ({', '.join(columns)}) REFERENCES {target} "
            f"({', '.join(referenced)})"
        )
    if kind == "CHECK":
        clause = next((item["clause"] for item in checks if item["name"] == name), None)
        if clause is None:
            return None
        return f"CHECK ({clause})"
    return None


def _check_for_column(name: str, checks: Sequence[Mapping[str, str]]) -> str | None:
    """Attach the first CHECK clause that mentions the column name."""
    for check in checks:
        tokens = set(
            part.strip("`\"'()")
            for part in check["clause"].replace("(", " ").replace(")", " ").split()
        )
        if name in tokens:
            return f"CHECK ({check['clause']})"
    return None


def _mysql_type_name(type_code: Any) -> str:
    try:
        return _TYPE_NAMES.get(int(type_code), str(type_code))
    except (TypeError, ValueError):
        return str(type_code)


def _parse_enum_values(column_type: str) -> list[str]:
    """Values from ``enum('a','b''c','d\\'e')``; tolerant of no quoting."""
    opening = column_type.find("(")
    closing = column_type.rfind(")")
    if opening == -1 or closing <= opening:
        return []
    body = column_type[opening + 1 : closing]

    values: list[str] = []
    current: list[str] = []
    index = 0
    while index < len(body):
        char = body[index]
        if char != "'":
            index += 1
            continue
        index += 1
        while index < len(body):
            char = body[index]
            if char == "\\" and index + 1 < len(body):
                current.append(body[index + 1])
                index += 2
                continue
            if char == "'":
                if index + 1 < len(body) and body[index + 1] == "'":
                    current.append("'")
                    index += 2
                    continue
                index += 1
                break
            current.append(char)
            index += 1
        values.append("".join(current))
        current = []
    return values
