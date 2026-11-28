/**
 * Lazy column cache for the editor's completion.
 *
 * Columns are far too many to ship with the schema tree, so each table is
 * fetched the first time a statement mentions it. Entries are keyed per
 * connection, which keeps them across connection switches, and a finished query
 * invalidates the connection's entries because the statement may have altered a
 * table.
 */
import { SvelteMap } from 'svelte/reactivity';
import { fetchTableStructure } from '../api/schema';
import type { TableStructure } from '../api/types';

export interface CachedColumn {
  name: string;
  data_type: string;
}

/** Index, constraint and foreign-key names, taken from the same structure call. */
export interface CachedNames {
  index: string[];
  constraint: string[];
  foreignkey: string[];
}

interface CachedTable {
  columns: CachedColumn[];
  names: CachedNames;
}

const NO_NAMES: CachedNames = { index: [], constraint: [], foreignkey: [] };

/** Bounds the session cache; identifiers are small, but a huge server is not. */
const MAX_ENTRIES = 2000;

/** Reactive: the popup updates when a table's columns arrive mid-typing. */
const cache = new SvelteMap<string, CachedTable>();
/** Keys with a request in flight, so the same table is never asked for twice. */
const pending = new Set<string>();

function keyOf(connectionId: number, schema: string | null, table: string): string {
  return `${connectionId}\u0000${schema ?? ''}\u0000${table}`;
}

/** Drops the oldest entries, which is good enough for a session cache. */
function trim(): void {
  while (cache.size > MAX_ENTRIES) {
    const oldest = cache.keys().next();
    if (oldest.done === true) return;
    cache.delete(oldest.value);
  }
}

function get(
  connectionId: number,
  schema: string | null,
  table: string,
): CachedColumn[] | null {
  return cache.get(keyOf(connectionId, schema, table))?.columns ?? null;
}

/** The same table's index, constraint and foreign-key names, when loaded. */
function names(
  connectionId: number,
  schema: string | null,
  table: string,
): CachedNames | null {
  return cache.get(keyOf(connectionId, schema, table))?.names ?? null;
}

/**
 * Splits the structure into the three name lists, dropping repeats.
 *
 * PostgreSQL gives a primary key's index the same name as its constraint, so
 * one name can legitimately appear in two lists; each list is de-duplicated on
 * its own and the popup drops the repeat when it merges them.
 */
function objectNames(structure: TableStructure): CachedNames {
  const unique = (candidates: string[]): string[] => {
    const seen = new Set<string>();
    const kept: string[] = [];
    for (const name of candidates) {
      const key = name.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      kept.push(name);
    }
    return kept;
  };

  return {
    index: unique(structure.indexes.map((entry) => entry.name)),
    constraint: unique(
      structure.constraints
        .filter((entry) => entry.kind !== 'FOREIGN KEY')
        .map((entry) => entry.name),
    ),
    foreignkey: unique([
      ...structure.constraints
        .filter((entry) => entry.kind === 'FOREIGN KEY')
        .map((entry) => entry.name),
      ...structure.foreign_keys.outgoing.map((entry) => entry.name),
      ...structure.foreign_keys.incoming.map((entry) => entry.name),
    ]),
  };
}

async function load(
  connectionId: number,
  schema: string | null,
  table: string,
): Promise<void> {
  const key = keyOf(connectionId, schema, table);
  if (cache.has(key) || pending.has(key)) return;

  pending.add(key);
  try {
    const structure = await fetchTableStructure(connectionId, schema, table);
    cache.set(key, {
      columns: structure.columns.map((column) => ({
        name: column.name,
        data_type: column.data_type,
      })),
      names: objectNames(structure),
    });
    trim();
  } catch {
    // An unreadable table simply stops being completed until the next query run
    // clears the entry; a failing request must never break typing.
    cache.set(key, { columns: [], names: NO_NAMES });
  } finally {
    pending.delete(key);
  }
}

/** Forgets every table of a connection, e.g. after a statement ran. */
function invalidate(connectionId: number): void {
  const prefix = `${connectionId}\u0000`;
  for (const key of [...cache.keys()]) {
    if (key.startsWith(prefix)) cache.delete(key);
  }
}

export const columns = {
  get,
  names,
  load,
  invalidate,
};
