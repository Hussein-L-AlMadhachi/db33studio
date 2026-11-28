/**
 * One table for every keyboard shortcut in the app.
 *
 * Components register a handler for an action, a single window listener
 * dispatches, and button titles read their hint from the same table. A button
 * can therefore never advertise a key that nothing listens for.
 *
 * Rules of thumb applied below:
 *   - `Ctrl/Cmd` for things that act on the whole app (search, run, theme).
 *   - `Alt` for workspace and panel actions, so typing in a field never
 *     swallows them and no browser default is stolen (Ctrl+W would close the
 *     browser tab; Alt+W closes ours).
 *   - The handler of the most recently mounted surface wins, which is why a
 *     table's Refresh beats the sidebar's while a table tab is open.
 */

export interface ShortcutDefinition {
  /** `KeyboardEvent.key`, compared case-insensitively for single characters. */
  key: string;
  /** Ctrl on Linux/Windows, Cmd on macOS. Either one is accepted. */
  mod?: boolean;
  alt?: boolean;
  shift?: boolean;
  /** Exactly what the tooltip shows. */
  label: string;
}

export const SHORTCUTS = {
  jump: { key: 'k', mod: true, label: 'Ctrl/Cmd+K' },
  toggleSidebar: { key: 'b', mod: true, label: 'Ctrl/Cmd+B' },
  toggleTheme: { key: 'l', mod: true, shift: true, label: 'Ctrl/Cmd+Shift+L' },
  runQuery: { key: 'Enter', mod: true, label: 'Ctrl/Cmd+Enter' },

  openConnections: { key: 'c', alt: true, label: 'Alt+C' },
  newQuery: { key: 'n', alt: true, label: 'Alt+N' },
  newConnection: { key: 'n', alt: true, shift: true, label: 'Alt+Shift+N' },
  closeTab: { key: 'w', alt: true, label: 'Alt+W' },
  previousTab: { key: 'ArrowLeft', alt: true, label: 'Alt+Left' },
  nextTab: { key: 'ArrowRight', alt: true, label: 'Alt+Right' },
  moveTabLeft: { key: 'ArrowLeft', alt: true, shift: true, label: 'Alt+Shift+Left' },
  moveTabRight: { key: 'ArrowRight', alt: true, shift: true, label: 'Alt+Shift+Right' },

  clearQuery: { key: 'x', alt: true, label: 'Alt+X' },
  refresh: { key: 'r', alt: true, label: 'Alt+R' },
  export: { key: 's', alt: true, label: 'Alt+S' },
  copy: { key: 'c', alt: true, shift: true, label: 'Alt+Shift+C' },
  dismiss: { key: 'd', alt: true, shift: true, label: 'Alt+Shift+D' },
  submit: { key: 'Enter', alt: true, label: 'Alt+Enter' },

  showData: { key: '1', alt: true, label: 'Alt+1' },
  showStructure: { key: '2', alt: true, label: 'Alt+2' },
  toggleInspector: { key: 'i', alt: true, label: 'Alt+I' },
  previousPage: { key: '[', alt: true, label: 'Alt+[' },
  nextPage: { key: ']', alt: true, label: 'Alt+]' },

  renameKey: { key: 'm', alt: true, label: 'Alt+M' },
  setTtl: { key: 't', alt: true, label: 'Alt+T' },
  deleteKey: { key: 'Delete', alt: true, label: 'Alt+Delete' },

  testConnection: { key: 't', alt: true, label: 'Alt+T' },
  saveConnection: { key: 's', alt: true, label: 'Alt+S' },
  cancel: { key: 'Escape', label: 'Esc' },
} as const satisfies Record<string, ShortcutDefinition>;

export type ShortcutAction = keyof typeof SHORTCUTS;

interface Registration {
  action: ShortcutAction;
  handler: () => void;
  /** When present and false the registration is skipped. */
  active?: () => boolean;
  /** App-level navigation: ignored while a dialog has focus. */
  global?: boolean;
}

interface RegisterOptions {
  active?: () => boolean;
  global?: boolean;
}

const registrations: Registration[] = [];

/** Registers `handler` for `action`; returns the cleanup for `$effect`. */
export function registerShortcut(
  action: ShortcutAction,
  handler: () => void,
  options: RegisterOptions = {},
): () => void {
  const registration: Registration = { action, handler, ...options };
  registrations.push(registration);

  return () => {
    const index = registrations.indexOf(registration);
    if (index >= 0) registrations.splice(index, 1);
  };
}

/** `"Refresh tables (Alt+R)"`, for a button's title. */
export function shortcutTitle(action: ShortcutAction, text: string): string {
  return `${text} (${SHORTCUTS[action].label})`;
}

/** `"Alt+R"`, for a visible key cap. */
export function shortcutLabel(action: ShortcutAction): string {
  return SHORTCUTS[action].label;
}

function matches(event: KeyboardEvent, definition: ShortcutDefinition): boolean {
  const pressed = event.key.length === 1 ? event.key.toLowerCase() : event.key;
  const expected = definition.key.length === 1 ? definition.key.toLowerCase() : definition.key;
  if (pressed !== expected) return false;

  // Ctrl and Cmd are interchangeable: one key table works on every platform.
  const modifier = event.metaKey || event.ctrlKey;
  if (Boolean(definition.mod) !== modifier) return false;
  if (Boolean(definition.alt) !== event.altKey) return false;
  if (Boolean(definition.shift) !== event.shiftKey) return false;
  return true;
}

function dialogOpen(): boolean {
  return document.querySelector('[role="dialog"]') !== null;
}

function handleKeydown(event: KeyboardEvent): void {
  // Something closer to the caret already dealt with this key.
  if (event.defaultPrevented) return;

  const inDialog = dialogOpen();

  for (let index = registrations.length - 1; index >= 0; index -= 1) {
    const registration = registrations[index];
    if (registration === undefined) continue;
    if (inDialog && registration.global === true) continue;

    const definition: ShortcutDefinition = SHORTCUTS[registration.action];
    if (!matches(event, definition)) continue;
    if (registration.active !== undefined && !registration.active()) continue;

    event.preventDefault();
    registration.handler();
    return;
  }
}

/** Installs the single listener; returns the cleanup for `onMount`. */
export function installShortcuts(): () => void {
  window.addEventListener('keydown', handleKeydown);
  return () => window.removeEventListener('keydown', handleKeydown);
}
