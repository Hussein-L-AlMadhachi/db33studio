# DB33 Studio: build contract

Single-user, local database client. The backend is the FastAPI package in
`src/db33studio/`, the frontend is a Svelte 5 + TypeScript SPA in `web/`.
The UI follows `design/Database Client — UI Design.html`.

Supported engines: PostgreSQL, MySQL, SQLite, Redis.

## Run

```bash
# backend (port 2100), from the repo root
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
python scripts/build_ui.py          # stage the compiled UI into the package
python -m db33studio --debug        # or: db33studio --debug

# frontend (port 5173, proxies /api to 127.0.0.1:2100)
cd web
npm install
npm run dev
```

`pyproject.toml` declares the `db33studio` console script
(`db33studio.main:main`), which is what a `pip install db33studio` user types;
`python -m db33studio` runs the same entry point. Both bind `127.0.0.1` by
default, and `HOST` is the only way to widen that: the app has no
authentication, so exposing it must be an explicit choice.

The backend keeps its own metadata (saved connections and their open tabs) in a
local SQLite file in the per-user data directory
(`~/.local/share/db33studio/app.db` on Linux,
`%LOCALAPPDATA%\db33studio\app.db` on Windows,
`~/Library/Application Support/db33studio/app.db` on macOS), or at
`$DATABASE_PATH` when set. The schema comes from `db33studio/migrations/`.

| table | holds |
| --- | --- |
| `connections` | saved connections, passwords included as plain text |
| `tabs` | open workspace tabs per connection, ordered by `position`, primary key `(connection_id, id)` |
| `workspaces` | one row per connection that has saved tabs, holding `active_tab_id` |

`tabs` and `workspaces` reference `connections(id)` with `on delete cascade`, so
deleting a connection removes its whole workspace.

## Backend layout

```
src/db33studio/
  main.py server.py db.py errors.py logs.py
  engines/
    base.py        # Engine protocol, dataclasses, dialect helpers, errors
    registry.py    # open_engine(record) -> async context manager
    sqlite.py postgres.py mysql.py redis.py
    redis_commands.py  # tokenizer + blocked commands (pure functions)
  model/connections/{dto.py, service.py}
  model/tabs/{dto.py, service.py}   # workspace tabs, own the tabs/workspaces tables
  handlers/{index.py, deps.py, connections.py, tables.py, query.py, redis.py, tabs.py}
  lib/{response.py, http_errors.py, migrations.py}
  migrations/*.sql
  webui/           # compiled UI, written by scripts/build_ui.py (gitignored)
scripts/seed_demo.py  # reproducible SQLite demo database
tests/
```

Rules:

- Never keep a raw credential in an API response. `password` is write-only;
  responses expose `has_password`. The metadata SQLite file stores the password
  as plain text, because this is a local single-user tool.
- One connection to the target database per request. Always close it.
- Identifiers that come from the UI (`schema`, `table`) are quoted per dialect
  and validated against `[A-Za-z_][A-Za-z0-9_$]*`. Values are always
  placeholders.
- The `where` / `order_by` / `sql` fields are raw SQL by design (it is a
  database client). The UI sends them, the backend executes them verbatim.
  Never log the whole SQL at info level.
- Every target-database exception becomes HTTP 400 with
  `errcode: "QueryFailed"` and the original driver message in `message`
  (truncated to 800 chars). Connection failures become HTTP 400 with
  `errcode: "ConnectionFailed"`.
- Query timeout 30s (env `QUERY_TIMEOUT_SECONDS`), row cap 500 for `/query`,
  table page size cap 1000.

## Response envelope

Success (`lib/response.py` StandardResponse.success()):

```json
{ "detail": { "message": "ok", "data": { } } }
```

Error (`StandardResponse(...).error(...)`):

```json
{ "detail": { "errcode": "QueryFailed", "message": "relation \"x\" does not exist" } }
```

## API

Base path `/api`. All payloads below are the `data` object.

### Connections

`Connection`:

```ts
type Engine = "postgres" | "mysql" | "sqlite" | "redis";

interface Connection {
  id: number;
  name: string;
  engine: Engine;
  host: string | null;
  port: number | null;
  username: string | null;
  database: string | null;   // database name; Redis: logical db index as string
  file_path: string | null;  // SQLite only
  params: { ssl?: boolean; read_only?: boolean };
  has_password: boolean;
  last_used_at: string | null;
  created_at: string;
  updated_at: string;
}
```

