import { describe, expect, it } from 'vitest';
import { analyze, maskNonCode, parseRelations, tokenize } from '../src/lib/complete/analyze';
import {
  columnSources,
  quoteIdentifier,
  suggest,
  type CompletionColumn,
  type CompletionData,
  type CompletionNames,
  type Suggestion,
} from '../src/lib/complete/suggest';

const COLUMNS: Record<string, CompletionColumn[]> = {
  'public.users': [
    { name: 'id', data_type: 'integer' },
    { name: 'email', data_type: 'text' },
    { name: 'created_at', data_type: 'timestamptz' },
  ],
  'public.orders': [
    { name: 'id', data_type: 'integer' },
    { name: 'user_id', data_type: 'integer' },
    { name: 'total', data_type: 'numeric' },
  ],
  'analytics.events': [{ name: 'name', data_type: 'text' }],
};

function data(overrides: Partial<CompletionData> = {}): CompletionData {
  return {
    schemas: ['public', 'analytics'],
    primarySchema: 'public',
    tables: [
      { schema: 'public', name: 'users', kind: 'table' },
      { schema: 'public', name: 'orders', kind: 'table' },
      { schema: 'public', name: 'admin_users', kind: 'view' },
      { schema: 'analytics', name: 'events', kind: 'table' },
    ],
    columns: (schema, table) => (schema === null ? null : (COLUMNS[`${schema}.${table}`] ?? [])),
    schemaLabel: 'schema',
    ...overrides,
  };
}

/** Splits a `|`-marked snippet into the text and the caret offset. */
function caretOf(source: string): { text: string; caret: number } {
  const caret = source.indexOf('|');
  if (caret < 0) throw new Error(`missing caret marker in ${source}`);
  return { text: source.slice(0, caret) + source.slice(caret + 1), caret };
}

function analyse(source: string) {
  const { text, caret } = caretOf(source);
  return analyze(text, caret);
}

function labels(suggestions: Suggestion[]): string[] {
  return suggestions.map((suggestion) => suggestion.label);
}

function propose(source: string, overrides: Partial<CompletionData> = {}) {
  const { text, caret } = caretOf(source);
  return suggest(analyze(text, caret), data(overrides), 'postgres');
}

describe('maskNonCode', () => {
  it('blanks literals and comments without changing the length', () => {
    const sql = "SELECT 'a;b' -- FROM nope\nFROM users";
    const { code, regions } = maskNonCode(sql);

    expect(code).toHaveLength(sql.length);
    expect(code).not.toContain('a;b');
    expect(code).not.toContain('nope');
    expect(code).toContain('FROM users');
    expect(regions).toHaveLength(2);
    expect(regions.every((region) => region.unclosed === false)).toBe(true);
  });

  it('marks an unterminated literal as unclosed', () => {
    const { regions } = maskNonCode("SELECT 'still typing");
    expect(regions[0]?.unclosed).toBe(true);
  });
});

describe('tokenize', () => {
  it('splits words, numbers and punctuation with offsets', () => {
    const tokens = tokenize('SELECT a.id FROM t1');
    expect(tokens.map((token) => token.value)).toEqual([
      'SELECT',
      'a',
      '.',
      'id',
      'FROM',
      't1',
    ]);
    expect(tokens[0]?.upper).toBe('SELECT');
    expect(tokens[3]?.kind).toBe('word');
    expect(tokens[2]?.kind).toBe('punct');
  });
});

describe('parseRelations', () => {
  it('reads a FROM list, aliases and joins', () => {
    expect(
      parseRelations(tokenize('SELECT * FROM shop.users u, orders AS o JOIN items i ON 1')),
    ).toEqual([
      { schema: 'shop', table: 'users', alias: 'u' },
      { schema: null, table: 'orders', alias: 'o' },
      { schema: null, table: 'items', alias: 'i' },
    ]);
  });

  it('ignores keywords that only look like tables', () => {
    expect(parseRelations(tokenize('SELECT * FROM users WHERE id IN (1, 2)'))).toEqual([
      { schema: null, table: 'users', alias: null },
    ]);
  });

  it('reads the target of an insert and an update', () => {
    expect(parseRelations(tokenize('INSERT INTO customers (name) VALUES ($1)'))).toEqual([
      { schema: null, table: 'customers', alias: null },
    ]);
    expect(parseRelations(tokenize('UPDATE public.orders SET total = 1'))).toEqual([
      { schema: 'public', table: 'orders', alias: null },
    ]);
  });
});

