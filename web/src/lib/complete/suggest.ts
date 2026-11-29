/**
 * Turns an analysis plus the connection catalog into the rows of the popup.
 *
 * The rows depend on the grammar position the analysis reports: a table name
 * after `FROM`, a bare clause keyword after a table reference, an expression
 * inside `WHERE`. Only keywords that can legally sit in that position are
 * offered, unlike a plain vocabulary dump where every word fits everywhere.
 *
 * Kept free of DOM and store access so it can be reasoned about (and tested)
 * with plain objects: the caller passes a `CompletionData` whose `columns`
 * callback reads whatever cache it likes.
 */
import {
  FUNCTIONS,
  isFunction,
  isKeyword,
  isType,
  typesFor,
  type SqlDialect,
} from '../sql/vocabulary';
import type { Analysis, Relation, StatementKind } from './analyze';

export type SuggestionKind =
  | 'keyword'
  | 'function'
  | 'type'
  | 'table'
  | 'view'
  | 'column'
  | 'schema'
  | 'alias'
  | 'index'
  | 'constraint'
  | 'foreignkey';

export interface Suggestion {
  kind: SuggestionKind;
  /** Text shown in the list, and inserted unless `insert` differs. */
  label: string;
  insert: string;
  /** Offset of the caret inside `insert`; defaults to its end. */
  caret?: number;
  /** Short hint on the right: a data type, `table`, `keyword`... */
  detail: string;
}

export interface CompletionColumn {
  name: string;
  data_type: string;
}

export interface CompletionTable {
  /** Null when neither the statement nor the tree qualified the table. */
  schema: string | null;
  name: string;
  kind: 'table' | 'view';
}

export interface CompletionData {
  /** Schema (or MySQL database) names, in the order the tree reports them. */
  schemas: string[];
  /** The schema unqualified table names resolve to. */
  primarySchema: string | null;
  tables: CompletionTable[];
  /** Columns of one table, or null while they are still being loaded. */
  columns: (schema: string | null, table: string) => CompletionColumn[] | null;
  /** Index, constraint and foreign-key names of one table, when loaded. */
  names?: (schema: string | null, table: string) => CompletionNames | null;
  /** What the popup calls a schema: `schema`, or `database` on MySQL. */
  schemaLabel: string;
}

/** Object names that live beside the columns in a table's structure. */
export interface CompletionNames {
  index: string[];
  constraint: string[];
  foreignkey: string[];
}

/** The list never grows past this, however large the database is. */
export const MAX_SUGGESTIONS = 50;

const KIND_BONUS: Record<SuggestionKind, number> = {
  column: 4,
  table: 4,
  view: 4,
  schema: 3,
  alias: 3,
  function: 2,
  index: 2,
  constraint: 2,
  foreignkey: 2,
  keyword: 1,
  type: 0,
};

/** Keywords that make sense right after a given keyword, most likely first. */
const LEADING_KEYWORDS: Record<string, string[]> = {
  GROUP: ['BY'],
  ORDER: ['BY'],
  PARTITION: ['BY'],
  CREATE: [
    'TABLE',
    'INDEX',
    'VIEW',
    'SCHEMA',
    'DATABASE',
    'SEQUENCE',
    'TYPE',
    'FUNCTION',
    'TRIGGER',
    'UNIQUE',
    'TEMP',
    'TEMPORARY',
    'MATERIALIZED',
  ],
  ALTER: ['TABLE', 'INDEX', 'VIEW', 'SCHEMA', 'DATABASE', 'SEQUENCE'],
  DROP: ['TABLE', 'INDEX', 'VIEW', 'SCHEMA', 'DATABASE', 'SEQUENCE', 'TYPE', 'FUNCTION'],
  INSERT: ['INTO'],
  DELETE: ['FROM'],
  LEFT: ['JOIN', 'OUTER'],
  RIGHT: ['JOIN', 'OUTER'],
  FULL: ['JOIN', 'OUTER'],
  INNER: ['JOIN'],
  CROSS: ['JOIN'],
  NATURAL: ['JOIN'],
  UNION: ['ALL', 'SELECT'],
  EXCEPT: ['ALL', 'SELECT'],
  INTERSECT: ['ALL', 'SELECT'],
  EXPLAIN: ['SELECT', 'ANALYZE'],
  UNIQUE: ['INDEX', 'CONSTRAINT'],
  PRIMARY: ['KEY'],
  FOREIGN: ['TABLE', 'KEY'],
  TEMP: ['TABLE', 'VIEW'],
  TEMPORARY: ['TABLE', 'VIEW'],
  MATERIALIZED: ['VIEW'],
};

