/**
 * Pure formatting helpers shared by every screen. No DOM access except
 * downloadText, which is guarded so the module stays testable in node.
 */

import type { Connection, Engine, Row, RedisKeySummary } from './api/types';

export type ValueKind = 'null' | 'text' | 'number' | 'bool' | 'json';

export interface DisplayValue {
  text: string;
  kind: ValueKind;
}

export type TypeCategory =
  | 'number'
  | 'bool'
  | 'date'
  | 'json'
  | 'binary'
  | 'text'
  | 'other';

const PLACEHOLDER = '\u2014';

const numberFormat = new Intl.NumberFormat('en-US');

export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return PLACEHOLDER;
  }
  return numberFormat.format(value);
}

const BYTE_UNITS = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined || !Number.isFinite(bytes)) {
    return PLACEHOLDER;
  }
  const sign = bytes < 0 ? '-' : '';
  let value = Math.abs(bytes);
  let unit = 0;
  while (value >= 1024 && unit < BYTE_UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  const rounded = unit === 0 ? Math.round(value) : Math.round(value * 10) / 10;
  return `${sign}${rounded} ${BYTE_UNITS[unit]}`;
}

function trimNumber(value: number, digits: number): string {
  return String(Number(value.toFixed(digits)));
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || !Number.isFinite(ms)) return PLACEHOLDER;
  if (ms < 0) return '0 ms';
  if (ms < 1) return '<1 ms';
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60_000) return `${trimNumber(ms / 1000, 2)} s`;
  const minutes = Math.floor(ms / 60_000);
  const seconds = Math.round((ms % 60_000) / 1000);
  return `${minutes}m ${seconds}s`;
}

