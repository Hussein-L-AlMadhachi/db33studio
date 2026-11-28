import { describe, expect, it } from 'vitest';
import { dropTargetIndex, maxIdSequence, moveTab, tabWireId } from '../src/lib/tabs';
import { fromSavedTab, toSavedTab } from '../src/lib/api/tabs';
import type { SavedTab } from '../src/lib/api/tabs';
import type { Tab } from '../src/lib/stores/workspace.svelte';

function tab(id: string, overrides: Partial<Tab> = {}): Tab {
  return { id, kind: 'query', title: id, ...overrides };
}

function ids(tabs: Tab[]): string[] {
  return tabs.map((item) => item.id);
}

describe('moveTab', () => {
  const list: Tab[] = [tab('query-1'), tab('query-2'), tab('query-3')];

  it('moves a tab forward and backward', () => {
    expect(ids(moveTab(list, 0, 2))).toEqual(['query-2', 'query-3', 'query-1']);
    expect(ids(moveTab(list, 2, 0))).toEqual(['query-3', 'query-1', 'query-2']);
    expect(ids(moveTab(list, 1, 0))).toEqual(['query-2', 'query-1', 'query-3']);
  });

  it('clamps the target index at both ends', () => {
    expect(ids(moveTab(list, 0, 99))).toEqual(['query-2', 'query-3', 'query-1']);
    expect(ids(moveTab(list, 2, -4))).toEqual(['query-3', 'query-1', 'query-2']);
    expect(ids(moveTab(list, 1, -1))).toEqual(['query-2', 'query-1', 'query-3']);
  });

  it('is a no-op for equal or out-of-range indices', () => {
    expect(moveTab(list, 1, 1)).toBe(list);
    expect(moveTab(list, -1, 0)).toBe(list);
    expect(moveTab(list, 3, 0)).toBe(list);
    expect(moveTab([], 0, 1)).toEqual([]);
  });

  it('never mutates the input array', () => {
    const copy = [...list];
    moveTab(list, 0, 2);
    expect(list).toEqual(copy);
  });
});

describe('dropTargetIndex', () => {
  it('shifts the slot when the tab moves forward', () => {
    expect(dropTargetIndex(0, 2)).toBe(1);
    expect(dropTargetIndex(0, 3)).toBe(2);
    expect(dropTargetIndex(1, 3)).toBe(2);
  });

  it('keeps the slot when the tab moves backward', () => {
    expect(dropTargetIndex(2, 0)).toBe(0);
    expect(dropTargetIndex(2, 1)).toBe(1);
  });

  it('reports a no-op either side of the dragged tab', () => {
    expect(dropTargetIndex(1, 1)).toBe(1);
    expect(dropTargetIndex(1, 2)).toBe(1);
  });

  it('matches moveTab so the dropped order is the previewed one', () => {
    const list: Tab[] = [tab('query-1'), tab('query-2'), tab('query-3')];
    // Gap before query-3 (slot 2) with query-1 dragged: query-1 lands between 2 and 3.
    expect(ids(moveTab(list, 0, dropTargetIndex(0, 2)))).toEqual(['query-2', 'query-1', 'query-3']);
    // Gap after query-1 (slot 1) with query-3 dragged: query-3 lands right after query-1.
    expect(ids(moveTab(list, 2, dropTargetIndex(2, 1)))).toEqual(['query-1', 'query-3', 'query-2']);
    // Gap after the last tab with query-1 dragged: query-1 lands at the end.
    expect(ids(moveTab(list, 0, dropTargetIndex(0, 3)))).toEqual(['query-2', 'query-3', 'query-1']);
  });
});

describe('maxIdSequence', () => {
  it('returns 0 without tab ids', () => {
    expect(maxIdSequence([])).toBe(0);
    expect(maxIdSequence([tab('plain'), tab('weird-')])).toBe(0);
  });

  it('picks the highest numeric suffix across kinds', () => {
    expect(maxIdSequence([tab('query-1'), tab('table-7'), tab('plain')])).toBe(7);
    expect(maxIdSequence([tab('query-10'), tab('query-9')])).toBe(10);
    expect(maxIdSequence([tab('query-2'), tab('table-2')])).toBe(2);
    expect(maxIdSequence([tab('a-1x'), tab('x-3')])).toBe(3);
  });
});

describe('tabWireId', () => {
  it('builds the id the backend expects', () => {
    expect(tabWireId('query', 3)).toBe('query-3');
    expect(tabWireId('table', 12)).toBe('table-12');
  });
});

describe('SavedTab mapping', () => {
  const full: Tab = {
    id: 'table-4',
    kind: 'table',
    title: 'users',
    schema: 'public',
    table: 'users',
    view: 'structure',
    where: 'id > 5',
    orderBy: 'id desc',
    limit: 50,
    offset: 100,
  };

  it('uses snake_case on the wire and camelCase in the app', () => {
    const wire = toSavedTab(full);
    expect(wire).toEqual({
      id: 'table-4',
      kind: 'table',
      title: 'users',
      schema: 'public',
      table: 'users',
      sql: null,
      view: 'structure',
      where: 'id > 5',
      order_by: 'id desc',
      limit: 50,
      offset: 100,
    });
    expect(wire.order_by).toBe('id desc');
    expect(wire).not.toHaveProperty('orderBy');
    expect(fromSavedTab(wire)).toEqual(full);
  });

  it('fills missing values with null and drops nulls on the way back', () => {
    const sparse = tab('query-2', { sql: 'select 1', title: 'Query 2' });
    const wire = toSavedTab(sparse);
    expect(wire).toEqual({
      id: 'query-2',
      kind: 'query',
      title: 'Query 2',
      schema: null,
      table: null,
      sql: 'select 1',
      view: null,
      where: null,
      order_by: null,
      limit: null,
      offset: null,
    });
    expect(fromSavedTab(wire)).toEqual(sparse);
  });

  it('round-trips a tab that is entirely null on the wire', () => {
    const saved: SavedTab = {
      id: 'query-1',
      kind: 'query',
      title: 'Query 1',
      schema: null,
      table: null,
      sql: null,
      view: null,
      where: null,
      order_by: null,
      limit: null,
      offset: null,
    };
    const app = fromSavedTab(saved);
    expect(app).toEqual({ id: 'query-1', kind: 'query', title: 'Query 1' });
    expect(toSavedTab(app)).toEqual(saved);
  });
});
