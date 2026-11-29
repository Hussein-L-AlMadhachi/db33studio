/**
 * Works out what the caret is asking for.
 *
 * The editor is a plain textarea, so everything comes from the raw text and the
 * caret offset: no syntax tree. The analysis answers three questions for the
 * completion list:
 *
 *   1. which word is being typed (`prefix`) and which range would be replaced,
 *   2. which tables the current statement mentions (`relations`),
 *   3. whether a table, a column or just a keyword is expected (`target`).
 *
 * String literals, comments and quoted identifiers are blanked out first, which
 * is what makes the scan safe: a quoted `FROM` or a semicolon inside a literal
 * never reaches the tokenizer. Quoted identifiers are therefore not completed,
 * a trade-off for not having to unescape them.
 */

export type CompletionTarget = 'table' | 'column' | 'keyword' | 'any' | 'none';

/** The verb that opens the statement under the caret. */
export type StatementKind =
  | 'select'
  | 'insert'
  | 'update'
  | 'delete'
  | 'create'
  | 'alter'
  | 'drop'
  | 'other';

/**
 * Where the caret sits inside the statement. Unlike `CompletionTarget` this is
 * a real grammar position: `relation` knows a table reference just ended, so
 * only clause keywords can follow, while `select` knows an expression is open.
 */
export type CompletionContext =
  | 'statement'
  | 'select'
  | 'table'
  | 'relation'
  | 'condition'
  | 'group'
  | 'order'
  | 'set'
  | 'values'
  | 'keyword'
  | 'object'
  | 'type'
  | 'none';

export interface Token {
  /** Text exactly as written. */
  value: string;
  /** Uppercased copy, for keyword comparisons. */
  upper: string;
  start: number;
  end: number;
  kind: 'word' | 'number' | 'punct';
}

export interface Relation {
  /** Schema, or null when the statement did not qualify the table. */
  schema: string | null;
  table: string;
  alias: string | null;
}

export interface Analysis {
  /** False inside a literal, a comment or a quoted identifier. */
  enabled: boolean;
  target: CompletionTarget;
  /** Text typed for the word under the caret. */
  prefix: string;
  /** Range replaced when a suggestion is accepted; may extend past the caret. */
  replaceStart: number;
  replaceEnd: number;
  /** Dotted path before the caret: `analytics.users.` gives two parts. */
  qualifier: string[];
  /** Tables the current statement reads from, with their aliases. */
  relations: Relation[];
  /** True when the caret is on the first word of a statement. */
  atStart: boolean;
  /** The keyword right before the word being typed, e.g. `CREATE` or `GROUP`. */
  after: string | null;
  /** Grammar position of the caret, which decides the allowed keywords. */
  context: CompletionContext;
  /** Clause keyword that governs the position, e.g. `WHERE`, `ON` or `ORDER`. */
  clause: string | null;
  /** True when the next token has to start an operand: a name, literal or call. */
  expectsOperand: boolean;
  /** The verb that opens the statement under the caret. */
  statement: StatementKind;
}

/** A literal, comment or quoted identifier, with its opening and closing index. */
export interface BlankRegion {
  start: number;
  /** Index just past the closing delimiter, or the text length when unclosed. */
  end: number;
  /** True when the writer has not closed it yet. */
  unclosed: boolean;
}

export interface MaskedCode {
  /** Same text, with every region replaced by spaces (newlines kept). */
  code: string;
  regions: BlankRegion[];
}

const IDENTIFIER_CHAR = /[A-Za-z0-9_$]/;
const TOKEN_RE =
  /[A-Za-z_$][A-Za-z0-9_$]*|\d+(?:\.\d+)?|<=|>=|<>|!=|\|\||[(),.;=<>+\-*/%]/g;

/** Keyword after which a table name is expected. */
const TABLE_STARTERS: ReadonlySet<string> = new Set([
  'FROM',
  'JOIN',
  'UPDATE',
  'INTO',
  'TABLE',
]);