`ConnectionInput` = name, engine plus the optional fields above (no id,
`password?: string | null`, `params?`). Defaults by engine:

| engine | host | port | username | database |
| --- | --- | --- | --- | --- |
| postgres | localhost | 5432 | postgres | postgres |
| mysql | localhost | 3306 | root | (empty) |
| sqlite | null | null | null | null |
| redis | localhost | 6379 | null | "0" |

Endpoints:

| method | path | body | data |
| --- | --- | --- | --- |
| GET | `/connections` | | `{ connections: Connection[] }` |
| POST | `/connections` | ConnectionInput | `{ connection: Connection }` |
| PATCH | `/connections/{id}` | partial ConnectionInput | `{ connection: Connection }` |
| DELETE | `/connections/{id}` | | `{ deleted: true }` |
| POST | `/connections/{id}/touch` | | `{ ok: true }` |
| POST | `/connections/test` | ConnectionInput | `TestResult` |
| POST | `/connections/{id}/test` | | `TestResult` |

`TestResult`:

```ts
{ ok: boolean; message: string; version: string | null; latency_ms: number }
```

### Workspace tabs

The tab strip is app state, not target-database state: open tabs are stored in
the metadata database, per connection, and restored when that connection is
reopened. Nothing is written to the target database.

`GET /connections/{id}/tabs`:

```ts
{
  tabs: WorkspaceTab[];        // ascending by saved position
  active_tab_id: string | null;
}

interface WorkspaceTab {
  id: string;                            // client generated, unique per connection
  kind: "table" | "query";
  title: string;
  schema: string | null;
  table: string | null;
  sql: string | null;                    // query tabs
  view: "data" | "structure" | null;     // table tabs
  where: string | null;                  // raw SQL, like the table endpoint
  order_by: string | null;
  limit: number | null;
  offset: number | null;
}
```

`PUT /connections/{id}/tabs` takes the same tab objects plus the active tab id,
and answers `{ "saved": number }`:

```json
{ "tabs": [ { "id": "query-1", "kind": "query", "title": "Query 1", "sql": "select 1" } ], "active_tab_id": "query-1" }
```

`active_tab_id` is optional and may be `null`. Missing tab keys are stored as
`null`, so a minimal tab object is enough.

Replace-all semantics: the stored set is deleted and rewritten inside one
transaction, and `position` is the index of the tab in the request array, so
the returned order is the array order. Sending `[]` clears the workspace, which
is also how closing a tab deletes it; there is no per-tab endpoint.

Rules:

- Tab ids come from the client (`query-1`, `table-2`, ...), are 1 to 64 chars of
  `[A-Za-z0-9_-]`, and must be unique within one request. The primary key is
  `(connection_id, id)`, so two connections may reuse an id.
- Limits: 200 tabs per workspace, `title` 200 chars, `sql` 200000 chars.
- `active_tab_id` is stored as sent; the backend does not require it to name a
  tab in the payload.
- Unknown `connection_id` -> HTTP 404 with `errcode: "NotFound"`, on both
  methods.
- Invalid body (bad `kind`, bad `view`, malformed or duplicate id) -> HTTP 422.
- Deleting the connection cascades to its `tabs` and `workspaces` rows.

### Schema tree

`GET /connections/{id}/tree`:

```ts
{
  engine: Engine;
  database: string | null;
  server_version: string;
  schemas: Array<{
    name: string;
    tables: Array<{ name: string; kind: "table" | "view"; row_estimate: number | null }>;
    enums: Array<{ name: string; values: string[] }>;
  }>;
  stats: { tables: number; views: number; enums: number; size_bytes: number | null };
}
```

SQLite has one schema named `main`. MySQL schemas are the databases visible to
the connected user; PostgreSQL schemas exclude `pg_*` and `information_schema`
unless they contain tables the user can read.

### Table data

`GET /connections/{id}/table?schema=&table=&where=&order_by=&limit=100&offset=0`

