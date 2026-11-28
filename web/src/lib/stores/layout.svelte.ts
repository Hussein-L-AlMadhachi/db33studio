/**
 * Which side panels are open. Both are per-browser preferences, so they are
 * read once at import and written whenever they change.
 */
const SIDEBAR_KEY = 'db33studio-sidebar-collapsed';
const INSPECTOR_KEY = 'db33studio-inspector-collapsed';

function readFlag(key: string): boolean {
  if (typeof window === 'undefined') return false;
  try {
    return window.localStorage.getItem(key) === '1';
  } catch {
    // Storage can be disabled (private mode); panels start open.
    return false;
  }
}

function writeFlag(key: string, collapsed: boolean): void {
  try {
    window.localStorage.setItem(key, collapsed ? '1' : '0');
  } catch {
    // Storage can be disabled; the panel still toggles for this session.
  }
}

const state = $state({
  sidebarCollapsed: readFlag(SIDEBAR_KEY),
  inspectorCollapsed: readFlag(INSPECTOR_KEY),
});

function setSidebar(collapsed: boolean): void {
  state.sidebarCollapsed = collapsed;
  writeFlag(SIDEBAR_KEY, collapsed);
}

function setInspector(collapsed: boolean): void {
  state.inspectorCollapsed = collapsed;
  writeFlag(INSPECTOR_KEY, collapsed);
}

export const layout = {
  /** Object tree, or the Redis key list when that engine is active. */
  get sidebarCollapsed(): boolean {
    return state.sidebarCollapsed;
  },
  /** Row inspector of the table tab's data view. */
  get inspectorCollapsed(): boolean {
    return state.inspectorCollapsed;
  },
  toggleSidebar(): void {
    setSidebar(!state.sidebarCollapsed);
  },
  toggleInspector(): void {
    setInspector(!state.inspectorCollapsed);
  },
};
