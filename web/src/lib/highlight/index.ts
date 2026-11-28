/**
 * Syntax highlighting for the query editor.
 *
 * The editor is a transparent textarea on top of a highlighted <pre> layer, so
 * the highlighter only has to turn source text into escaped HTML with spans.
 * It is intentionally small: regex tokenisation is enough for the editor, and
 * avoids pulling a full editor framework into the bundle.
 */
import { highlightRedis } from './redis';
import { highlightSql } from './sql';

/** Mirrors the backend engine names, so a connection maps straight to one. */
export type Dialect = 'postgres' | 'mysql' | 'sqlite' | 'redis';

const DIALECT_LABELS: Record<Dialect, string> = {
  postgres: 'PostgreSQL',
  mysql: 'MySQL',
  sqlite: 'SQLite',
  redis: 'Redis',
};

export function dialectLabel(dialect: Dialect): string {
  return DIALECT_LABELS[dialect];
}

/** Highlight `code` for one dialect and return escaped HTML. */
export function highlight(code: string, dialect: Dialect): string {
  return dialect === 'redis' ? highlightRedis(code) : highlightSql(code, dialect);
}

export { highlightRedis, highlightSql };