/** A token that ends a FROM list, so a comma after it starts something else. */
const FROM_LIST_END: ReadonlySet<string> = new Set([
  'WHERE',
  'GROUP',
  'ORDER',
  'HAVING',
  'LIMIT',
  'OFFSET',
  'UNION',
  'EXCEPT',
  'INTERSECT',
  'ON',
  'USING',
  'SET',
  'VALUES',
  'RETURNING',
  'WINDOW',
  'FOR',
  'LOCK',
  'JOIN',
  'INNER',
  'LEFT',
  'RIGHT',
  'FULL',
  'CROSS',
  'NATURAL',
]);

const ALIAS_STOP: ReadonlySet<string> = new Set([...FROM_LIST_END, 'AS']);

/** Words that appear between a table starter and the table name. */
const REF_MODIFIERS: ReadonlySet<string> = new Set([
  'ONLY',
  'IF',
  'NOT',
  'EXISTS',
  'TEMP',
  'TEMPORARY',
  'UNLOGGED',
  'CONCURRENTLY',
  'FOREIGN',
  'MATERIALIZED',
  'REPLACE',
  'OR',
]);

/** How the word before the caret shapes the list. */
const CLAUSE_TARGETS: Record<string, CompletionTarget> = {
  SELECT: 'column',
  FROM: 'table',
  JOIN: 'table',
  INTO: 'table',
  UPDATE: 'table',
  TABLE: 'table',
  TRUNCATE: 'table',
  REFERENCES: 'table',
  WHERE: 'column',
  ON: 'column',
  AND: 'column',
  OR: 'column',
  BY: 'column',
  HAVING: 'column',
  SET: 'column',
  VALUES: 'column',
  USING: 'column',
  RETURNING: 'column',
  WHEN: 'column',
  THEN: 'column',
  ELSE: 'column',
  DISTINCT: 'column',
  LIKE: 'column',
  ILIKE: 'column',
  IN: 'column',
  IS: 'column',
  NOT: 'column',
  BETWEEN: 'column',
  CASE: 'column',
  ALL: 'column',
  ANY: 'column',
  SOME: 'column',
  GROUP: 'keyword',
  ORDER: 'keyword',
  UNION: 'keyword',
  EXCEPT: 'keyword',
  INTERSECT: 'keyword',
  CREATE: 'keyword',
  ALTER: 'keyword',
  DROP: 'keyword',
  INSERT: 'keyword',
  DELETE: 'keyword',
  LEFT: 'keyword',
  RIGHT: 'keyword',
  INNER: 'keyword',
  OUTER: 'keyword',
  FULL: 'keyword',
  CROSS: 'keyword',
  NATURAL: 'keyword',
  AS: 'none',
  LIMIT: 'none',
  OFFSET: 'none',
  FETCH: 'none',
  WITH: 'none',
  PRAGMA: 'none',
};

/** Clause keyword that opens a position, and the context it opens. */
const CLAUSE_CONTEXT: Record<string, CompletionContext> = {
  SELECT: 'select',
  RETURNING: 'select',
  FROM: 'table',
  JOIN: 'table',
  INTO: 'table',
  UPDATE: 'table',
  TRUNCATE: 'table',
  REFERENCES: 'table',
  TABLE: 'table',
  WHERE: 'condition',
  ON: 'condition',
  USING: 'condition',
  HAVING: 'condition',
  SET: 'set',
  VALUES: 'values',
  GROUP: 'group',
  ORDER: 'order',
  CREATE: 'keyword',
  ALTER: 'keyword',
  DROP: 'keyword',
  INSERT: 'keyword',
  DELETE: 'keyword',
  LEFT: 'keyword',
  RIGHT: 'keyword',
  FULL: 'keyword',
  INNER: 'keyword',
  OUTER: 'keyword',
  CROSS: 'keyword',
  NATURAL: 'keyword',
  UNION: 'keyword',
  EXCEPT: 'keyword',
  INTERSECT: 'keyword',
  EXPLAIN: 'keyword',
  CONSTRAINT: 'object',
  INDEX: 'object',
  AS: 'none',
  LIMIT: 'none',
  OFFSET: 'none',
  FETCH: 'none',
  WITH: 'none',
  PRAGMA: 'none',
};

