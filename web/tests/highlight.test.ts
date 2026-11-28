import { describe, expect, it } from 'vitest';
import { dialectLabel, highlight } from '../src/lib/highlight';

describe('dialectLabel', () => {
  it('names every dialect', () => {
    expect(dialectLabel('postgres')).toBe('PostgreSQL');
    expect(dialectLabel('mysql')).toBe('MySQL');
    expect(dialectLabel('sqlite')).toBe('SQLite');
    expect(dialectLabel('redis')).toBe('Redis');
  });
});

describe('SQL highlighting', () => {
  it('escapes markup instead of rendering it', () => {
    const html = highlight(`SELECT '<img src=x onerror=alert(1)>'`, 'postgres');

    expect(html).not.toContain('<img');
    expect(html).toContain('&lt;img');
  });

  it('colours keywords, strings, numbers and comments', () => {
    const html = highlight("SELECT 'hello' FROM orders -- note\nWHERE id = 42", 'postgres');

    expect(html).toContain('<span class="syntax-keyword">SELECT</span>');
    expect(html).toContain('<span class="syntax-string">&#39;hello&#39;</span>');
    expect(html).toContain('<span class="syntax-keyword">FROM</span>');
    expect(html).toContain('<span class="syntax-comment">-- note</span>');
    expect(html).toContain('<span class="syntax-number">42</span>');
  });

  it('uses the PostgreSQL vocabulary', () => {
    const html = highlight('INSERT INTO t VALUES (1) RETURNING id::bigint', 'postgres');

    expect(html).toContain('<span class="syntax-keyword">RETURNING</span>');
    expect(html).toContain('<span class="syntax-operator">::</span>');
    expect(html).toContain('<span class="syntax-type">bigint</span>');
  });

  it('does not treat a MySQL keyword as one in SQLite', () => {
    expect(highlight('CREATE TABLE t (id INT AUTO_INCREMENT)', 'mysql')).toContain(
      '<span class="syntax-keyword">AUTO_INCREMENT</span>',
    );
    expect(highlight('CREATE TABLE t (id INT AUTO_INCREMENT)', 'sqlite')).not.toContain(
      'syntax-keyword">AUTO_INCREMENT',
    );
  });

  it('knows SQLite-only statements', () => {
    expect(highlight('PRAGMA table_info(orders)', 'sqlite')).toContain(
      '<span class="syntax-keyword">PRAGMA</span>',
    );
  });

  it('treats double quotes as an identifier in PostgreSQL and a string in MySQL', () => {
    const postgres = highlight('SELECT "total" FROM orders', 'postgres');
    const mysql = highlight('SELECT "total" FROM orders', 'mysql');

    expect(postgres).toContain('<span class="syntax-ident">&quot;total&quot;</span>');
    expect(mysql).toContain('<span class="syntax-string">&quot;total&quot;</span>');
  });

  it('highlights PostgreSQL dollar-quoted bodies', () => {
    const html = highlight('SELECT $body$ a; b $body$', 'postgres');

    expect(html).toContain('<span class="syntax-string">$body$ a; b $body$</span>');
  });

  it('keeps unknown identifiers as plain text', () => {
    const html = highlight('SELECT my_column FROM t', 'postgres');

    expect(html).toContain('my_column');
    expect(html).not.toContain('syntax-keyword">my_column');
  });
});

