import type { Tab, TabKind, TableView } from '../stores/workspace.svelte';
import { apiGet, apiPut } from './client';

/** One tab exactly as the backend stores it: snake_case, no optional keys. */
export interface SavedTab {
  id: string;
  kind: TabKind;
  title: string;
  schema: string | null;
  table: string | null;
  sql: string | null;
  view: TableView | null;
  where: string | null;
  order_by: string | null;
  limit: number | null;
  offset: number | null;
}

export interface SavedTabs {
  tabs: SavedTab[];
  active_tab_id: string | null;
}

export interface RestoredTabs {
  tabs: SavedTab[];
  activeTabId: string | null;
}

export function toSavedTab(tab: Tab): SavedTab {
  return {
    id: tab.id,
    kind: tab.kind,
    title: tab.title,
    schema: tab.schema ?? null,
    table: tab.table ?? null,
    sql: tab.sql ?? null,
    view: tab.view ?? null,
    where: tab.where ?? null,
    order_by: tab.orderBy ?? null,
    limit: tab.limit ?? null,
    offset: tab.offset ?? null,
  };
}

export function fromSavedTab(saved: SavedTab): Tab {
  return {
    id: saved.id,
    kind: saved.kind,
    title: saved.title,
    schema: saved.schema ?? undefined,
    table: saved.table ?? undefined,
    sql: saved.sql ?? undefined,
    view: saved.view ?? undefined,
    where: saved.where ?? undefined,
    orderBy: saved.order_by ?? undefined,
    limit: saved.limit ?? undefined,
    offset: saved.offset ?? undefined,
  };
}

export async function fetchTabs(connectionId: number): Promise<RestoredTabs> {
  const data = await apiGet<SavedTabs>(`/connections/${connectionId}/tabs`);
  const tabs = Array.isArray(data?.tabs) ? data.tabs : [];
  const activeTabId =
    typeof data?.active_tab_id === 'string' ? data.active_tab_id : null;
  return { tabs, activeTabId };
}

/** Replaces the whole stored tab set; returns how many rows the backend kept. */
export async function saveTabs(
  connectionId: number,
  tabs: Tab[],
  activeTabId: string | null,
): Promise<number> {
  const body: SavedTabs = {
    tabs: tabs.map(toSavedTab),
    active_tab_id: activeTabId,
  };
  const data = await apiPut<{ saved: number }>(`/connections/${connectionId}/tabs`, body);
  return typeof data?.saved === 'number' ? data.saved : tabs.length;
}
