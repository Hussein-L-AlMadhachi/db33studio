create table connections (
    id integer primary key,
    name text not null,
    engine text not null,
    host text,
    port integer,
    username text,
    password text,
    database_name text,
    file_path text,
    params text not null default '{}',
    last_used_at text,
    created_at text not null default (datetime('now')),
    updated_at text not null default (datetime('now'))
);
