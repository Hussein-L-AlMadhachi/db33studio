import { fetchTabs, fromSavedTab, saveTabs, toSavedTab } from '../api/tabs';
import { maxIdSequence, moveTab as moveTabs, tabWireId } from '../tabs';

export type TabKind = 'table' | 'query';
export type TableView = 'data' | 'structure';

export interface Tab {
  id: string;
  kind: TabKind;
  title: string;
  schema?: string;
  table?: string;
  sql?: string;
  view?: TableView;
  where?: string;
  orderBy?: string;
  limit?: number;
  offset?: number;
}

export interface OpenTableOptions {
  where?: string;
  view?: TableView;
}

/** Typing in the editor must not hit the API on every keystroke. */
const SAVE_DELAY_MS = 800;

const state = $state<{
  tabs: Tab[];
  activeTabId: string | null;
  showConnections: boolean;
  connectionViewSelection: number | null;
}>({
  tabs: [],
  activeTabId: null,
  showConnections: false,
  connectionViewSelection: null,
});

let sequence = 0;

/** Connection whose tabs are currently open; null means "do not persist". */
let connectionId: number | null = null;
let saveTimer: ReturnType<typeof setTimeout> | null = null;
/** Bumped whenever the open workspace changes so late responses are ignored. */
let saveToken = 0;
let savePending = false;
let lastSavedPayload: string | null = null;
/**
 * Writes are queued one after another: two rapid closes would otherwise race
 * and an older snapshot could land last, resurrecting a closed tab on reload.
 */
let saveChain: Promise<void> = Promise.resolve();

function nextId(kind: TabKind): string {
  sequence += 1;
  return tabWireId(kind, sequence);
}

/** Flat tabs, but a copy: an in-flight PUT must not see later mutations. */
function snapshotTabs(): Tab[] {
  return state.tabs.map((tab) => ({ ...tab }));
}

function payloadKey(tabs: Tab[], activeTabId: string | null): string {
  return JSON.stringify({ tabs: tabs.map(toSavedTab), active_tab_id: activeTabId });
}

function clearSaveTimer(): void {
  if (saveTimer === null) return;
  clearTimeout(saveTimer);
  saveTimer = null;
}

/** Forgets the current connection; used when leaving it or switching away. */
function detachFromConnection(): void {
  saveToken += 1;
  clearSaveTimer();
  connectionId = null;
  lastSavedPayload = null;
  savePending = false;
}

function flushPendingQuietly(): void {
  if (!savePending) return;
  // flushSave reads connectionId and snapshots the tabs synchronously, before awaiting.
  void flushSave();
}

/**
 * Writes the current tabs right away. The payload is captured on entry so a
 * restore or reset started during the request cannot corrupt it, and the write
 * itself is queued so snapshots reach the backend in the order they were taken.
 */
async function flushSave(): Promise<void> {
  clearSaveTimer();

  const target = connectionId;
  if (target === null) {
    savePending = false;
    return;
  }

  const tabs = snapshotTabs();
  const activeTabId = state.activeTabId;
  const payload = payloadKey(tabs, activeTabId);
  savePending = false;
  if (payload === lastSavedPayload) return;

  saveChain = saveChain.then(async () => {
    // An earlier queued write may already have stored this exact snapshot.
    if (payload === lastSavedPayload) return;
    try {
      await saveTabs(target, tabs, activeTabId);
      // Only remember it while this connection is still the open workspace.
      if (connectionId === target) lastSavedPayload = payload;
    } catch {
      // Persisting is best effort; a missing route or a dead backend stays silent.
    }
  });
  await saveChain;
}

function scheduleSave(): void {
  if (connectionId === null) return;
  savePending = true;
  clearSaveTimer();
  saveTimer = setTimeout(() => {
    saveTimer = null;
    void flushSave();
  }, SAVE_DELAY_MS);
}

