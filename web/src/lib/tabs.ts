import type { Tab, TabKind } from './stores/workspace.svelte';

/**
 * Moves the tab at `fromIndex` to `toIndex` without mutating the input.
 * Out-of-range or equal indices are a no-op and return the original array.
 */
export function moveTab(tabs: Tab[], fromIndex: number, toIndex: number): Tab[] {
  if (fromIndex === toIndex) return tabs;
  if (fromIndex < 0 || fromIndex >= tabs.length) return tabs;

  const target = Math.min(Math.max(toIndex, 0), tabs.length - 1);
  if (target === fromIndex) return tabs;

  const next = tabs.slice();
  const [moved] = next.splice(fromIndex, 1);
  next.splice(target, 0, moved);
  return next;
}

/**
 * Translates an insertion slot in the current tab order into the index the
 * dragged tab ends up at. A slot is the gap before the tab at that index, so
 * `tabs.length` is the gap after the last tab. Removing the dragged tab shifts
 * every later gap one position to the left.
 */
export function dropTargetIndex(fromIndex: number, slot: number): number {
  return fromIndex < slot ? slot - 1 : slot;
}

/** Highest numeric suffix of any tab id (`query-12` -> 12), 0 when there is none. */
export function maxIdSequence(tabs: Tab[]): number {
  let highest = 0;
  for (const tab of tabs) {
    const dash = tab.id.lastIndexOf('-');
    if (dash < 0) continue;
    const suffix = Number(tab.id.slice(dash + 1));
    if (Number.isInteger(suffix) && suffix > highest) highest = suffix;
  }
  return highest;
}

export function tabWireId(kind: TabKind, sequence: number): string {
  return `${kind}-${sequence}`;
}
