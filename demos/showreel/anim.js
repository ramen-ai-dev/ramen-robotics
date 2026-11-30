// Frame loop, cancellable tweens and waits.
//
// Every chapter runs as one async function with a token. Jumping to another chapter
// cancels the token, so every pending tween and wait rejects with Cancelled and the
// chapter unwinds. Time can be paused or sped up with clock.scale.

export class Cancelled extends Error {}

const frames = new Set();

export const clock = {
  scale: 1, // 0 pauses scripted motion, >1 fast-forwards it
  elapsed: 0, // scaled seconds since start
};

export function onFrame(fn) {
  frames.add(fn);
  return () => frames.delete(fn);
}

export function startLoop(render) {
  let last = performance.now();
  const loop = (now) => {
    const real = Math.min(0.05, (now - last) / 1000);
    last = now;
    const dt = real * clock.scale;
    clock.elapsed += dt;
    for (const fn of [...frames]) fn(dt, real);
    render(dt, real);
    requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
}

export const ease = {
  linear: (k) => k,
  inOut: (k) => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2),
  out: (k) => 1 - Math.pow(1 - k, 3),
  in: (k) => k * k * k,
  outBack: (k) => 1 + 2.2 * Math.pow(k - 1, 3) + 1.2 * Math.pow(k - 1, 2),
};

export function newToken() {
  return { cancelled: false };
}

// Calls fn(k) every frame with k eased from 0 to 1 over `dur` scaled seconds.
export function tween(token, dur, fn, easing = ease.inOut) {
  return new Promise((resolve, reject) => {
    let t = 0;
    const off = onFrame((dt) => {
      if (token.cancelled) {
        off();
        reject(new Cancelled());
        return;
      }
      t += dt;
      const k = dur <= 0 ? 1 : Math.min(1, t / dur);
      fn(easing(k), dt);
      if (k >= 1) {
        off();
        resolve();
      }
    });
  });
}

export function wait(token, seconds) {
  return tween(token, seconds, () => {}, ease.linear);
}

// Resolves on the first frame where predicate() is true. Uses real time so it works
// while scripted time is paused.
export function until(token, predicate) {
  return new Promise((resolve, reject) => {
    const off = onFrame((dt, real) => {
      if (token.cancelled) {
        off();
        reject(new Cancelled());
        return;
      }
      if (predicate(real)) {
        off();
        resolve();
      }
    });
  });
}

export const lerp = (a, b, k) => a + (b - a) * k;
export const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
