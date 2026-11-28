/**
 * SQL highlighting with a per-dialect vocabulary.
 *
 * The tokenizer is a single global regex plus a loop. Anything between matches
 * is copied through escaped, so unknown text can never inject markup.
 */
import { escapeHtml, tokenSpan } from './shared';
import {
  BASE_KEYWORDS,
  DIALECT_KEYWORDS,
  DIALECT_TYPES,
  FUNCTIONS,
  type SqlDialect,
} from '../sql/vocabulary';

const COMMENT = String.raw`(?:--[^\n]*|/\*[\s\S]*?\*/)`;
const SINGLE_QUOTED = String.raw`(?:'(?:[^'\\]|\\[\s\S]|'')*')`;
const DOLLAR_QUOTED = String.raw`(?:\$(?<tag>[A-Za-z_][A-Za-z0-9_]*)?\$[\s\S]*?\$\k<tag>\$)`;
const DOUBLE_QUOTED_STRING = String.raw`(?:"(?:[^"\\]|\\[\s\S]|"")*")`;
const DOUBLE_QUOTED_IDENT = String.raw`(?:"(?:[^"]|"")*")`;
const BACKTICK_IDENT = '(?:`(?:[^`]|``)*`)';
const NUMBER = String.raw`(?:\b(?:0x[0-9A-Fa-f]+|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\b)`;
const WORD = String.raw`(?:[A-Za-z_][A-Za-z0-9_$]*)`;
const OPERATOR = String.raw`(?:::|:=|<>|!=|>=|<=|=>|->>|->|#>>|#>|@>|<@|\|\||&&|~~\*?|!~~\*?|[-+*/%=<>~!&|^?])`;
const VARIABLE = String.raw`(?:\$\d+|@[A-Za-z_][A-Za-z0-9_]*|:[A-Za-z_][A-Za-z0-9_]*)`;
const PUNCT = String.raw`(?:[(),.;\[\]{}:])`;

const patterns = new Map<SqlDialect, RegExp>();

function patternFor(dialect: SqlDialect): RegExp {
  const cached = patterns.get(dialect);
  if (cached !== undefined) return cached;

  const parts = [
    `(?<comment>${COMMENT})`,
    `(?<string>${SINGLE_QUOTED})`,
    dialect === 'postgres' ? `(?<dollar>${DOLLAR_QUOTED})` : null,
    dialect === 'mysql'
      ? `(?<dqstring>${DOUBLE_QUOTED_STRING})`
      : `(?<dqident>${DOUBLE_QUOTED_IDENT})`,
    `(?<backtick>${BACKTICK_IDENT})`,
    `(?<number>${NUMBER})`,
    `(?<word>${WORD})`,
    `(?<operator>${OPERATOR})`,
    `(?<variable>${VARIABLE})`,
    `(?<punct>${PUNCT})`,
  ].filter((part): part is string => part !== null);

  const pattern = new RegExp(parts.join('|'), 'g');
  patterns.set(dialect, pattern);
  return pattern;
}

function wordToken(source: string, dialect: SqlDialect): string {
  const upper = source.toUpperCase();
  if (BASE_KEYWORDS.has(upper) || DIALECT_KEYWORDS[dialect].has(upper)) {
    return tokenSpan('syntax-keyword', source);
  }
  if (DIALECT_TYPES[dialect].has(upper)) return tokenSpan('syntax-type', source);
  if (FUNCTIONS.has(upper)) return tokenSpan('syntax-function', source);
  return escapeHtml(source);
}

/** Highlight SQL for `dialect` and return escaped HTML. */
export function highlightSql(code: string, dialect: SqlDialect): string {
  const pattern = patternFor(dialect);
  pattern.lastIndex = 0;

  let html = '';
  let lastIndex = 0;

  for (let match = pattern.exec(code); match !== null; match = pattern.exec(code)) {
    html += escapeHtml(code.slice(lastIndex, match.index));

    const groups = match.groups ?? {};
    const source = match[0];

    if (groups.comment !== undefined) {
      html += tokenSpan('syntax-comment', source);
    } else if (
      groups.string !== undefined ||
      groups.dollar !== undefined ||
      groups.dqstring !== undefined
    ) {
      html += tokenSpan('syntax-string', source);
    } else if (groups.dqident !== undefined || groups.backtick !== undefined) {
      html += tokenSpan('syntax-ident', source);
    } else if (groups.number !== undefined) {
      html += tokenSpan('syntax-number', source);
    } else if (groups.word !== undefined) {
      html += wordToken(source, dialect);
    } else if (groups.operator !== undefined) {
      html += tokenSpan('syntax-operator', source);
    } else if (groups.variable !== undefined) {
      html += tokenSpan('syntax-variable', source);
    } else if (groups.punct !== undefined) {
      html += tokenSpan('syntax-punct', source);
    } else {
      html += escapeHtml(source);
    }

    lastIndex = match.index + source.length;
  }

  return html + escapeHtml(code.slice(lastIndex));
}
