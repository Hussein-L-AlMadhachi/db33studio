create table tabs (
    connection_id integer not null references connections(id) on delete cascade,
    id text not null,
    position integer not null,
    kind text not null check (kind in ('table', 'query')),
    title text not null,
    schema_name text,
    table_name text,
    sql text,
    view text check (view is null or view in ('data', 'structure')),
    where_clause text,
    order_by text,
    row_limit integer,
    row_offset integer,
    created_at text not null default (datetime('now')),
    updated_at text not null default (datetime('now')),
    primary key (connection_id, id)
);

create index tabs_connection_position on tabs (connection_id, position);

create table workspaces (
    connection_id integer primary key references connections(id) on delete cascade,
    active_tab_id text,
    updated_at text not null default (datetime('now'))
);
