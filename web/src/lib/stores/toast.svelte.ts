export type ToastKind = 'info' | 'ok' | 'error';

export interface Toast {
  id: number;
  message: string;
  kind: ToastKind;
}

const DURATION_MS = 4000;

const state = $state<{ items: Toast[] }>({ items: [] });

const timers = new Map<number, ReturnType<typeof setTimeout>>();
let sequence = 0;

function dismiss(id: number): void {
  const timer = timers.get(id);
  if (timer !== undefined) {
    clearTimeout(timer);
    timers.delete(id);
  }
  state.items = state.items.filter((toast) => toast.id !== id);
}

function push(message: string, kind: ToastKind = 'info'): number {
  sequence += 1;
  const id = sequence;
  state.items = [...state.items, { id, message, kind }];
  timers.set(
    id,
    setTimeout(() => dismiss(id), DURATION_MS),
  );
  return id;
}

export const toast = {
  get items(): Toast[] {
    return state.items;
  },
  push,
  dismiss,
  info: (message: string): number => push(message, 'info'),
  ok: (message: string): number => push(message, 'ok'),
  error: (message: string): number => push(message, 'error'),
};