```ts
{
  columns: Array<{
    name: string;
    data_type: string;
    nullable: boolean;
    default: string | null;
    is_primary_key: boolean;
    is_foreign_key: boolean;
    references: string | null;   // "customers.id"
  }>;
  rows: Array<Record<string, unknown>>;
  total_rows: number;
  returned_rows: number;
  limit: number;
  offset: number;
  duration_ms: number;
}
```

Default ordering: primary key ascending when the table has one, otherwise no
ordering. `limit` is clamped to 1000, `offset` to >= 0. `total_rows` counts with
the same `where` and without the window.

### Table structure

`GET /connections/{id}/table/structure?schema=&table=`

```ts
{
  ddl: string | null;
  columns: Array<{
    name: string; data_type: string; nullable: boolean; default: string | null;
    is_primary_key: boolean; is_foreign_key: boolean; is_indexed: boolean;
    check: string | null; comment: string | null;
  }>;
  constraints: Array<{ name: string; kind: "PRIMARY KEY" | "FOREIGN KEY" | "UNIQUE" | "CHECK"; definition: string }>;
  indexes: Array<{ name: string; method: string; unique: boolean; definition: string; size_bytes: number | null }>;
  foreign_keys: {
    outgoing: Array<{ name: string; columns: string[]; references_table: string; references_columns: string[]; on_delete: string; on_update: string }>;
    incoming: Array<{ name: string; table: string; columns: string[]; on_delete: string }>;
  };
}
```

SQLite introspection uses `PRAGMA table_info`, `PRAGMA index_list`,
`PRAGMA index_info`, `PRAGMA foreign_key_list` and `sqlite_master`.

### Query

`POST /connections/{id}/query` body `{ "sql": "select 1", "limit": 1000 }`

```ts
{
  statements: Array<{
    id: string;                    // stable per statement text, keys the result tabs
    columns: Array<{ name: string; data_type: string }>;
    rows: Array<Record<string, unknown>>;
    row_count: number;
    duration_ms: number;
    command: string | null;
    truncated: boolean;
  }>;
  duration_ms: number;
}
```

Multiple `;`-separated statements are executed in order. Non-row statements
return `columns: []`, `rows: []` and `row_count` = affected rows. Values are
JSON-safe: dates/times become ISO strings, decimals become strings, bytes
become `0x`-prefixed hex truncated to 4 KiB, UUID/JSON become their text form.
`id` is derived from the statement text (identical statements are numbered in
order), so re-running an edited script keeps the id of every statement it did
not change.

### Redis

`GET /connections/{id}/redis/keys?pattern=*&type=&cursor=0&count=200`

```ts
{
  cursor: string;                 // "0" when the scan is finished
  keys: Array<{ key: string; type: "string"|"hash"|"list"|"set"|"zset"|"stream"|"none"; ttl_ms: number | null }>;
  scanned: number;
  total_keys: number | null;
  used_memory_human: string | null;
  version: string | null;
  duration_ms: number;
}
```

`type` filters with a `TYPE` check after `SCAN` (Redis has no server-side type
filter). `count` is clamped to 1000.

`GET /connections/{id}/redis/key?key=&cursor=0&count=100`

```ts
{
  key: string;
  type: "string"|"hash"|"list"|"set"|"zset"|"stream"|"none";
  ttl_ms: number | null;
  encoding: string | null;
  memory_bytes: number | null;
  length: number | null;
  columns: [string, string];      // headers for entries
  entries: Array<{ a: string; b: string }>;
  has_more: boolean;
  cursor: string;
  duration_ms: number;
}
```

Per type: string -> `["Format","Value"]`; hash -> `["Field","Value"]`;
list -> `["Index","Value"]`; set -> `["#","Member"]`;
zset -> `["Score","Member"]` (highest first); stream -> `["Entry ID","Fields"]`.
Large collections page through `SCAN`/`HSCAN`/`SSCAN`/`ZSCAN`, and list ranges
with `cursor` as the offset. `encoding` is `null` when `OBJECT ENCODING` is not
available to the connected user.

