# Engines

An engine is one open connection to one target database. Handlers never touch a
driver: they call `engines.registry.open_engine(record)` and use the object that
comes back. That keeps the API shapes identical across PostgreSQL, MySQL,
SQLite and Redis, and keeps every dialect-specific statement in one file.

```
src/db33studio/engines/
  base.py      # Engine ABC, dataclasses, value + identifier + SQL helpers
  registry.py  # open_engine(record) -> async context manager; lazy imports
  sqlite.py postgres.py mysql.py redis.py
```

## The contract

Every engine module exposes one entry point:

```python
async def open(record: Mapping[str, Any], *, timeout: float | None = None) -> Engine
```

`record` is the saved connection row (`engine`, `host`, `port`, `username`,
`password`, `database_name`, `file_path`, `params`). `timeout` is the request
budget in seconds (default 30 from `QUERY_TIMEOUT_SECONDS`); `None` means driver
default. `registry.open_engine` closes the engine in a `finally`, and `close()`
must tolerate being called twice.

Every method returns a dataclass from `base.py` (never a raw driver row):

| method | returns |
| --- | --- |
| `version()` | display string, e.g. `PostgreSQL 16.4`, `MySQL 8.0.36` |
| `tree()` | `TreeResult`: schemas, tables (`kind` `table`/`view`, `row_estimate`), enums, counts and `size_bytes` |
| `table_data(schema, table, where=, order_by=, limit=, offset=)` | `TableData`: columns, rows, `total_rows` counted with the same `where`, clamped limit/offset, duration |
| `table_structure(schema, table)` | dict: `ddl`, `columns`, `constraints`, `indexes`, `foreign_keys.outgoing/incoming` |
| `run_sql(sql, limit)` | one `StatementResult` per statement: columns, rows, `row_count`, `duration_ms`, `command`, `truncated`. The query handler stamps `id` from the statement text. |

`docs/CONTRACT.md` is the source of truth for the exact JSON field names.
Anything a driver returns that is not JSON (Decimal, datetime, bytes, UUID,
memoryview, arrays, JSON documents) must pass through `base.jsonify_value`.

## Adding an engine

1. Create `src/db33studio/engines/<name>.py` with an `open()` factory and a
   `class <Name>Engine(Engine)`.
2. Set `name` on the class and `self._server_version` before `open()` returns.
3. Translate driver failures: `QueryFailed` for statements, `ConnectionFailed`
   for connect/handshake. Use `EngineError`; never let a driver exception reach
   the handler as a 500.
4. Add the module path to `_ENGINE_MODULES` and the port/user/database defaults
   to `_ENGINE_DEFAULTS` in `registry.py`.
5. Add the engine to the DTO `Literal` and to `ENGINE_NAMES`.

Imports stay lazy in `registry.py`: a missing driver module only breaks requests
that need it.

## Safety rules

- **Identifiers** (`schema`, `table`) come from the UI and are validated with
  `base.safe_ident` (`[A-Za-z_][A-Za-z0-9_$]*`) then quoted per dialect with
  `base.quote_ident` / `base.qualified` (double quotes everywhere, backticks for
  MySQL). They are never passed as bind parameters; SQL does not allow that.
- **Values** always use placeholders: `%s` for psycopg and aiomysql, `?` for
  sqlite3. The one exception is MySQL `LIMIT`/`OFFSET`: pymysql %-interpolates
  the whole statement when parameters are present, so a raw `where` containing
  `%` (think `LIKE 'a%'`) would break the bind. Those two values are already
  clamped integers, so they are inlined there.
- `where`, `order_by` and the `/query` script are raw SQL by design. Execute
  them verbatim; do not escape or rewrite them. Never log a full statement at
  info level, and never log the password or a DSN.
- One connection per request, closed by the registry. No connection state is
  cached across requests.
- The metadata SQLite database is off limits to engines. They only read the
  target database.

## Timeouts

- PostgreSQL: connect timeout 10s, plus a server-side
  `SET statement_timeout` derived from the request budget (30s by default) and
  `idle_in_transaction_session_timeout = 30000`. A timeout arrives as a driver
  error and becomes `QueryFailed` ("canceling statement due to statement
  timeout"). Connections run with `autocommit=True`.
- MySQL/MariaDB: connect timeout 10s, `SET SESSION max_execution_time` in
  milliseconds (ignored where unsupported), and every statement additionally
  runs under `asyncio.wait_for` because `max_execution_time` only covers
  `SELECT`.
- SQLite: `busy_timeout` plus the handler's own `asyncio.wait_for`.
- `/query` is also wrapped in `asyncio.wait_for` by the handler.

## Engine notes

### PostgreSQL

Catalog queries live in `pg_catalog`. Schemas exclude `pg_*` and
`information_schema`, ordered `public` first then alphabetical. Table kinds come
from `pg_class.relkind` (`r`/`p`/`f` → table, `v`/`m` → view). `row_estimate`
is `reltuples`, `NULL` until the table has been analyzed.

`ddl` is reconstructed from `pg_attribute` + `pg_constraint`, not stored
anywhere: it is readable but not byte-identical (identity columns show as plain
`NOT NULL`, storage parameters and ownership are dropped). Reconstruction is
best effort; if the catalog is unreadable by the connected user the field is
`NULL` and the rest of the response still renders. Views report `ddl: null`.

### MySQL / MariaDB

"Schema" means database: `table_data`/`table_structure` accept any database the
user can see and default to the connected `database`. Enums are named
`table.column` because MySQL has no named enum type. `SHOW CREATE TABLE` is the
source of `ddl`.

`information_schema` differs between 5.7, 8.x and MariaDB: `CHECK_CONSTRAINTS`
(MariaDB 10.2+, MySQL 8.0.16+) and `max_execution_time` fail soft. Index sizes
are not exposed by `information_schema`, so `indexes[].size_bytes` is always
`null`; the index `definition` is `name (col, col)` since no `CREATE INDEX` text
is available without parsing the DDL.

### SQLite

One schema named `main`, opened read/write unless `params.read_only` is true.
`row_estimate` is always `null`; `size_bytes` is the file size. Introspection
uses `PRAGMA table_info` / `index_list` / `index_info` / `foreign_key_list`.

## Row estimates

`tree()` row estimates are approximations from server statistics: PostgreSQL's
`reltuples` (stale until `ANALYZE`, `NULL` before the first analyze) and
MySQL's `TABLE_ROWS` (an InnoDB sample, not a count). Never use them for
pagination decisions; `table_data.total_rows` is the real count for the current
filter.
