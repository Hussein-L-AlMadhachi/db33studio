/**
 * Helpers shared by the table tab: the structure cache that survives tab
 * switches, FK reference parsing and literal quoting for "open referenced row".
 */

import type { TableStructure } from '../../api/types';

export interface StructureCacheEntry {
  structure: TableStructure;
  /** Refresh token the entry was fetched with; a newer token refetches. */
  token: number;
}

const structureCache = new Map<string, StructureCacheEntry>();

export function structureKey(
  connectionId: number,
  schema: string | null,
  table: string,
): string {
  return `${connectionId}:${schema ?? ''}:${table}`;
}

export function readStructureCache(key: string): StructureCacheEntry | undefined {
  return structureCache.get(key);
}

export function writeStructureCache(
  key: string,
  structure: TableStructure,
  token: number,
): void {
  structureCache.set(key, { structure, token });
}

export interface ReferenceTarget {
  schema: string | null;
  table: string;
  column: string;
}

/** The API sends "customers.id" or "public.customers.id". */
export function parseReference(
  references: string,
  fallbackSchema: string | null,
): ReferenceTarget | null {
  const parts = references
    .split('.')
    .map((part) => part.trim())
    .filter((part) => part.length > 0);

  if (parts.length === 2) {
    return { schema: fallbackSchema, table: parts[0], column: parts[1] };
  }
  if (parts.length >= 3) {
    return { schema: parts[0], table: parts[1], column: parts[2] };
  }
  return null;
}

/**
 * SQL literal for a row value. Strings are single quoted with quotes doubled,
 * numbers and booleans stay bare. Returns null when the value cannot be used
 * in a WHERE clause (NULL, objects, arrays).
 */
export function quoteLiteral(value: unknown): string | null {
  if (value === null || value === undefined) return null;
  if (typeof value === 'boolean') return value ? 'TRUE' : 'FALSE';
  if (typeof value === 'bigint') return value.toString();
  if (typeof value === 'number') {
    return Number.isFinite(value) ? String(value) : null;
  }
  if (typeof value === 'string') return `'${value.replace(/'/g, "''")}'`;
  return null;
}