/** Keywords that open a statement, most useful first. */
const STARTER_KEYWORDS = [
  'SELECT',
  'INSERT',
  'UPDATE',
  'DELETE',
  'CREATE',
  'ALTER',
  'DROP',
  'WITH',
  'EXPLAIN',
  'TRUNCATE',
  'SHOW',
  'DESCRIBE',
  'PRAGMA',
  'BEGIN',
  'COMMIT',
  'ROLLBACK',
  'VACUUM',
  'ANALYZE',
  'USE',
];

/** Words that can follow a finished table reference, per statement verb. */
const RELATION_KEYWORDS: Record<StatementKind, string[]> = {
  select: [
    'WHERE',
    'JOIN',
    'LEFT',
    'INNER',
    'RIGHT',
    'FULL',
    'CROSS',
    'NATURAL',
    'GROUP',
    'ORDER',
    'HAVING',
    'LIMIT',
    'OFFSET',
    'UNION',
    'EXCEPT',
    'INTERSECT',
    'RETURNING',
    'WINDOW',
    'FETCH',
    'FOR',
  ],
  insert: ['VALUES', 'SELECT', 'DEFAULT', 'RETURNING', 'OVERRIDING', 'ON'],
  update: ['SET', 'FROM', 'WHERE', 'RETURNING'],
  delete: ['WHERE', 'USING', 'RETURNING', 'ORDER', 'LIMIT'],
  create: ['AS', 'WITH', 'SELECT', 'TABLESPACE', 'USING', 'ON', 'INHERITS', 'PARTITION'],
  alter: [
    'ADD',
    'ALTER',
    'DROP',
    'RENAME',
    'SET',
    'OWNER',
    'ENABLE',
    'DISABLE',
    'VALIDATE',
    'CLUSTER',
    'INHERIT',
    'OF',
    'ATTACH',
    'DETACH',
    'NO',
  ],
  drop: ['CASCADE', 'RESTRICT'],
  other: ['WHERE', 'JOIN', 'GROUP', 'ORDER', 'LIMIT'],
};

/** Keywords that start an expression in a select list. */
const SELECT_OPERAND_KEYWORDS = [
  'DISTINCT',
  'ALL',
  'CASE',
  'CAST',
  'EXISTS',
  'NOT',
  'NULL',
  'TRUE',
  'FALSE',
  'CURRENT_DATE',
  'CURRENT_TIME',
  'CURRENT_TIMESTAMP',
];

/** Keywords that end a select list, once an expression is complete. */
const SELECT_TAIL_KEYWORDS = ['AS', 'INTO', 'FROM'];

/** Keywords that start an expression in a condition. */
const CONDITION_OPERAND_KEYWORDS = [
  'NOT',
  'NULL',
  'TRUE',
  'FALSE',
  'CASE',
  'EXISTS',
  'CURRENT_DATE',
  'CURRENT_TIME',
  'CURRENT_TIMESTAMP',
];

/** Operators that continue a boolean expression. */
const CONDITION_OPERATORS = ['AND', 'OR', 'IS', 'NOT', 'IN', 'LIKE', 'ILIKE', 'BETWEEN', 'ESCAPE'];

/** Join starters, valid after a `WHERE` or an `ON` condition is complete. */
const JOIN_KEYWORDS = ['JOIN', 'LEFT', 'RIGHT', 'FULL', 'INNER', 'CROSS', 'NATURAL'];