describe('analyze', () => {
  it('asks for a table after FROM', () => {
    const analysis = analyse('SELECT * FROM |');
    expect(analysis.enabled).toBe(true);
    expect(analysis.target).toBe('table');
    expect(analysis.prefix).toBe('');
    expect(analysis.relations).toEqual([]);
  });

  it('asks for a column after WHERE', () => {
    const analysis = analyse('SELECT * FROM users WHERE |');
    expect(analysis.target).toBe('column');
    expect(analysis.relations).toEqual([{ schema: null, table: 'users', alias: null }]);
  });

  it('keeps the column target for a qualified name', () => {
    const analysis = analyse('SELECT * FROM users u WHERE u.|');
    expect(analysis.target).toBe('column');
    expect(analysis.qualifier).toEqual(['u']);
  });

  it('keeps the table target for a schema-qualified name', () => {
    const analysis = analyse('SELECT * FROM analytics.|');
    expect(analysis.target).toBe('table');
    expect(analysis.qualifier).toEqual(['analytics']);
  });

  it('replaces the whole word when the caret is inside it', () => {
    const { text, caret } = caretOf('SELECT * FROM use|rs');
    const analysis = analyze(text, caret);
    expect(analysis.prefix).toBe('use');
    expect(analysis.replaceStart).toBe(text.indexOf('users'));
    expect(analysis.replaceEnd).toBe(text.indexOf('users') + 'users'.length);
  });

  it('only looks at the statement under the caret', () => {
    const analysis = analyse('SELECT * FROM orders; SELECT * FROM users WHERE |');
    expect(analysis.relations).toEqual([{ schema: null, table: 'users', alias: null }]);
  });

  it('stays disabled inside a literal', () => {
    expect(analyse("SELECT * FROM users WHERE name = 'jo|'").enabled).toBe(false);
  });

  it('stays disabled inside a comment', () => {
    expect(analyse('-- pick a table from |').enabled).toBe(false);
  });

  it('marks the first word of a statement', () => {
    expect(analyse('|').atStart).toBe(true);
    expect(analyse('SELECT * FROM users |').atStart).toBe(false);
  });

  it('asks for columns in an insert column list', () => {
    const analysis = analyse('INSERT INTO users (|');
    expect(analysis.target).toBe('column');
    expect(analysis.relations).toEqual([{ schema: null, table: 'users', alias: null }]);
  });
});

describe('suggest', () => {
  it('offers tables and schemas after FROM, never keywords', () => {
    const names = labels(propose('SELECT * FROM |'));
    expect(names).toContain('users');
    expect(names).toContain('public');
    expect(names).toContain('analytics');
    // Tables outside the primary schema are qualified, or nobody knows which one.
    expect(names).toContain('analytics.events');
    expect(names).not.toContain('SELECT');
  });

  it('ranks a prefix hit above a later segment hit', () => {
    const names = labels(propose('SELECT * FROM us|'));
    expect(names[0]).toBe('users');
    expect(names).toContain('admin_users');
  });

  it('offers the columns of the tables in the statement', () => {
    const names = labels(propose('SELECT | FROM users'));
    expect(names.slice(0, 3)).toEqual(['id', 'email', 'created_at']);
  });

  it('offers only the columns of a qualified relation', () => {
    const names = labels(propose('SELECT u.| FROM users u'));
    expect(names).toEqual(['id', 'email', 'created_at']);
  });

  it('offers tables of a qualified schema', () => {
    expect(labels(propose('SELECT * FROM analytics.|'))).toEqual(['events']);
  });

  it('adds qualified columns when two tables are in scope', () => {
    const names = labels(propose('SELECT | FROM users, orders'));
    expect(names).toContain('users.email');
    expect(names).toContain('orders.total');
    // The shared column name appears once, unqualified.
    expect(names.filter((name) => name === 'id')).toHaveLength(1);
  });

  it('starts an empty editor with statement keywords', () => {
    const names = labels(propose('|'));
    expect(names[0]).toBe('SELECT');
    expect(names).toContain('INSERT');
  });

  it('matches keywords regardless of case', () => {
    const names = labels(propose('sel|'));
    expect(names[0]).toBe('SELECT');
  });

  it('says nothing inside a literal', () => {
    expect(propose("SELECT * FROM users WHERE name = 'jo|'")).toEqual([]);
  });

  it('says nothing for an unknown qualifier', () => {
    expect(propose('SELECT * FROM users WHERE nope.|')).toEqual([]);
  });

  it('falls back to keywords while columns load', () => {
    const names = labels(propose('SELECT * FROM users WHERE |', { columns: () => null }));
    expect(names).not.toContain('id');
    expect(names).toContain('WHERE');
  });

  it('prefers keywords over types when nothing is typed', () => {
    const names = labels(propose('CREATE |'));
    expect(names[0]).toBe('TABLE');
  });

  it('offers the columns a statement needs to prefetch', () => {
    const { text, caret } = caretOf('SELECT | FROM users u JOIN orders o ON o.user_id = u.id');
    expect(columnSources(analyze(text, caret), data())).toEqual([
      { schema: 'public', name: 'users', kind: 'table' },
      { schema: 'public', name: 'orders', kind: 'table' },
    ]);
  });
});

