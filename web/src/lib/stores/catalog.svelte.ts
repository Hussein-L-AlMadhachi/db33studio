/**
 * One schema-tree cache per connection, shared by the object tree and the
 * jump-to palette. Switching back to a connection reuses its cached tree
 * until a forced reload.
 */
import { errorMessage } from '../api/client';
import { fetchTree } from '../api/schema';
import type { SchemaInfo, SchemaTree, TableSummary } from '../api/types';

/** A tree entry flattened out of its schema, ready for a flat list. */
export interface CatalogTable extends TableSummary {
  schema: string;
}

export interface CatalogCounts {
  tables: number;
  views: number;
  enums: number;
}

interface CatalogState {
  tree: SchemaTree | null;
  loading: boolean;
  error: string | null;
  connectionId: number | null;
}

const cache = new Map<number, SchemaTree>();

const state = $state<CatalogState>({
  tree: null,
  loading: false,
  error: null,
  connectionId: null,
});

/** Guards against a slow response for an old connection overwriting a new one. */
let requestSequence = 0;

function applyTree(connectionId: number, tree: SchemaTree | null): void {
  state.connectionId = connectionId;
  state.tree = tree;
}

async function load(connectionId: number, force = false): Promise<void> {
  const cached = cache.get(connectionId);

  if (cached !== undefined && !force) {
    requestSequence += 1;
    applyTree(connectionId, cached);
    state.loading = false;
    state.error = null;
    return;
  }

  requestSequence += 1;
  const request = requestSequence;
  applyTree(connectionId, cached ?? null);
  state.loading = true;
  state.error = null;

  try {
    const tree = await fetchTree(connectionId);
    cache.set(connectionId, tree);
    if (request !== requestSequence) return;
    state.tree = tree;
  } catch (error) {
    if (request !== requestSequence) return;
    state.tree = cached ?? null;
    state.error = errorMessage(error);
  } finally {
    if (request === requestSequence) state.loading = false;
  }
}

/** Drops the visible tree but keeps the per-connection cache. */
function clear(): void {
  requestSequence += 1;
  state.tree = null;
  state.loading = false;
  state.error = null;
  state.connectionId = null;
}

/** Forgets one cached tree so the next load refetches it. */
function invalidate(connectionId: number): void {
  cache.delete(connectionId);
}

function flattenTables(tree: SchemaTree | null): CatalogTable[] {
  if (tree === null) return [];
  return tree.schemas.flatMap((schema) =>
    schema.tables.map((table) => ({ ...table, schema: schema.name })),
  );
}

function buildCounts(tree: SchemaTree | null): CatalogCounts {
  const counts: CatalogCounts = { tables: 0, views: 0, enums: 0 };
  if (tree === null) return counts;

  for (const schema of tree.schemas) {
    for (const table of schema.tables) {
      if (table.kind === 'view') counts.views += 1;
      else counts.tables += 1;
    }
    counts.enums += schema.enums.length;
  }
  return counts;
}

export const catalog = {
  get tree(): SchemaTree | null {
    return state.tree;
  },
  get loading(): boolean {
    return state.loading;
  },
  get error(): string | null {
    return state.error;
  },
  get connectionId(): number | null {
    return state.connectionId;
  },
  get schemas(): SchemaInfo[] {
    return state.tree?.schemas ?? [];
  },
  get tables(): CatalogTable[] {
    return flattenTables(state.tree);
  },
  get counts(): CatalogCounts {
    return buildCounts(state.tree);
  },
  get isEmpty(): boolean {
    return state.tree !== null && flattenTables(state.tree).length === 0;
  },
  load,
  clear,
  invalidate,
};