const WHERE_TAIL_KEYWORDS = [
  'GROUP',
  'ORDER',
  'HAVING',
  'LIMIT',
  'OFFSET',
  'UNION',
  'EXCEPT',
  'INTERSECT',
  'RETURNING',
  'WINDOW',
  'FETCH',
  'FOR',
];

const ON_TAIL_KEYWORDS = [...JOIN_KEYWORDS, 'WHERE', ...WHERE_TAIL_KEYWORDS];

const HAVING_TAIL_KEYWORDS = [
  'ORDER',
  'LIMIT',
  'OFFSET',
  'UNION',
  'EXCEPT',
  'INTERSECT',
  'FETCH',
  'FOR',
];

const GROUP_TAIL_KEYWORDS = ['HAVING', 'ORDER', 'LIMIT', 'OFFSET', 'UNION', 'EXCEPT', 'INTERSECT'];

const ORDER_KEYWORDS = ['ASC', 'DESC', 'NULLS', 'LIMIT', 'OFFSET', 'FETCH', 'FOR'];

const UPDATE_TAIL_KEYWORDS = ['FROM', 'WHERE', 'RETURNING'];

const VALUES_OPERAND_KEYWORDS = [
  'NULL',
  'DEFAULT',
  'TRUE',
  'FALSE',
  'CURRENT_DATE',
  'CURRENT_TIME',
  'CURRENT_TIMESTAMP',
];

const VALUES_TAIL_KEYWORDS = ['RETURNING', 'ON'];

/** Column constraints that can follow a type. */
const TYPE_TAIL_KEYWORDS = [
  'NOT',
  'NULL',
  'DEFAULT',
  'PRIMARY',
  'REFERENCES',
  'UNIQUE',
  'CHECK',
  'COLLATE',
  'GENERATED',
  'CONSTRAINT',
];

const FUNCTION_WORDS: readonly string[] = [...FUNCTIONS].sort();

/** Calls that take no arguments, so the caret belongs after the parentheses. */
const NULLARY_FUNCTIONS: ReadonlySet<string> = new Set(['LAST_INSERT_ID', 'NOW']);

const STAR: Suggestion = {
  kind: 'keyword',
  label: '*',
  insert: '*',
  detail: 'all columns',
};

type Resolution =
  | { kind: 'none' }
  | { kind: 'columns'; table: CompletionTable }
  | { kind: 'tables'; schema: string }
  | { kind: 'unknown' };

interface ColumnSource {
  table: CompletionTable;
  /** Name used for the qualified variants: the alias, or the table name. */
  qualifier: string;
}

function sameName(left: string | null | undefined, right: string | null | undefined): boolean {
  if (left === null || left === undefined || right === null || right === undefined) return false;
  return left.toLowerCase() === right.toLowerCase();
}

/** Quotes an identifier only when the dialect would otherwise choke on it. */
export function quoteIdentifier(name: string, dialect: SqlDialect): string {
  const simple =
    /^[A-Za-z_][A-Za-z0-9_$]*$/.test(name) &&
    !isKeyword(name, dialect) &&
    !isType(name, dialect) &&
    !isFunction(name);
  if (simple) return name;

  const quote = dialect === 'mysql' ? '`' : '"';
  return `${quote}${name.split(quote).join(quote + quote)}${quote}`;
}

function findTable(
  schema: string | null,
  name: string,
  data: CompletionData,
): CompletionTable | null {
  const candidates = data.tables.filter((table) => sameName(table.name, name));
  if (candidates.length === 0) return null;
  if (schema !== null) {
    return candidates.find((table) => sameName(table.schema, schema)) ?? null;
  }
  return (
    candidates.find((table) => sameName(table.schema, data.primarySchema)) ?? candidates[0] ?? null
  );
}