Command execution: `POST /connections/{id}/redis/command` body
`{ "command": "HGETALL user:1" }` -> `{ result_type: "string"|"integer"|"array"|"status"|"nil"; value: unknown; duration_ms: number }`.
The command is tokenized with quote support; destructive/admin commands are
rejected (`CONFIG`, `SHUTDOWN`, `DEBUG`, `MONITOR`, `SAVE`, `BGSAVE`,
`FLUSHALL`, `FLUSHDB`, `MIGRATE`, `REPLICAOF`, `SLAVEOF`, `ACL`, `MODULE`,
`SCRIPT`, `EVAL`, `EVALSHA`, `FUNCTION`).

Key mutations:

| method | path | body | data |
| --- | --- | --- | --- |
| POST | `/connections/{id}/redis/ttl` | `{ key, ttl_seconds }` | `{ ok: true }` (`ttl_seconds <= 0` removes the TTL) |
| POST | `/connections/{id}/redis/rename` | `{ key, new_key }` | `{ ok: true }` |
| DELETE | `/connections/{id}/redis/key?key=` | | `{ deleted: boolean }` |

## Design tokens

Dark (default) / light. Copy exactly into `web/src/app.css` as CSS variables;
Tailwind v4 maps them through `@theme inline`.

| token | dark | light |
| --- | --- | --- |
| bg | #0E1014 | #F6F7F9 |
| surface | #15181E | #FFFFFF |
| raised | #1C2028 | #F1F3F6 |
| border | #2A2F39 | #E1E4E9 |
| text | #E7E9ED | #14171C |
| muted | #A0A7B4 | #555D6B |
| faint | #8A92A0 | #646C7A |
| accent | #6AA6FF | #1F5FD6 |
| accentBg | rgba(106,166,255,.14) | #E8F0FE |
| pk | #F2B84B | #9A5B00 |
| fk | #B79CFF | #6A45D1 |
| ok | #4CC38A | #15803D |
| warn | #F59E5B | #B45309 |
| bad | #F27474 | #C42B2B |

Redis type colours, dark / light:
STRING #A0A7B4/#555D6B, HASH #6AA6FF/#1F5FD6, LIST #4CC38A/#15803D,
SET #F59E5B/#B45309, ZSET #B79CFF/#6A45D1, STREAM #F2B84B/#9A5B00.

Fonts: Inter for UI (400/500/600), JetBrains Mono for SQL and identifiers.
Base font size 13px, mono 12.5px. Radius: 6px controls, 8px cards/chips,
10-12px sections. Borders are 1px.

Layout metrics from the design: 48px title bar, 56px connection rail, 38px tab
strip, 300px row inspector, ~280px object tree, 32px grid rows, sticky grid
header.

## Screens

1. Shell: title bar (logo, sidebar toggle, connection chip with status dot +
   engine/address, jump search with Ctrl K, theme toggle), connection rail
   (PG/MY/SL/RD badges, dashed new-connection button), objects tree, tabs, table
   tab (Data / Structure). The tab strip keeps one tab per open query or table,
   restores it per connection from the metadata database, and reorders by drag
   and drop or with `Alt+Shift+Left` / `Alt+Shift+Right` on a focused tab, and
   `Alt+Left` / `Alt+Right` steps to the previous or next one. The title-bar
   panel toggle (or Ctrl/Cmd+B) collapses the objects tree, or the Redis key list
   when that engine is active; the table toolbar has the same toggle for the row
   inspector. Both are `aria-pressed` buttons and persist in `localStorage` under
   `db33studio-sidebar-collapsed` and `db33studio-inspector-collapsed`.
2. New connection view: saved connections on the left, engine cards, name,
   host/port, user/password, database (Redis logical DB / SQLite file + read
   only), URL preview, Test / Save / Save and connect.
