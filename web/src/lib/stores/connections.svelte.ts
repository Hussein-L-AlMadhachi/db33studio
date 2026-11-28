import * as api from '../api/connections';
import { errorMessage } from '../api/client';
import type { Connection, ConnectionInput, TestResult } from '../api/types';
import { workspace } from './workspace.svelte';

const ACTIVE_KEY = 'db33studio-active';

const state = $state<{
  list: Connection[];
  loading: boolean;
  error: string | null;
  activeId: number | null;
}>({
  list: [],
  loading: false,
  error: null,
  activeId: null,
});

function readStoredActive(): number | null {
  try {
    const raw = window.localStorage.getItem(ACTIVE_KEY);
    if (!raw) return null;
    const parsed = Number.parseInt(raw, 10);
    return Number.isFinite(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

function writeStoredActive(id: number | null): void {
  try {
    if (id === null) window.localStorage.removeItem(ACTIVE_KEY);
    else window.localStorage.setItem(ACTIVE_KEY, String(id));
  } catch {
    // Storage is optional; the in-memory id still drives the UI.
  }
}

/** Applies an active id, persisting it and closing tabs of the old connection. */
function applyActive(id: number | null): void {
  if (state.activeId === id) return;
  state.activeId = id;
  writeStoredActive(id);
  workspace.resetForConnection();
}

/** Keeps activeId pointing at a connection that still exists. */
function resolveActive(useStored: boolean): void {
  if (state.list.length === 0) {
    if (state.activeId !== null) applyActive(null);
    return;
  }
  const candidate = useStored ? readStoredActive() : state.activeId;
  const found = state.list.find((connection) => connection.id === candidate);
  applyActive(found ? found.id : state.list[0].id);
}

async function refresh(): Promise<void> {
  state.list = await api.listConnections();
  resolveActive(false);
}

async function load(): Promise<void> {
  state.loading = true;
  state.error = null;
  try {
    state.list = await api.listConnections();
    resolveActive(true);
  } catch (error) {
    state.error = errorMessage(error);
  } finally {
    state.loading = false;
  }
}

async function create(input: ConnectionInput): Promise<Connection> {
  const connection = await api.createConnection(input);
  await refresh();
  return connection;
}

async function update(id: number, patch: Partial<ConnectionInput>): Promise<Connection> {
  const connection = await api.updateConnection(id, patch);
  await refresh();
  return connection;
}

async function remove(id: number): Promise<void> {
  await api.deleteConnection(id);
  await refresh();
}

async function test(input: ConnectionInput): Promise<TestResult> {
  try {
    return await api.testConnection(input);
  } catch (error) {
    return { ok: false, message: errorMessage(error), version: null, latency_ms: 0 };
  }
}

async function testSaved(id: number): Promise<TestResult> {
  try {
    return await api.testSavedConnection(id);
  } catch (error) {
    return { ok: false, message: errorMessage(error), version: null, latency_ms: 0 };
  }
}

async function touch(id: number): Promise<void> {
  try {
    await api.touchConnection(id);
    await refresh();
  } catch (error) {
    state.error = errorMessage(error);
  }
}

function setActive(id: number): void {
  if (!state.list.some((connection) => connection.id === id)) return;
  applyActive(id);
}

export const connections = {
  get list(): Connection[] {
    return state.list;
  },
  get loading(): boolean {
    return state.loading;
  },
  get error(): string | null {
    return state.error;
  },
  get activeId(): number | null {
    return state.activeId;
  },
  get active(): Connection | null {
    return state.list.find((connection) => connection.id === state.activeId) ?? null;
  },
  load,
  create,
  update,
  remove,
  test,
  testSaved,
  touch,
  setActive,
};