/** A table mentioned by the statement, with the schema it resolves to. */
function tableFromRelation(relation: Relation, data: CompletionData): CompletionTable {
  const known = findTable(relation.schema, relation.table, data);
  if (known !== null) return known;
  return {
    schema: relation.schema ?? data.primarySchema,
    name: relation.table,
    kind: 'table',
  };
}

function resolveQualifier(
  parts: string[],
  relations: Relation[],
  data: CompletionData,
  target: Analysis['target'],
): Resolution {
  const last = parts[parts.length - 1];
  if (last === undefined) return { kind: 'none' };

  const schemaPart = parts.length >= 2 ? (parts[parts.length - 2] ?? null) : null;
  if (schemaPart !== null) {
    const table = findTable(schemaPart, last, data);
    return table === null ? { kind: 'unknown' } : { kind: 'columns', table };
  }

  const relation =
    relations.find((candidate) => sameName(candidate.alias, last)) ??
    relations.find((candidate) => sameName(candidate.table, last));
  const fromStatement = relation === undefined ? null : tableFromRelation(relation, data);
  const fromCatalog = findTable(null, last, data);
  const schema = data.schemas.find((candidate) => sameName(candidate, last)) ?? null;

  if (target === 'table') {
    if (schema !== null) return { kind: 'tables', schema };
    if (fromStatement !== null) return { kind: 'columns', table: fromStatement };
    if (fromCatalog !== null) return { kind: 'columns', table: fromCatalog };
    return { kind: 'unknown' };
  }

  if (fromStatement !== null) return { kind: 'columns', table: fromStatement };
  if (fromCatalog !== null) return { kind: 'columns', table: fromCatalog };
  if (schema !== null) return { kind: 'tables', schema };
  return { kind: 'unknown' };
}

/** Keyword rows. A trailing space saves the keystroke that separates words. */
function keywordSuggestions(words: string[]): Suggestion[] {
  return words.map((word) => ({
    kind: 'keyword',
    label: word,
    insert: `${word} `,
    detail: 'keyword',
  }));
}

/** Function rows, inserted as a call with the caret between the parentheses. */
function functionSuggestions(): Suggestion[] {
  return FUNCTION_WORDS.map((word) => {
    const call = `${word}()`;
    return {
      kind: 'function' as const,
      label: word,
      insert: call,
      caret: NULLARY_FUNCTIONS.has(word) ? call.length : word.length + 1,
      detail: 'function',
    };
  });
}

function typeSuggestions(dialect: SqlDialect): Suggestion[] {
  return typesFor(dialect).map((word) => ({
    kind: 'type',
    label: word,
    insert: `${word} `,
    detail: 'type',
  }));
}

function tableSuggestions(
  schemaFilter: string | null,
  data: CompletionData,
  dialect: SqlDialect,
): Suggestion[] {
  const suggestions: Suggestion[] = [];

  if (schemaFilter !== null) {
    for (const table of data.tables) {
      if (!sameName(table.schema, schemaFilter)) continue;
      const name = quoteIdentifier(table.name, dialect);
      suggestions.push({
        kind: table.kind === 'view' ? 'view' : 'table',
        label: name,
        insert: name,
        detail: table.kind,
      });
    }
    return suggestions;
  }

  // With more than one schema the popup needs to say where a table lives, or
  // the user is left guessing which `users` the statement will read.
  if (data.schemas.length > 1) {
    for (const schema of data.schemas) {
      const name = quoteIdentifier(schema, dialect);
      suggestions.push({
        kind: 'schema',
        label: name,
        insert: `${name}.`,
        detail: data.schemaLabel,
      });
    }
  }

  for (const table of data.tables) {
    const bare = quoteIdentifier(table.name, dialect);
    const qualified =
      data.primarySchema !== null &&
      table.schema !== null &&
      !sameName(table.schema, data.primarySchema);
    const name = qualified
      ? `${quoteIdentifier(table.schema ?? '', dialect)}.${bare}`
      : bare;

    suggestions.push({
      kind: table.kind === 'view' ? 'view' : 'table',
      label: name,
      insert: name,
      detail: table.kind,
    });
  }

  return suggestions;
}