3. Query tab: mono SQL textarea with a decorative line-number gutter, Run
   (Ctrl/Cmd+Enter runs the selection when there is one, otherwise the whole
   buffer), result grid per statement, and an outcome strip that is neutral
   "Running query" while in flight, green "Query succeeded" (statements, rows,
   duration) or red "Query failed" with Retry, mirrored by a persistent status
   chip in the tab toolbar. The textarea completes as you type: a `role=listbox`
   popup anchored under the caret (flipped above it when the editor is short),
   never taller than the editor frame and never more than 50 rows. Rows are
   keywords/functions/types from the dialect vocabulary, tables and views from
   the schema tree (prefixed with the schema unless it is the default one,
   `main` / `public` / the connected MySQL database), schema or database names
   when there is more than one, and columns of the tables the current statement
   mentions - bare, `alias.` or `table.` resolved, plus the aliases the statement
   declares (accepted with their trailing dot). After `CONSTRAINT` / `KEY` the
   table's constraint and foreign-key names come first, and after `INDEX` its
   index names, all taken from the same `/table/structure` payload and cached
   with the columns, which are dropped after a run so `CREATE` / `ALTER` is
   reflected. Object names are scoped to the tables the statement mentions, so a
   bare `DROP INDEX` has nothing to offer. The textarea keeps focus while the
   list is open and uses `aria-activedescendant` for the highlighted row. `Tab`
   accepts
   the highlighted row, `Enter` accepts it only while a word is half typed,
   `Ctrl/Cmd+Space` opens the list, `Escape` closes it without blurring, and
   `Ctrl/Cmd+Enter` still runs the query.
4. Structure view: the DDL block has its own line-number gutter that sticks to
   the left edge of the horizontal scroll container.
5. Redis browser: MATCH pattern, type filter chips, keys grouped by prefix with
   type badge and TTL, SCAN load more, key detail with Rename / Set TTL /
   Delete, meta row (TTL, length, memory, encoding), entries grid, command bar.

## Keyboard shortcuts

`lib/shortcuts.ts` holds the only key table. Components call
`registerShortcut(action, handler, { active?, global? })` and build their button
titles with `shortcutTitle(action, text)`, so a hover title cannot advertise a
chord that nothing listens for. One `keydown` listener on `window` dispatches;
it ignores events already handled closer to the caret (`defaultPrevented`), and
it skips `global` registrations while a dialog is open. When two surfaces
register the same action, the one mounted later wins, which is how `Alt+R`
refreshes an open table tab and falls back to the object tree otherwise.

`Ctrl/Cmd` is reserved for app-wide actions; `Alt` for panel actions, so no
typing is swallowed and no browser default is stolen (`Ctrl+W` would close the
browser tab, `Alt+W` closes ours).

| Action | Action id | Keys |
| --- | --- | --- |
| Run query / run Redis command / apply filters / save and connect | `runQuery`, `submit` | `Ctrl/Cmd+Enter` in the editor, `Alt+Enter` in a panel |
| Show / hide the sidebar | `toggleSidebar` | `Ctrl/Cmd+B` |
| Jump to a table or view | `jump` | `Ctrl/Cmd+K` |
| Switch dark / light | `toggleTheme` | `Ctrl/Cmd+Shift+L` |
| Connections screen | `openConnections` | `Alt+C` |
| New query | `newQuery` | `Alt+N` |
| New connection | `newConnection` | `Alt+Shift+N` |
| Close tab | `closeTab` | `Alt+W` |
| Previous / next tab | `previousTab`, `nextTab` | `Alt+Left`, `Alt+Right` |
| Move the open tab | `moveTabLeft`, `moveTabRight` | `Alt+Shift+Left`, `Alt+Shift+Right` |
| Data / Structure view | `showData`, `showStructure` | `Alt+1`, `Alt+2` |
| Row inspector | `toggleInspector` | `Alt+I` |
| Refresh the current panel, retry a failed load | `refresh` | `Alt+R` |
| Export the current grid (CSV or DDL) | `export` | `Alt+S` |
| Copy DDL / inspected row JSON | `copy` | `Alt+Shift+C` |
| Dismiss the query outcome strip | `dismiss` | `Alt+Shift+D` |
| Previous / next page | `previousPage`, `nextPage` | `Alt+[`, `Alt+]` |
| Clear the query | `clearQuery` | `Alt+X` |
| Rename / Set TTL / Delete a Redis key | `renameKey`, `setTtl`, `deleteKey` | `Alt+M`, `Alt+T`, `Alt+Delete` |
| Test / save a connection | `testConnection`, `saveConnection` | `Alt+T`, `Alt+S` |
| Close a dialog, cancel the connection form | `cancel` | `Esc` |


## Frontend layout