/** Words that live inside an expression and never change the enclosing clause. */
const EXPRESSION_WORDS: ReadonlySet<string> = new Set([
  'AND',
  'OR',
  'NOT',
  'IS',
  'IN',
  'LIKE',
  'ILIKE',
  'BETWEEN',
  'ESCAPE',
  'EXISTS',
  'CASE',
  'WHEN',
  'THEN',
  'ELSE',
  'END',
  'ANY',
  'SOME',
  'ALL',
  'NULL',
  'TRUE',
  'FALSE',
  'BY',
  'DISTINCT',
  'ASC',
  'DESC',
  'NULLS',
  'FIRST',
  'LAST',
  'OVER',
  'PARTITION',
  'CURRENT_DATE',
  'CURRENT_TIME',
  'CURRENT_TIMESTAMP',
]);

const STATEMENT_VERBS: Record<string, StatementKind> = {
  SELECT: 'select',
  INSERT: 'insert',
  UPDATE: 'update',
  DELETE: 'delete',
  CREATE: 'create',
  ALTER: 'alter',
  DROP: 'drop',
};

/** Keywords after which the next token starts an operand. */
const OPEN_KEYWORDS: ReadonlySet<string> = new Set([
  'SELECT',
  'RETURNING',
  'WHERE',
  'ON',
  'HAVING',
  'AND',
  'OR',
  'NOT',
  'IS',
  'IN',
  'LIKE',
  'ILIKE',
  'BETWEEN',
  'CASE',
  'WHEN',
  'THEN',
  'ELSE',
  'SET',
  'VALUES',
  'BY',
  'USING',
  'EXISTS',
  'ANY',
  'SOME',
  'ALL',
  'DISTINCT',
  'JOIN',
  'FROM',
  'INTO',
  'UPDATE',
  'TABLE',
  'TRUNCATE',
  'REFERENCES',
  'CREATE',
  'ALTER',
  'DROP',
  'INSERT',
  'DELETE',
  'LEFT',
  'RIGHT',
  'INNER',
  'OUTER',
  'FULL',
  'CROSS',
  'NATURAL',
  'UNION',
  'EXCEPT',
  'INTERSECT',
  'EXPLAIN',
  'AS',
  'TYPE',
  'COLUMN',
  'CONSTRAINT',
  'INDEX',
  'LIMIT',
  'OFFSET',
  'WITH',
  'PRAGMA',
  'PRIMARY',
]);

/** Replaces comments, literals and quoted identifiers with spaces. */
export function maskNonCode(text: string): MaskedCode {
  const out = text.split('');
  const regions: BlankRegion[] = [];

  const blank = (from: number, to: number): void => {
    for (let index = from; index < to; index += 1) {
      if (out[index] !== '\n') out[index] = ' ';
    }
  };

  let index = 0;
  while (index < text.length) {
    const char = text[index];
    const next = text[index + 1];

    if (char === '-' && next === '-') {
      const stop = text.indexOf('\n', index);
      const end = stop === -1 ? text.length : stop;
      blank(index, end);
      regions.push({ start: index, end, unclosed: stop === -1 });
      index = end;
      continue;
    }

    if (char === '/' && next === '*') {
      const stop = text.indexOf('*/', index + 2);
      const end = stop === -1 ? text.length : stop + 2;
      blank(index, end);
      regions.push({ start: index, end, unclosed: stop === -1 });
      index = end;
      continue;
    }

    if (char === "'" || char === '"' || char === '`') {
      const end = closingQuote(text, index, char);
      blank(index, end);
      regions.push({ start: index, end, unclosed: text[end - 1] !== char || end === index + 1 });
      index = end;
      continue;
    }

    index += 1;
  }

  return { code: out.join(''), regions };
}

/** Index just past the closing quote, or the end of the text when unclosed. */
function closingQuote(text: string, open: number, quote: string): number {
  let index = open + 1;
  while (index < text.length) {
    if (text[index] === '\\') {
      index += 2;
      continue;
    }
    if (text[index] === quote) {
      // A doubled quote is an escaped one and keeps the literal open.
      if (text[index + 1] === quote) {
        index += 2;
        continue;
      }
      return index + 1;
    }
    index += 1;
  }
  return text.length;
}

/** True when `index` sits inside one of the blanked regions. */
export function insideBlankRegion(regions: BlankRegion[], index: number): boolean {
  return regions.some((region) =>
    index > region.start && (region.unclosed ? index <= region.end : index < region.end),
  );
}