function columnSuggestions(
  sources: ColumnSource[],
  data: CompletionData,
  dialect: SqlDialect,
  includeQualified: boolean,
): Suggestion[] {
  const suggestions: Suggestion[] = [];
  const seen = new Set<string>();

  for (const source of sources) {
    const columns = data.columns(source.table.schema, source.table.name);
    if (columns === null) continue;

    for (const column of columns) {
      const key = column.name.toLowerCase();
      if (!seen.has(key)) {
        seen.add(key);
        const name = quoteIdentifier(column.name, dialect);
        suggestions.push({
          kind: 'column',
          label: name,
          insert: name,
          detail: column.data_type,
        });
      }
    }
  }

  // Two tables in scope means a bare column name can be ambiguous; the
  // qualified form is offered right after the plain one.
  if (includeQualified) {
    for (const source of sources) {
      const columns = data.columns(source.table.schema, source.table.name);
      if (columns === null) continue;

      for (const column of columns) {
        const qualifier = quoteIdentifier(source.qualifier, dialect);
        const name = `${qualifier}.${quoteIdentifier(column.name, dialect)}`;
        suggestions.push({
          kind: 'column',
          label: name,
          insert: name,
          detail: column.data_type,
        });
      }
    }
  }

  return suggestions;
}

/** Positions whose rows include columns, so their tables are worth loading. */
const COLUMN_CONTEXTS: ReadonlySet<Analysis['context']> = new Set([
  'select',
  'condition',
  'group',
  'order',
  'set',
]);

/** Relations whose columns the popup would show, for the caller to prefetch. */
export function columnSources(analysis: Analysis, data: CompletionData): CompletionTable[] {
  if (!analysis.enabled) return [];

  const resolution = resolveQualifier(
    analysis.qualifier,
    analysis.relations,
    data,
    analysis.target,
  );
  if (resolution.kind === 'columns') return [resolution.table];
  if (resolution.kind !== 'none') return [];
  if (!COLUMN_CONTEXTS.has(analysis.context)) return [];

  return analysis.relations.map((relation) => tableFromRelation(relation, data));
}

function scopeSources(analysis: Analysis, data: CompletionData): ColumnSource[] {
  return analysis.relations.map((relation) => ({
    table: tableFromRelation(relation, data),
    qualifier: relation.alias ?? relation.table,
  }));
}

/** Aliases the statement declares, so `o` is offered after `FROM orders o`. */
function aliasSuggestions(analysis: Analysis, dialect: SqlDialect): Suggestion[] {
  const suggestions: Suggestion[] = [];
  for (const relation of analysis.relations) {
    const alias = relation.alias;
    if (alias === null || alias === '') continue;
    const name = quoteIdentifier(alias, dialect);
    // An alias is only ever typed to qualify a column, so the dot comes with it.
    suggestions.push({
      kind: 'alias',
      label: name,
      insert: `${name}.`,
      detail: relation.table,
    });
  }
  return suggestions;
}

/** Keywords after which a table object name is the expected next word. */
const OBJECT_KEYWORDS: Record<string, (keyof CompletionNames)[]> = {
  INDEX: ['index'],
  CONSTRAINT: ['constraint', 'foreignkey'],
  KEY: ['constraint', 'foreignkey'],
};

interface ScopedObjects {
  index: Suggestion[];
  constraint: Suggestion[];
  foreignkey: Suggestion[];
}

function pushObjects(
  target: Suggestion[],
  candidates: string[],
  kind: SuggestionKind,
  detail: string,
  dialect: SqlDialect,
  seen: Set<string>,
): void {
  for (const name of candidates) {
    const key = `${kind}|${name.toLowerCase()}`;
    if (seen.has(key)) continue;
    seen.add(key);
    target.push({ kind, label: name, insert: quoteIdentifier(name, dialect), detail });
  }
}

