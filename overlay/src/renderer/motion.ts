/** Кривые и значение, которое плавно идёт к цели и перенацеливается с текущего места. */

type Curve = (t: number) => number;

function bezier(x1: number, y1: number, x2: number, y2: number): Curve {
  const at = (a: number, b: number, s: number) => ((1 - 3 * b + 3 * a) * s + 3 * b - 6 * a) * s * s + 3 * a * s;
  return (t) => {
    let low = 0;
    let high = 1;
    for (let i = 0; i < 24; i++) {
      const middle = (low + high) / 2;
      if (at(x1, x2, middle) < t) low = middle;
      else high = middle;
    }
    return t <= 0 ? 0 : t >= 1 ? 1 : at(y1, y2, (low + high) / 2);
  };
}

// Те же кривые, что --ease-out и --ease-in-out в overlay.css.
export const easeOut = bezier(0.23, 1, 0.32, 1);
export const easeInOut = bezier(0.77, 0, 0.175, 1);

export const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));

/** Приближение к цели за время tau, одинаковое при любой частоте кадров. */
export const approach = (value: number, target: number, dt: number, tau: number) =>
  target + (value - target) * Math.exp(-dt / tau);

export function createTween(initial: number) {
  let from = initial;
  let to = initial;
  let start = 0;
  let duration = 0;
  let curve = easeOut;
  const value = (now: number) => (duration ? from + (to - from) * curve(clamp((now - start) / duration, 0, 1)) : to);
  return {
    value,
    get target() {
      return to;
    },
    go(next: number, ms: number, now: number, ease: Curve = easeOut) {
      if (next === to) return;
      from = value(now);
      to = next;
      start = now;
      duration = ms;
      curve = ease;
    },
    jump(next: number) {
      from = to = next;
      duration = 0;
    },
  };
}