```
web/src/
  main.ts App.svelte app.css
  lib/api/{client.ts,types.ts,connections.ts,schema.ts,query.ts,redis.ts,tabs.ts}
  lib/stores/{theme.svelte.ts,layout.svelte.ts,connections.svelte.ts,workspace.svelte.ts,toast.svelte.ts,catalog.svelte.ts,columns.svelte.ts}
  lib/format.ts            # bytes, dates, numbers, cell display rules
  lib/shortcuts.ts         # the only key table, plus the window dispatcher
  lib/tabs.ts              # tab reordering and id helpers, pure functions
  lib/lines.ts             # line counts and gutter widths, pure functions
  lib/sql/vocabulary.ts    # keywords, types and functions shared by both below
  lib/complete/{analyze.ts,suggest.ts}  # caret analysis and the ranked suggestion list
  lib/highlight/{index.ts,sql.ts,redis.ts,shared.ts}  # per-dialect tokenizer, no dependencies
  lib/components/
    ui/          Button IconButton Input Select SegmentedControl Badge Spinner EmptyState ErrorState Modal Toast CopyButton
    layout/      TitleBar ConnectionRail EngineBadge ThemeToggle JumpSearch
    connections/ ConnectionView EnginePicker ConnectionForm SavedConnections
    workspace/   TabsBar WelcomeEmpty
    schema/      ObjectTree TreeSection
    table/       TableTab TableToolbar FilterBar RowInspector Pagination StructureView
    data/        DataGrid
    query/       QueryTab SqlEditor CompletionList ResultGrid
    redis/       RedisBrowser KeyList KeyDetail CommandBar
```

The query tab's editor pane is resizable (pointer drag on the separator,
`ArrowUp`/`ArrowDown`/`Home`/`End` when it has focus, double-click to reset) and
its height is stored in `localStorage` under `db33studio-query-editor-height`.
`SqlEditor` and the Redis `CommandBar` share the layered `<pre>` + transparent
`<textarea>` technique, and both highlight with the dialect of the active
connection. `StructureView` renders the table DDL through the same `highlight()`
helper, so keywords, types, strings and quoted identifiers are coloured there
too while the copy/export path still uses the raw string. Each constraint and
index definition in that view goes through `highlight()` as well, and those
lines use `whitespace-pre-wrap` so long definitions wrap instead of being cut
off by the section's `overflow-hidden`.

Line numbers are decorative. `lib/lines.ts` turns a text into a line count, a
gutter width and the `1\n2\n3` number text. `SqlEditor` renders that text in an
opaque gutter and translates it by `scrollTop` so it follows vertical scrolling;
`StructureView` renders it in a `sticky left-0` column inside the DDL's
horizontal scroll container. The shared `.line-numbers` class in `app.css` sets
`user-select: none`, `-webkit-user-select: none` and `pointer-events: none`, and
both gutters are `aria-hidden`, so the numbers never join a copy, a drag
selection or the accessibility tree.

`workspace.svelte.ts` owns the tab set. It restores from
`GET /connections/{id}/tabs` when a connection is opened and saves the whole set
through `PUT` with an 800 ms debounce, so typing does not hammer the API. Any
structural change (open, close, reorder, focus change) goes through the same
debounce, and switching connections flushes the previous connection's pending
save first. A failed restore or save stays silent; the workspace just starts
empty on an older backend.

Conventions: Svelte 5 runes; `$props()` with typed props; no `any`; one
component per file; shared helpers in `lib/`; API calls only through
`lib/api/*`; state only in `.svelte.ts` stores; Tailwind utilities plus CSS
token variables, no inline colour literals (use tokens); every async action has
a loading and an error state; keyboard accessible controls (real `button`,
labels for inputs, roles for tablist).

## Tests

- `tests/` (pytest): SQLite engine end to end, connection CRUD and
  validation, table/query endpoints, workspace tab persistence (round trip,
  replace-all, cascade delete, validation), Redis tokenizer and a
  fakeredis-backed Redis engine. Run `python -m pytest -q` from the repo root.
  Live PostgreSQL and MySQL checks are skipped unless `TEST_POSTGRES_DSN` /
  `TEST_MYSQL_DSN` are set; when enabled they create and drop a probe table in
  that database.
- `web/tests/` (vitest): formatters, CSV escaping, connection addresses, tab
  reordering and gutter helpers. Run `npm test` from `web/`.
- `web`: `npm run check` (svelte-check) and `npm run build` must pass.