/** Drops repeats by label, for names that can appear under two kinds. */
function uniqueByLabel(suggestions: Suggestion[]): Suggestion[] {
  const seen = new Set<string>();
  return suggestions.filter((suggestion) => {
    const key = suggestion.label.toLowerCase();
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** Index, constraint and foreign-key names of every table the statement reads. */
function objectSuggestions(
  analysis: Analysis,
  data: CompletionData,
  dialect: SqlDialect,
): ScopedObjects {
  const objects: ScopedObjects = { index: [], constraint: [], foreignkey: [] };
  const collect = data.names;
  if (collect === undefined) return objects;

  const seen = new Set<string>();
  for (const relation of analysis.relations) {
    const table = tableFromRelation(relation, data);
    const names = collect(table.schema, table.name);
    if (names === null) continue;

    pushObjects(objects.index, names.index, 'index', 'index', dialect, seen);
    pushObjects(objects.constraint, names.constraint, 'constraint', 'constraint', dialect, seen);
    pushObjects(objects.foreignkey, names.foreignkey, 'foreignkey', 'foreign key', dialect, seen);
  }
  return objects;
}

function matchTier(label: string, needle: string): number {
  const lower = label.toLowerCase();
  if (lower.startsWith(needle)) return 4;

  const boundary = Math.max(lower.lastIndexOf('.'), lower.lastIndexOf('_'));
  if (boundary >= 0 && lower.slice(boundary + 1).startsWith(needle)) return 3;
  if (lower.includes(needle)) return 2;

  // Last resort: `ugs` finds `user_groups`.
  let cursor = 0;
  for (const char of lower) {
    if (char === needle[cursor]) cursor += 1;
    if (cursor === needle.length) return 1;
  }
  return 0;
}

function rank(suggestions: Suggestion[], prefix: string): Suggestion[] {
  if (prefix === '') return suggestions;

  const needle = prefix.toLowerCase();
  const scored: { suggestion: Suggestion; tier: number; order: number }[] = [];

  suggestions.forEach((suggestion, order) => {
    const tier = matchTier(suggestion.label, needle);
    if (tier > 0) scored.push({ suggestion, tier, order });
  });

  scored.sort(
    (left, right) =>
      right.tier - left.tier ||
      KIND_BONUS[right.suggestion.kind] - KIND_BONUS[left.suggestion.kind] ||
      left.suggestion.label.length - right.suggestion.label.length ||
      left.order - right.order,
  );

  return scored.map((entry) => entry.suggestion);
}

function dedupe(suggestions: Suggestion[]): Suggestion[] {
  const seen = new Set<string>();
  return suggestions.filter((suggestion) => {
    const key = `${suggestion.kind}|${suggestion.label}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** Keywords that can legally continue a finished condition, judged by its clause. */
function conditionTail(clause: string | null): string[] {
  const rest =
    clause === 'ON' || clause === 'USING'
      ? ON_TAIL_KEYWORDS
      : clause === 'HAVING'
        ? HAVING_TAIL_KEYWORDS
        : WHERE_TAIL_KEYWORDS;
  return [...CONDITION_OPERATORS, ...rest];
}

/** The only keywords the current grammar position accepts. */
function keywordsAt(analysis: Analysis): string[] {
  switch (analysis.context) {
    case 'statement':
      return STARTER_KEYWORDS;
    case 'keyword': {
      // `CREATE UNIQUE |` is governed by UNIQUE, `UNION ALL |` by UNION.
      const nearest = analysis.after === null ? undefined : LEADING_KEYWORDS[analysis.after];
      if (nearest !== undefined) return nearest;
      return analysis.clause === null ? [] : (LEADING_KEYWORDS[analysis.clause] ?? []);
    }
    case 'select':
      return analysis.expectsOperand ? SELECT_OPERAND_KEYWORDS : SELECT_TAIL_KEYWORDS;
    case 'condition':
      return analysis.expectsOperand
        ? CONDITION_OPERAND_KEYWORDS
        : conditionTail(analysis.clause);
    case 'order':
      return analysis.expectsOperand ? [] : ORDER_KEYWORDS;
    case 'group':
      return analysis.expectsOperand ? [] : GROUP_TAIL_KEYWORDS;
    case 'set':
      return analysis.expectsOperand ? [] : UPDATE_TAIL_KEYWORDS;
    case 'values':
      return analysis.expectsOperand ? VALUES_OPERAND_KEYWORDS : VALUES_TAIL_KEYWORDS;
    case 'type':
      return TYPE_TAIL_KEYWORDS;
    case 'relation':
      return RELATION_KEYWORDS[analysis.statement];
    default:
      return [];
  }
}

/** The rows the popup shows for `analysis`, already ranked and capped. */
export function suggest(
  analysis: Analysis,
  data: CompletionData,
  dialect: SqlDialect,
): Suggestion[] {
  if (!analysis.enabled || analysis.target === 'none' || analysis.context === 'none') return [];

  const resolution = resolveQualifier(
    analysis.qualifier,
    analysis.relations,
    data,
    analysis.target,
  );

  if (resolution.kind === 'unknown') return [];

  if (resolution.kind === 'columns') {
    const suggestions = columnSuggestions(
      [{ table: resolution.table, qualifier: resolution.table.name }],
      data,
      dialect,
      false,
    );
    return dedupe(rank(suggestions, analysis.prefix)).slice(0, MAX_SUGGESTIONS);
  }

  if (resolution.kind === 'tables') {
    const suggestions = tableSuggestions(resolution.schema, data, dialect);
    return dedupe(rank(suggestions, analysis.prefix)).slice(0, MAX_SUGGESTIONS);
  }

  const keywords = keywordSuggestions(keywordsAt(analysis));
  const sources = scopeSources(analysis, data);
  // Only the positions that list columns pay for reading them.
  const columns = (): Suggestion[] =>
    columnSuggestions(sources, data, dialect, sources.length > 1);
  const aliases = aliasSuggestions(analysis, dialect);
  // `*` only belongs in a select list, never in an insert column list.
  const star =
    analysis.clause === 'SELECT' || analysis.clause === 'RETURNING' ? [STAR] : [];

  let suggestions: Suggestion[];

  switch (analysis.context) {
    case 'statement':
      suggestions = keywords;
      break;

    case 'table':
      suggestions = tableSuggestions(null, data, dialect);
      break;

    case 'relation':
    case 'keyword':
      suggestions = keywords;
      break;

    case 'select':
      suggestions = analysis.expectsOperand
        ? [...columns(), ...star, ...functionSuggestions(), ...aliases, ...keywords]
        : keywords;
      break;

    case 'condition':
      suggestions = analysis.expectsOperand
        ? [...columns(), ...aliases, ...functionSuggestions(), ...keywords]
        : keywords;
      break;

    case 'group':
    case 'order':
      suggestions = analysis.expectsOperand
        ? [...columns(), ...aliases, ...functionSuggestions()]
        : keywords;
      break;

    case 'set':
      suggestions = analysis.expectsOperand ? [...columns(), ...aliases] : keywords;
      break;

    case 'values':
      // A values row holds literals and calls, never a column of another table.
      suggestions = analysis.expectsOperand
        ? [...functionSuggestions(), ...keywords]
        : keywords;
      break;

    case 'type':
      suggestions = [...typeSuggestions(dialect), ...keywords];
      break;

    case 'object': {
      const gate = analysis.after === null ? undefined : OBJECT_KEYWORDS[analysis.after];
      if (gate === undefined) {
        suggestions = [];
        break;
      }
      const objects = objectSuggestions(analysis, data, dialect);
      suggestions = uniqueByLabel(gate.flatMap((kind) => objects[kind]));
      break;
    }

    default:
      suggestions = [];
  }

  return dedupe(rank(suggestions, analysis.prefix)).slice(0, MAX_SUGGESTIONS);
}
