/**
 * The single motion vocabulary for the app: fades of 110-230ms with small
 * 4-8px slides, no bounce. Timings come from three tokens (FAST, BASE, SLOW)
 * so every surface moves at the same tempo.
 *
 * Every helper collapses to `{ duration: 0 }` when the user asks for reduced
 * motion, which keeps transitions instant instead of removing them.
 */
import { flip } from 'svelte/animate';
import { cubicIn, cubicOut } from 'svelte/easing';
import { fade, fly, scale, slide } from 'svelte/transition';
import type { TransitionConfig } from 'svelte/transition';

export const FAST = 110;
export const BASE = 170;
export const SLOW = 230;

function reduced(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  );
}

/**
 * `in:fadeIn` with no argument still reaches the helper with `{}` (Svelte
 * always passes a params object), so a bare number default would never apply
 * and the browser would reject the resulting NaN duration. Accept both shapes.
 */
type FadeParam = number | { duration?: number };

function fadeDuration(params: FadeParam, fallback: number): number {
  if (typeof params === 'number') return params;
  return typeof params.duration === 'number' ? params.duration : fallback;
}

export function fadeIn(node: Element, params: FadeParam = BASE): TransitionConfig {
  if (reduced()) return { duration: 0 };
  return fade(node, { duration: fadeDuration(params, BASE), easing: cubicOut });
}

export function fadeOut(node: Element, params: FadeParam = FAST): TransitionConfig {
  if (reduced()) return { duration: 0 };
  return fade(node, { duration: fadeDuration(params, FAST), easing: cubicIn });
}

export function flyIn(
  node: Element,
  params: { x?: number; y?: number; duration?: number } = {}
): TransitionConfig {
  if (reduced()) return { duration: 0 };
  const { x = 0, y = 6, duration = BASE } = params;
  return fly(node, { x, y, duration, easing: cubicOut });
}

export function flyOut(
  node: Element,
  params: { x?: number; y?: number; duration?: number } = {}
): TransitionConfig {
  if (reduced()) return { duration: 0 };
  const { x = 0, y = -4, duration = FAST } = params;
  return fly(node, { x, y, duration, easing: cubicIn });
}

export function popIn(
  node: Element,
  params: { start?: number; duration?: number } = {}
): TransitionConfig {
  if (reduced()) return { duration: 0 };
  const { start = 0.96, duration = BASE } = params;
  return scale(node, { start, opacity: 0, duration, easing: cubicOut });
}

export function slideIn(
  node: Element,
  params: { duration?: number } = {}
): TransitionConfig {
  if (reduced()) return { duration: 0 };
  const { duration = BASE } = params;
  return slide(node, { duration, easing: cubicOut });
}

export function slideOut(
  node: Element,
  params: { duration?: number } = {}
): TransitionConfig {
  if (reduced()) return { duration: 0 };
  const { duration = FAST } = params;
  return slide(node, { duration, easing: cubicIn });
}

export function sideIn(
  node: Element,
  params: { side?: 'left' | 'right'; duration?: number } = {}
): TransitionConfig {
  if (reduced()) return { duration: 0 };
  const { side = 'left', duration = BASE } = params;
  const width = node.getBoundingClientRect().width;
  return {
    duration,
    easing: cubicOut,
    css: (t, u) => sideFrame(width, t, u, side)
  };
}

export function sideOut(
  node: Element,
  params: { side?: 'left' | 'right'; duration?: number } = {}
): TransitionConfig {
  if (reduced()) return { duration: 0 };
  const { side = 'left', duration = FAST } = params;
  const width = node.getBoundingClientRect().width;
  return {
    duration,
    easing: cubicIn,
    css: (t, u) => sideFrame(width, t, u, side)
  };
}

export function reorder(
  node: Element,
  opts: { from: DOMRect; to: DOMRect },
  params: { duration?: number } = {}
): TransitionConfig {
  if (reduced()) return { duration: 0 };
  const { duration = BASE } = params;
  return flip(node, { from: opts.from, to: opts.to }, { duration, easing: cubicOut });
}

/**
 * Width reveal for a flex child. Only the css string carries the layout
 * hints, so Svelte drops them together with the animation when it ends.
 */
function sideFrame(width: number, t: number, u: number, side: 'left' | 'right'): string {
  const shift = (side === 'left' ? -1 : 1) * 8 * u;
  const revealed = Math.max(0, width * t).toFixed(2);
  return [
    'overflow: hidden',
    'min-width: 0',
    'will-change: width, opacity, transform',
    `width: ${revealed}px`,
    `opacity: ${t.toFixed(3)}`,
    `transform: translateX(${shift.toFixed(2)}px)`
  ].join('; ');
}