export function tokenize(code: string): Token[] {
  TOKEN_RE.lastIndex = 0;
  const tokens: Token[] = [];

  for (let match = TOKEN_RE.exec(code); match !== null; match = TOKEN_RE.exec(code)) {
    const value = match[0];
    const first = value[0] ?? '';
    const kind: Token['kind'] =
      first >= '0' && first <= '9' ? 'number' : isIdentifierChar(first) ? 'word' : 'punct';

    tokens.push({
      value,
      upper: kind === 'word' ? value.toUpperCase() : value,
      start: match.index,
      end: match.index + value.length,
      kind,
    });
  }

  return tokens;
}

/**
 * Start and end of the statement that holds `caret`.
 *
 * A semicolon ends a statement, and so does a blank line: ad-hoc scripts often
 * skip the semicolons, and completing the second `SELECT` with the columns of
 * the first one is worse than treating it as its own statement.
 */
function statementBounds(masked: string, caret: number): { start: number; end: number } {
  const before = masked.slice(0, caret);
  const semicolon = masked.lastIndexOf(';', Math.max(caret - 1, 0));

  let blankLine = -1;
  for (const match of before.matchAll(/\n[ \t]*\n/g)) {
    blankLine = (match.index ?? 0) + match[0].length;
  }

  const next = masked.indexOf(';', caret);
  return {
    start: Math.max(semicolon + 1, blankLine),
    end: next === -1 ? masked.length : next,
  };
}

interface WordAtCaret {
  prefix: string;
  start: number;
  end: number;
  qualifier: string[];
  /** Index where the qualifier path starts; defaults to `start`. */
  qualifierStart: number;
}

function wordAtCaret(text: string, caret: number): WordAtCaret {
  let start = caret;
  while (start > 0 && isIdentifierChar(text[start - 1] ?? '')) start -= 1;

  let end = caret;
  while (end < text.length && isIdentifierChar(text[end] ?? '')) end += 1;

  const qualifier: string[] = [];
  let qualifierStart = start;
  let cursor = start;
  while (cursor > 0 && text[cursor - 1] === '.') {
    let segmentEnd = cursor - 1;
    let segmentStart = segmentEnd;
    while (segmentStart > 0 && isIdentifierChar(text[segmentStart - 1] ?? '')) {
      segmentStart -= 1;
    }
    if (segmentStart === segmentEnd) break;
    qualifier.unshift(text.slice(segmentStart, segmentEnd));
    qualifierStart = segmentStart;
    cursor = segmentStart;
  }

  return { prefix: text.slice(start, caret), start, end, qualifier, qualifierStart };
}

function skipRefModifiers(tokens: Token[], index: number): number {
  let cursor = index;
  while (cursor < tokens.length) {
    const token = tokens[cursor];
    if (token === undefined || token.kind !== 'word') break;
    if (!REF_MODIFIERS.has(token.upper)) break;
    cursor += 1;
  }
  return cursor;
}

/** Reads `schema.table AS alias` starting at `index`; null for a subquery. */
function readRelation(
  tokens: Token[],
  index: number,
): { relation: Relation; next: number } | null {
  const start = skipRefModifiers(tokens, index);
  const first = tokens[start];
  if (first === undefined || first.kind !== 'word') return null;

  let name = first.value;
  let schema: string | null = null;
  let next = start + 1;

  const dot = tokens[next];
  const second = tokens[next + 1];
  if (dot !== undefined && dot.value === '.' && second !== undefined && second.kind === 'word') {
    schema = name;
    name = second.value;
    next += 2;
  }

  let alias: string | null = null;
  const afterTable = tokens[next];
  if (afterTable !== undefined && afterTable.upper === 'AS') {
    const aliasToken = tokens[next + 1];
    if (
      aliasToken !== undefined &&
      aliasToken.kind === 'word' &&
      !ALIAS_STOP.has(aliasToken.upper)
    ) {
      alias = aliasToken.value;
      next += 2;
    } else {
      next += 1;
    }
  } else if (
    afterTable !== undefined &&
    afterTable.kind === 'word' &&
    !ALIAS_STOP.has(afterTable.upper)
  ) {
    alias = afterTable.value;
    next += 1;
  }

  return { relation: { schema, table: name, alias }, next };
}

