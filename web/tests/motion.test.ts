import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import {
  BASE,
  FAST,
  SLOW,
  fadeIn,
  fadeOut,
  flyIn,
  flyOut,
  popIn,
  reorder,
  sideIn,
  sideOut,
  slideIn,
  slideOut
} from '../src/lib/motion';

const style = {
  opacity: '1',
  transform: 'none',
  transformOrigin: '0px 0px',
  zoom: '1',
  display: 'block',
  height: '40px',
  width: '240px',
  paddingTop: '0px',
  paddingBottom: '0px',
  paddingLeft: '0px',
  paddingRight: '0px',
  marginTop: '0px',
  marginBottom: '0px',
  marginLeft: '0px',
  marginRight: '0px',
  borderTopWidth: '0px',
  borderBottomWidth: '0px',
  borderLeftWidth: '0px',
  borderRightWidth: '0px'
};

function fakeNode(width = 240, height = 40): Element {
  return {
    getBoundingClientRect: () => ({ left: 0, top: 0, width, height }),
    clientWidth: width,
    clientHeight: height,
    parentElement: null
  } as unknown as Element;
}

function rect(width: number, height: number, left = 0, top = 0): DOMRect {
  return { left, top, width, height } as DOMRect;
}

function reducedMotion(matches: boolean): void {
  Object.defineProperty(globalThis, 'window', {
    value: { matchMedia: () => ({ matches }) },
    configurable: true
  });
}

beforeEach(() => {
  Object.defineProperty(globalThis, 'getComputedStyle', {
    value: () => style,
    configurable: true
  });
});

afterEach(() => {
  Reflect.deleteProperty(globalThis, 'getComputedStyle');
  Reflect.deleteProperty(globalThis, 'window');
});

describe('motion tokens', () => {
  it('exposes the shared timings', () => {
    expect(FAST).toBe(110);
    expect(BASE).toBe(170);
    expect(SLOW).toBe(230);
  });
});

describe('fade helpers', () => {
  it('fades in at BASE and out at FAST by default', () => {
    expect(fadeIn(fakeNode()).duration).toBe(BASE);
    expect(fadeOut(fakeNode()).duration).toBe(FAST);
  });

  it('accepts an explicit duration', () => {
    expect(fadeIn(fakeNode(), 90).duration).toBe(90);
    expect(fadeOut(fakeNode(), SLOW).duration).toBe(SLOW);
  });

  it('falls back to the shared timings when Svelte passes empty params', () => {
    // `in:fadeIn` with no argument compiles to a directive that calls the
    // helper with `{}`, not `undefined`; the default must still apply.
    expect(fadeIn(fakeNode(), {}).duration).toBe(BASE);
    expect(fadeOut(fakeNode(), {}).duration).toBe(FAST);
  });

  it('reads a duration out of a params object', () => {
    expect(fadeIn(fakeNode(), { duration: 90 }).duration).toBe(90);
    expect(fadeOut(fakeNode(), { duration: SLOW }).duration).toBe(SLOW);
  });
});

describe('fly helpers', () => {
  it('drifts 6px up when entering', () => {
    const config = flyIn(fakeNode());
    expect(config.duration).toBe(BASE);
    expect(config.css?.(0, 1)).toContain('translate(0px, 6px)');
  });

  it('drifts 4px up and away when leaving', () => {
    const config = flyOut(fakeNode());
    expect(config.duration).toBe(FAST);
    expect(config.css?.(0, 1)).toContain('translate(0px, -4px)');
  });

  it('honours custom offsets', () => {
    const config = flyIn(fakeNode(), { x: 8, y: 0, duration: 200 });
    expect(config.duration).toBe(200);
    expect(config.css?.(0, 1)).toContain('translate(8px, 0px)');
  });
});

describe('pop helper', () => {
  it('scales from 0.96 and fades in', () => {
    const config = popIn(fakeNode());
    expect(config.duration).toBe(BASE);
    const frame = config.css?.(0, 1) ?? '';
    expect(frame).toContain('scale(0.96)');
    expect(frame).toContain('opacity: 0');
  });
});

describe('slide helpers', () => {
  it('slides vertically with the measured height', () => {
    const entering = slideIn(fakeNode());
    expect(entering.duration).toBe(BASE);
    expect(entering.css?.(1, 0)).toContain('height: 40px');
    expect(entering.css?.(1, 0)).toContain('overflow: hidden');

    const leaving = slideOut(fakeNode());
    expect(leaving.duration).toBe(FAST);
  });
});

describe('side helpers', () => {
  it('reveals the measured width', () => {
    const entering = sideIn(fakeNode(240));
    expect(entering.duration).toBe(BASE);
    expect(entering.css?.(0, 1)).toContain('width: 0.00px');
    expect(entering.css?.(1, 0)).toContain('width: 240.00px');
    expect(entering.css?.(1, 0)).toContain('opacity: 1');
  });

  it('collapses back out starting from the measured width', () => {
    const leaving = sideOut(fakeNode(240));
    expect(leaving.duration).toBe(FAST);
    expect(leaving.css?.(1, 0)).toContain('width: 240.00px');
    expect(leaving.css?.(0, 1)).toContain('width: 0.00px');
  });

  it('clamps layout and direction only inside the css string', () => {
    const entering = sideIn(fakeNode(120), { side: 'right' });
    const frame = entering.css?.(0, 1) ?? '';
    expect(frame).toContain('overflow: hidden');
    expect(frame).toContain('min-width: 0');
    expect(frame).toContain('will-change: width, opacity, transform');
    expect(frame).toContain('translateX(8.00px)');
  });
});

describe('reorder helper', () => {
  it('returns the flip duration for animate:reorder', () => {
    const config = reorder(fakeNode(), { from: rect(200, 40), to: rect(200, 40, 0, 20) });
    expect(config.duration).toBe(BASE);
    expect(config.css?.(0, 1)).toContain('transform:');
  });
});

describe('reduced motion', () => {
  it('collapses every helper to a zero duration', () => {
    reducedMotion(true);

    expect(fadeIn(fakeNode()).duration).toBe(0);
    expect(fadeOut(fakeNode()).duration).toBe(0);
    expect(flyIn(fakeNode()).duration).toBe(0);
    expect(flyOut(fakeNode()).duration).toBe(0);
    expect(popIn(fakeNode()).duration).toBe(0);
    expect(slideIn(fakeNode()).duration).toBe(0);
    expect(slideOut(fakeNode()).duration).toBe(0);
    expect(sideIn({} as Element).duration).toBe(0);
    expect(sideOut({} as Element).duration).toBe(0);
    expect(reorder({} as Element, { from: rect(0, 0), to: rect(0, 0) }).duration).toBe(0);
  });

  it('keeps the real transitions when motion is allowed', () => {
    reducedMotion(false);

    expect(fadeIn(fakeNode()).duration).toBe(BASE);
    expect(sideIn(fakeNode()).duration).toBe(BASE);
  });
});
