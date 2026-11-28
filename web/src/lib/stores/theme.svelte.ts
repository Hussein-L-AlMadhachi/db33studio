export type ThemeMode = 'dark' | 'light';

const STORAGE_KEY = 'db33studio-theme';

const state = $state<{ mode: ThemeMode }>({ mode: 'dark' });

function apply(mode: ThemeMode): void {
  if (typeof document !== 'undefined') {
    document.documentElement.dataset.theme = mode;
  }
}

function persist(mode: ThemeMode): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, mode);
  } catch {
    // Storage can be unavailable (private mode); the theme still applies.
  }
}

export function setTheme(mode: ThemeMode): void {
  state.mode = mode;
  persist(mode);
  apply(mode);
}

export function toggleTheme(): void {
  setTheme(state.mode === 'dark' ? 'light' : 'dark');
}

/** Reads the theme the inline boot script already applied, or picks one. */
export function initTheme(): void {
  if (typeof document === 'undefined') return;

  const current = document.documentElement.dataset.theme;
  if (current === 'dark' || current === 'light') {
    state.mode = current;
    return;
  }

  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (stored === 'dark' || stored === 'light') {
      setTheme(stored);
      return;
    }
  } catch {
    // Fall through to the system preference.
  }

  const prefersLight = window.matchMedia('(prefers-color-scheme: light)').matches;
  setTheme(prefersLight ? 'light' : 'dark');
}

export const theme = {
  get mode(): ThemeMode {
    return state.mode;
  },
  get isDark(): boolean {
    return state.mode === 'dark';
  },
  set: setTheme,
  toggle: toggleTheme,
  init: initTheme,
};