/** `ttl_ms` semantics: null or negative means the key never expires. */
export function formatTtl(ttlMs: number | null | undefined): string {
  if (ttlMs === null || ttlMs === undefined || ttlMs < 0) return 'no expiry';
  if (ttlMs < 1000) return `${Math.round(ttlMs)} ms`;
  const totalSeconds = Math.round(ttlMs / 1000);
  if (totalSeconds < 60) return `${totalSeconds}s`;
  const minutes = Math.floor(totalSeconds / 60);
  if (minutes < 60) return `${minutes}m ${totalSeconds % 60}s`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ${minutes % 60}m`;
  const days = Math.floor(hours / 24);
  return `${days}d ${hours % 24}h`;
}

function parseTimestamp(iso: string): number {
  const hasZone = /(z|[+-]\d\d:?\d\d)$/i.test(iso);
  const normalized = hasZone ? iso : `${iso.replace(' ', 'T')}Z`;
  return Date.parse(normalized);
}

export function formatRelativeTime(iso: string | null | undefined): string {
  if (!iso) return 'never';
  const timestamp = parseTimestamp(iso);
  if (Number.isNaN(timestamp)) return iso;

  const seconds = Math.round((Date.now() - timestamp) / 1000);
  if (seconds < 45) return 'just now';
  if (seconds < 3600) return `${Math.round(seconds / 60)}m ago`;
  if (seconds < 86_400) return `${Math.round(seconds / 3600)}h ago`;
  if (seconds < 604_800) return `${Math.round(seconds / 86_400)}d ago`;
  return new Date(timestamp).toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

const ENGINE_CODES: Record<Engine, string> = {
  postgres: 'PG',
  mysql: 'MY',
  sqlite: 'SL',
  redis: 'RD',
};

const ENGINE_LABELS: Record<Engine, string> = {
  postgres: 'PostgreSQL',
  mysql: 'MySQL',
  sqlite: 'SQLite',
  redis: 'Redis',
};

/** Two letter engine badge shown in the connection rail. */
export function engineCode(engine: Engine): string {
  return ENGINE_CODES[engine];
}

export function engineLabel(engine: Engine): string {
  return ENGINE_LABELS[engine];
}

/** `/home/sam/app.db` reads better as `~/app.db` in a tight chip. */
export function compactPath(path: string): string {
  const match = /^(?:\/home\/[^/]+|\/Users\/[^/]+)\/(.+)$/.exec(path);
  return match ? `~/${match[1]}` : path;
}

/**
 * One-line engine + address for the title-bar chip, e.g.
 * `postgres · localhost:5432/shop_dev`, `sqlite · ~/app.db`,
 * `redis · localhost:6379 · db0`.
 */
export function connectionAddress(connection: Connection): string {
  if (connection.engine === 'sqlite') {
    return connection.file_path
      ? `sqlite · ${compactPath(connection.file_path)}`
      : 'sqlite';
  }

  const host = connection.host ?? 'localhost';
  const port = connection.port === null ? '' : `:${connection.port}`;
  const server = `${host}${port}`;

  if (connection.engine === 'redis') {
    return `redis · ${server} · db${connection.database ?? '0'}`;
  }

  const database = connection.database ? `/${connection.database}` : '';
  return `${connection.engine} · ${server}${database}`;
}

export function prettyJson(value: unknown): string {
  try {
    const text = JSON.stringify(value, null, 2);
    return text === undefined ? String(value) : text;
  } catch {
    return String(value);
  }
}

export function displayValue(value: unknown): DisplayValue {
  if (value === null || value === undefined) return { text: 'NULL', kind: 'null' };
  if (typeof value === 'boolean') return { text: value ? 'true' : 'false', kind: 'bool' };
  if (typeof value === 'number') return { text: String(value), kind: 'number' };
  if (typeof value === 'bigint') return { text: value.toString(), kind: 'number' };
  if (typeof value === 'string') return { text: value, kind: 'text' };
  if (value instanceof Date) return { text: value.toISOString(), kind: 'text' };
  return { text: prettyJson(value), kind: 'json' };
}

const TYPE_PATTERNS: Array<[RegExp, TypeCategory]> = [
  [/^(json|jsonb)$/, 'json'],
  [/^(bytea|blob|binary|varbinary|longblob|mediumblob|tinyblob)$/, 'binary'],
  [/^(bool|boolean|bit)$/, 'bool'],
  [
    /^(date|time|timetz|timestamp|timestamptz|datetime|interval|year)\b/,
    'date',
  ],
  [
    /^(unsigned\s+)?(tinyint|smallint|mediumint|int|integer|bigint|int2|int4|int8|serial|bigserial|smallserial|numeric|decimal|dec|real|double|float|float4|float8|money)\b/,
    'number',
  ],
  [
    /^(char|character|varchar|nvarchar|bpchar|text|citext|uuid|enum|clob|name|tinytext|mediumtext|longtext)\b/,
    'text',
  ],
];

export function typeCategory(dataType: string): TypeCategory {
  const normalized = dataType.trim().toLowerCase().replace(/\(.*$/, '');
  for (const [pattern, category] of TYPE_PATTERNS) {
    if (pattern.test(normalized)) return category;
  }
  return 'other';
}

function csvCell(value: unknown): string {
  if (value === null || value === undefined) return '';
  let text: string;
  if (typeof value === 'string') {
    text = value;
  } else if (
    typeof value === 'number' ||
    typeof value === 'boolean' ||
    typeof value === 'bigint'
  ) {
    text = String(value);
  } else {
    text = prettyJson(value);
  }
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function rowsToCsv(columns: string[], rows: Row[]): string {
  const lines = [columns.map(csvCell).join(',')];
  for (const row of rows) {
    lines.push(columns.map((column) => csvCell(row[column])).join(','));
  }
  return lines.join('\r\n');
}

export function downloadText(
  filename: string,
  text: string,
  mime = 'text/plain;charset=utf-8',
): void {
  if (typeof document === 'undefined') return;
  const blob = new Blob([text], { type: mime });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.style.display = 'none';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export interface RedisKeyGroup {
  prefix: string;
  keys: RedisKeySummary[];
}

const MISC_PREFIX = 'misc';

function prefixOf(key: string): string {
  const index = key.indexOf(':');
  if (index <= 0) return MISC_PREFIX;
  return key.slice(0, index);
}

export function groupRedisKeys(keys: RedisKeySummary[]): RedisKeyGroup[] {
  const groups = new Map<string, RedisKeySummary[]>();
  for (const entry of keys) {
    const prefix = prefixOf(entry.key);
    const bucket = groups.get(prefix);
    if (bucket) {
      bucket.push(entry);
    } else {
      groups.set(prefix, [entry]);
    }
  }
  return [...groups.entries()].map(([prefix, groupKeys]) => ({
    prefix,
    keys: groupKeys,
  }));
}

/** "user:42" shown inside its "user" group is just "42". */
export function redisKeyLabel(key: RedisKeySummary | string): string {
  const name = typeof key === 'string' ? key : key.key;
  const index = name.indexOf(':');
  return index >= 0 && index < name.length - 1 ? name.slice(index + 1) : name;
}