/** Loads the tabs stored for a connection; failures leave an empty workspace. */
async function restore(nextConnectionId: number): Promise<void> {
  flushPendingQuietly();
  detachFromConnection();
  connectionId = nextConnectionId;
  const token = saveToken;

  // Clear before awaiting so the previous connection's tabs never linger.
  state.tabs = [];
  state.activeTabId = null;

  try {
    const restored = await fetchTabs(nextConnectionId);
    if (token !== saveToken || connectionId !== nextConnectionId) return;

    const tabs = restored.tabs.map(fromSavedTab);
    state.tabs = tabs;
    state.activeTabId =
      restored.activeTabId !== null && tabs.some((tab) => tab.id === restored.activeTabId)
        ? restored.activeTabId
        : null;

    // Restored ids must never collide with ids handed out from now on.
    sequence = Math.max(sequence, maxIdSequence(tabs));
    lastSavedPayload = payloadKey(tabs, state.activeTabId);
  } catch {
    // Older backends have no tabs route; an empty workspace is a fine fallback.
  }
}

function openTable(
  schema: string,
  table: string,
  options: OpenTableOptions = {},
): string {
  const existing = state.tabs.find(
    (tab) => tab.kind === 'table' && tab.schema === schema && tab.table === table,
  );

  if (existing) {
    if (options.where !== undefined) existing.where = options.where;
    if (options.view !== undefined) existing.view = options.view;
    state.activeTabId = existing.id;
    scheduleSave();
    return existing.id;
  }

  const tab: Tab = {
    id: nextId('table'),
    kind: 'table',
    title: table,
    schema,
    table,
    view: options.view ?? 'data',
    where: options.where,
    limit: 100,
    offset: 0,
  };
  state.tabs.push(tab);
  state.activeTabId = tab.id;
  scheduleSave();
  return tab.id;
}

function openQuery(sql = ''): string {
  const count = state.tabs.filter((tab) => tab.kind === 'query').length;
  const tab: Tab = {
    id: nextId('query'),
    kind: 'query',
    title: `Query ${count + 1}`,
    sql,
  };
  state.tabs.push(tab);
  state.activeTabId = tab.id;
  scheduleSave();
  return tab.id;
}

function closeTab(id: string): void {
  const index = state.tabs.findIndex((tab) => tab.id === id);
  if (index < 0) return;

  state.tabs.splice(index, 1);
  if (state.activeTabId === id) {
    const neighbour = state.tabs[index] ?? state.tabs[index - 1] ?? null;
    state.activeTabId = neighbour ? neighbour.id : null;
  }
  scheduleSave();
}

function setActiveTab(id: string): void {
  if (!state.tabs.some((tab) => tab.id === id)) return;
  state.activeTabId = id;
  scheduleSave();
}

/** Reorders the tab with `id` to `toIndex`; no-op when the move changes nothing. */
function moveTab(id: string, toIndex: number): void {
  const fromIndex = state.tabs.findIndex((tab) => tab.id === id);
  if (fromIndex < 0) return;

  const next = moveTabs(state.tabs, fromIndex, toIndex);
  if (next === state.tabs) return;

  state.tabs = next;
  scheduleSave();
}

function patchTab(id: string, patch: Partial<Tab>): void {
  const tab = state.tabs.find((candidate) => candidate.id === id);
  if (!tab) return;
  Object.assign(tab, patch);
  scheduleSave();
}

function patchActiveTab(patch: Partial<Tab>): void {
  if (state.activeTabId !== null) patchTab(state.activeTabId, patch);
}

function setShowConnections(show: boolean): void {
  state.showConnections = show;
}

/** Open the connections screen, optionally editing one saved connection. */
function openConnectionView(id: number | null = null): void {
  state.connectionViewSelection = id;
  state.showConnections = true;
}

/** A different connection means its tables and queries no longer apply. */
function resetForConnection(): void {
  flushPendingQuietly();
  detachFromConnection();
  state.tabs = [];
  state.activeTabId = null;
}

export const workspace = {
  get tabs(): Tab[] {
    return state.tabs;
  },
  get activeTabId(): string | null {
    return state.activeTabId;
  },
  get activeTab(): Tab | null {
    return state.tabs.find((tab) => tab.id === state.activeTabId) ?? null;
  },
  get showConnections(): boolean {
    return state.showConnections;
  },
  get connectionViewSelection(): number | null {
    return state.connectionViewSelection;
  },
  get connectionId(): number | null {
    return connectionId;
  },
  openTable,
  openQuery,
  closeTab,
  setActiveTab,
  moveTab,
  patchTab,
  patchActiveTab,
  setShowConnections,
  openConnectionView,
  restore,
  flushSave,
  resetForConnection,
};