describe('DDL highlighting', () => {
  it('colours a PostgreSQL CREATE TABLE statement', () => {
    const ddl = [
      'CREATE TABLE "public"."messages" (',
      '  "id" bigint NOT NULL,',
      '  "created_at" timestamp without time zone DEFAULT now() NOT NULL,',
      '  CONSTRAINT "messages_pkey" PRIMARY KEY ("id")',
      ');',
    ].join('\n');
    const html = highlight(ddl, 'postgres');

    expect(html).toContain('<span class="syntax-keyword">CREATE</span>');
    expect(html).toContain('<span class="syntax-keyword">TABLE</span>');
    expect(html).toContain('<span class="syntax-ident">&quot;public&quot;</span>');
    expect(html).toContain('<span class="syntax-type">bigint</span>');
    expect(html).toContain('<span class="syntax-type">timestamp</span>');
    expect(html).toContain('<span class="syntax-keyword">without</span>');
    expect(html).toContain('<span class="syntax-keyword">zone</span>');
    expect(html).toContain('<span class="syntax-keyword">PRIMARY</span>');
    expect(html).toContain('<span class="syntax-keyword">CONSTRAINT</span>');
    expect(html).toContain('<span class="syntax-function">now</span>');
  });

  it('colours a MySQL SHOW CREATE TABLE statement', () => {
    const ddl = [
      'CREATE TABLE `users` (',
      '  `id` bigint NOT NULL AUTO_INCREMENT,',
      '  `role` varchar(31) NOT NULL DEFAULT \'user\',',
      '  PRIMARY KEY (`id`)',
      ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='accounts'",
    ].join('\n');
    const html = highlight(ddl, 'mysql');

    expect(html).toContain('<span class="syntax-ident">`users`</span>');
    expect(html).toContain('<span class="syntax-type">bigint</span>');
    expect(html).toContain('<span class="syntax-keyword">AUTO_INCREMENT</span>');
    expect(html).toContain('<span class="syntax-type">varchar</span>');
    expect(html).toContain('<span class="syntax-string">&#39;user&#39;</span>');
    expect(html).toContain('<span class="syntax-keyword">ENGINE</span>');
    expect(html).toContain('<span class="syntax-keyword">CHARSET</span>');
    expect(html).toContain('<span class="syntax-keyword">COMMENT</span>');
  });

  it('escapes a DDL body that contains angle brackets', () => {
    const html = highlight('CREATE TABLE "t" ("a" text DEFAULT \'<b>\')', 'postgres');

    expect(html).not.toContain('<b>');
    expect(html).toContain('&lt;b&gt;');
  });
});

describe('constraint and index definitions', () => {
  it('colours a PostgreSQL CHECK constraint', () => {
    const html = highlight(
      "CHECK (((role)::text = ANY ((ARRAY['user'::character varying])::text[])))",
      'postgres',
    );

    expect(html).toContain('<span class="syntax-keyword">CHECK</span>');
    expect(html).toContain('<span class="syntax-keyword">ANY</span>');
    expect(html).toContain('<span class="syntax-keyword">ARRAY</span>');
    expect(html).toContain('<span class="syntax-type">character</span>');
    expect(html).toContain('<span class="syntax-type">varying</span>');
    expect(html).toContain('<span class="syntax-string">&#39;user&#39;</span>');
    expect(html).toContain('<span class="syntax-operator">::</span>');
  });

  it('colours a PostgreSQL foreign key constraint', () => {
    const html = highlight(
      'FOREIGN KEY (conversation_id) REFERENCES conversations(id)',
      'postgres',
    );

    expect(html).toContain('<span class="syntax-keyword">FOREIGN</span>');
    expect(html).toContain('<span class="syntax-keyword">KEY</span>');
    expect(html).toContain('<span class="syntax-keyword">REFERENCES</span>');
  });

  it('colours a CREATE INDEX definition', () => {
    const html = highlight(
      'CREATE UNIQUE INDEX messages_pkey ON public.messages USING btree (id)',
      'postgres',
    );

    expect(html).toContain('<span class="syntax-keyword">CREATE</span>');
    expect(html).toContain('<span class="syntax-keyword">UNIQUE</span>');
    expect(html).toContain('<span class="syntax-keyword">INDEX</span>');
    expect(html).toContain('<span class="syntax-keyword">ON</span>');
    expect(html).toContain('<span class="syntax-keyword">USING</span>');
  });

  it('keeps MySQL index names readable as identifiers', () => {
    const html = highlight('UNIQUE KEY `users_email_key` (`email`)', 'mysql');

    expect(html).toContain('<span class="syntax-keyword">UNIQUE</span>');
    expect(html).toContain('<span class="syntax-keyword">KEY</span>');
    expect(html).toContain('<span class="syntax-ident">`users_email_key`</span>');
    expect(html).toContain('<span class="syntax-ident">`email`</span>');
  });
});

describe('Redis highlighting', () => {
  it('highlights the command and its arguments', () => {
    const html = highlight('HGETALL user:1042', 'redis');

    expect(html).toContain('<span class="syntax-command">HGETALL</span>');
    expect(html).toContain('user:1042');
  });

  it('highlights quoted arguments and numbers', () => {
    const html = highlight('SET "a b" 42', 'redis');

    expect(html).toContain('<span class="syntax-string">&quot;a b&quot;</span>');
    expect(html).toContain('<span class="syntax-number">42</span>');
  });

  it('starts a new command after a line break', () => {
    const html = highlight('PING\nTTL user:1', 'redis');

    expect(html).toContain('<span class="syntax-command">PING</span>');
    expect(html).toContain('<span class="syntax-command">TTL</span>');
  });
});