/** Every table the statement reads from or writes to, without duplicates. */
export function parseRelations(tokens: Token[]): Relation[] {
  const relations: Relation[] = [];
  let inFromList = false;

  for (let index = 0; index < tokens.length; index += 1) {
    const token = tokens[index];
    if (token === undefined) continue;

    if (token.kind === 'word' && TABLE_STARTERS.has(token.upper)) {
      const read = readRelation(tokens, index + 1);
      inFromList = token.upper === 'FROM' && read !== null;
      if (read === null) continue;
      relations.push(read.relation);
      index = read.next - 1;
      continue;
    }

    if (inFromList && token.kind === 'punct' && token.value === ',') {
      const read = readRelation(tokens, index + 1);
      inFromList = read !== null;
      if (read === null) continue;
      relations.push(read.relation);
      index = read.next - 1;
      continue;
    }

    if (token.kind === 'word' && FROM_LIST_END.has(token.upper)) inFromList = false;
  }

  const seen = new Set<string>();
  return relations.filter((relation) => {
    const key = `${relation.schema ?? ''}.${relation.table}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** What kind of name follows the tokens that end right before the caret word. */
function targetOf(tokens: Token[]): CompletionTarget {
  let sawComma = false;

  for (let index = tokens.length - 1; index >= 0; index -= 1) {
    const token = tokens[index];
    if (token === undefined) break;

    if (token.kind === 'punct') {
      if (token.value === ',') {
        sawComma = true;
        continue;
      }
      // `count(` and `INSERT INTO t (` both want a column; `FROM (` wants a table.
      if (token.value === '(') {
        const previous = tokens[index - 1];
        return previous !== undefined && previous.kind === 'word' && TABLE_STARTERS.has(previous.upper)
          ? 'table'
          : 'column';
      }
      return 'any';
    }

    if (token.kind === 'number') return 'any';

    const mapped = CLAUSE_TARGETS[token.upper];
    if (mapped !== undefined) return mapped;
    // Keep walking back over the earlier items of `SELECT a, b, |`.
    if (!sawComma) return 'any';
  }

  return 'any';
}

/** The verb that opens the statement the tokens belong to. */
function statementKind(tokens: Token[]): StatementKind {
  let depth = 0;
  for (const token of tokens) {
    if (token.kind === 'punct') {
      if (token.value === '(') depth += 1;
      else if (token.value === ')') depth = Math.max(depth - 1, 0);
      continue;
    }
    // CTEs and EXPLAIN put their own words in front of the real verb, and the
    // verb of a subquery does not speak for the statement.
    if (depth > 0 || token.kind !== 'word') continue;
    const kind = STATEMENT_VERBS[token.upper];
    if (kind !== undefined) return kind;
  }
  return 'other';
}

/** True when the token after the caret has to begin a fresh operand. */
function expectsOperandOf(tokens: Token[]): boolean {
  const last = tokens[tokens.length - 1];
  if (last === undefined) return true;
  if (last.kind === 'number') return false;
  if (last.kind === 'word') return OPEN_KEYWORDS.has(last.upper);
  if (last.value === ')' || last.value === ';') return false;

  if (last.value === '*') {
    // `SELECT * |` ends the select list, `price * |` starts an operand.
    const previous = tokens[tokens.length - 2];
    const wildcard =
      previous === undefined ||
      (previous.kind === 'punct' && (previous.value === ',' || previous.value === '(')) ||
      (previous.kind === 'word' &&
        (previous.upper === 'SELECT' ||
          previous.upper === 'DISTINCT' ||
          previous.upper === 'ALL'));
    return !wildcard;
  }

  // Every other operator, `,` and `(` opens an operand.
  return true;
}

function refineContext(base: CompletionContext, words: number): CompletionContext {
  // A table name that has already been read is no longer a table position.
  if (base === 'table') return words === 0 ? 'table' : 'relation';
  return base;
}

interface Position {
  context: CompletionContext;
  clause: string | null;
}

/** What sits inside an open parenthesis, judged by the word in front of it. */
function parenPosition(
  previous: Token | undefined,
  kind: StatementKind,
  words: number,
): Position {
  if (previous === undefined) return { context: 'statement', clause: null };

  if (previous.kind === 'word') {
    const upper = previous.upper;
    // `FROM (`, `JOIN (` and `EXISTS (` open a nested statement.
    if (TABLE_STARTERS.has(upper) || upper === 'EXISTS') {
      return { context: 'statement', clause: null };
    }
    const base = CLAUSE_CONTEXT[upper];
    if (base !== undefined) {
      const context = base === 'table' ? 'select' : base;
      return { context, clause: upper };
    }
  }

  // `CREATE TABLE t (id |` and `ADD COLUMN x |` want a type next.
  if (kind === 'create' || kind === 'alter') {
    return { context: words > 0 ? 'type' : 'none', clause: 'TABLE' };
  }

  return { context: 'select', clause: null };
}

/**
 * Walks back to the clause that governs the caret.
 *
 * Words that only live inside an expression (`AND`, `BY`, `NULL`...) are
 * skipped, so `WHERE a = 1 AND |` still knows it is a `WHERE`. A clause keyword
 * followed by a name (`FROM users`) reports `relation`, not `table`.
 */
function positionOf(tokens: Token[], kind: StatementKind): Position {
  let depth = 0;
  let words = 0;

  for (let index = tokens.length - 1; index >= 0; index -= 1) {
    const token = tokens[index];
    if (token === undefined) break;

    if (token.kind === 'punct') {
      if (token.value === ')') {
        depth += 1;
        continue;
      }
      if (token.value === '(') {
        if (depth > 0) {
          depth -= 1;
          continue;
        }
        return parenPosition(tokens[index - 1], kind, words);
      }
      continue;
    }

    // Anything inside a closed parenthesis says nothing about the position.
    if (depth > 0) continue;

    if (token.kind === 'number') {
      words += 1;
      continue;
    }

    if (EXPRESSION_WORDS.has(token.upper)) {
      words += 1;
      continue;
    }

    if (token.upper === 'COLUMN' || token.upper === 'TYPE') {
      const context: CompletionContext =
        token.upper === 'TYPE' || words > 0 ? 'type' : 'none';
      return { context, clause: token.upper };
    }

    // `x AS |` names an alias, but `FROM users AS u |` is still `relation`.
    if (token.upper === 'AS') {
      if (words === 0) return { context: 'none', clause: 'AS' };
      words += 1;
      continue;
    }

    const base = CLAUSE_CONTEXT[token.upper];
    if (base === undefined) {
      words += 1;
      continue;
    }

    return { context: refineContext(base, words), clause: token.upper };
  }

  return { context: 'statement', clause: null };
}

export function analyze(text: string, caret: number): Analysis {
  const index = Math.max(0, Math.min(caret, text.length));
  const { code: masked, regions } = maskNonCode(text);
  const word = wordAtCaret(masked, index);

  if (insideBlankRegion(regions, index)) {
    return {
      enabled: false,
      target: 'none',
      prefix: word.prefix,
      replaceStart: word.start,
      replaceEnd: word.end,
      qualifier: word.qualifier,
      relations: [],
      atStart: false,
      after: null,
      context: 'none',
      clause: null,
      expectsOperand: false,
      statement: 'other',
    };
  }

  const bounds = statementBounds(masked, index);
  const tokens = tokenize(masked.slice(bounds.start, bounds.end));
  // Tokens of the dotted path are not part of the clause that shapes the list:
  // `FROM analytics.` must still look like a table position.
  const before = tokens.filter((token) => token.start + bounds.start < word.qualifierStart);
  const last = before[before.length - 1];
  const kind = statementKind(tokens);
  const position = positionOf(before, kind);

  return {
    enabled: true,
    target: targetOf(before),
    prefix: word.prefix,
    replaceStart: word.start,
    replaceEnd: word.end,
    qualifier: word.qualifier,
    relations: parseRelations(tokens),
    atStart: before.length === 0,
    after: last !== undefined && last.kind === 'word' ? last.upper : null,
    context: position.context,
    clause: position.clause,
    expectsOperand: expectsOperandOf(before),
    statement: kind,
  };
}

/** True when `char` can be part of an unquoted SQL identifier. */
export function isIdentifierChar(char: string): boolean {
  return char.length === 1 && IDENTIFIER_CHAR.test(char);
}