describe('quoteIdentifier', () => {
  it('leaves plain names alone', () => {
    expect(quoteIdentifier('users', 'postgres')).toBe('users');
    expect(quoteIdentifier('user_events2', 'mysql')).toBe('user_events2');
  });

  it('quotes reserved words and odd names per dialect', () => {
    expect(quoteIdentifier('order', 'postgres')).toBe('"order"');
    expect(quoteIdentifier('order', 'sqlite')).toBe('"order"');
    expect(quoteIdentifier('order', 'mysql')).toBe('`order`');
    expect(quoteIdentifier('My Table', 'postgres')).toBe('"My Table"');
    expect(quoteIdentifier('we"ird', 'postgres')).toBe('"we""ird"');
  });
});

const NAMES: Record<string, CompletionNames> = {
  'public.orders': {
    index: ['orders_user_id_idx', 'orders_pkey'],
    constraint: ['orders_pkey', 'orders_total_check', 'orders_user_id_fkey'],
    foreignkey: ['orders_user_id_fkey'],
  },
};

function nameOf(schema: string | null, table: string): CompletionNames | null {
  return schema === null ? null : (NAMES[`${schema}.${table}`] ?? null);
}

describe('aliases and table object names', () => {
  it('offers an alias the statement declared, with its dot', () => {
    const suggestions = propose('SELECT * FROM orders o WHERE |');
    const alias = suggestions.find((suggestion) => suggestion.kind === 'alias');
    expect(alias?.label).toBe('o');
    expect(alias?.insert).toBe('o.');
    expect(alias?.detail).toBe('orders');
  });

  it('offers no alias when the statement declares none', () => {
    const suggestions = propose('SELECT * FROM orders WHERE |');
    expect(suggestions.some((suggestion) => suggestion.kind === 'alias')).toBe(false);
  });

  it('puts constraint and foreign-key names right after CONSTRAINT', () => {
    const suggestions = propose('ALTER TABLE orders ADD CONSTRAINT |', { names: nameOf });
    expect(suggestions[0]?.kind).toBe('constraint');
    expect(labels(suggestions)).toContain('orders_total_check');
    expect(labels(suggestions)).toContain('orders_user_id_fkey');
  });

  it('lists a name once when an index and a constraint share it', () => {
    const suggestions = propose('ALTER TABLE orders ADD CONSTRAINT |', { names: nameOf });
    expect(
      suggestions.filter((suggestion) => suggestion.label === 'orders_pkey'),
    ).toHaveLength(1);
    expect(
      suggestions.filter((suggestion) => suggestion.label === 'orders_user_id_fkey'),
    ).toHaveLength(1);
  });

  it('promotes index names after INDEX', () => {
    const suggestions = propose(
      'ALTER TABLE orders ADD CONSTRAINT c UNIQUE USING INDEX |',
      { names: nameOf },
    );
    expect(suggestions[0]?.kind).toBe('index');
    expect(labels(suggestions)).toContain('orders_user_id_idx');
  });

  it('offers no object names where no object is expected', () => {
    const suggestions = propose('ALTER TABLE orders ADD |', { names: nameOf });
    expect(labels(suggestions)).not.toContain('orders_user_id_idx');
    expect(suggestions.some((suggestion) => suggestion.kind === 'index')).toBe(false);
  });

  it('leaves object names out of a column position', () => {
    const suggestions = propose('SELECT | FROM orders', { names: nameOf });
    expect(suggestions.some((suggestion) => suggestion.kind === 'index')).toBe(false);
  });

  it('still works when the caller does not provide names', () => {
    const suggestions = propose('ALTER TABLE orders ADD CONSTRAINT |');
    expect(suggestions.length).toBeGreaterThan(0);
    expect(suggestions.some((suggestion) => suggestion.kind === 'constraint')).toBe(false);
  });
});
