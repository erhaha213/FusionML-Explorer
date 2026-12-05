// Request tracking and small state utilities (DOM-free, unit-tested in tests/frontend).

/**
 * Tracks the latest request per channel. A response is applied only if its token is still the
 * newest for that channel, so a slow, outdated answer can never overwrite a newer result.
 */
export function createRequestTracker() {
  const latest = new Map();
  return {
    begin(channel) {
      const token = (latest.get(channel) ?? 0) + 1;
      latest.set(channel, token);
      return token;
    },
    isCurrent(channel, token) {
      return latest.get(channel) === token;
    },
  };
}

/** Delay calls until `ms` have passed without a new call; `flush()` runs a pending call now. */
export function debounce(fn, ms) {
  let timer = null;
  let lastArgs = null;
  const debounced = (...args) => {
    lastArgs = args;
    clearTimeout(timer);
    timer = setTimeout(() => {
      timer = null;
      fn(...lastArgs);
    }, ms);
  };
  debounced.flush = () => {
    if (timer !== null) {
      clearTimeout(timer);
      timer = null;
      fn(...lastArgs);
    }
  };
  debounced.cancel = () => {
    clearTimeout(timer);
    timer = null;
  };
  return debounced;
}

/** Set a dotted path ("beam.width") on a copy of a plain object. */
export function setPath(obj, path, value) {
  const keys = path.split(".");
  const copy = structuredClone(obj);
  let node = copy;
  for (const key of keys.slice(0, -1)) {
    node[key] = node[key] ?? {};
    node = node[key];
  }
  node[keys.at(-1)] = value;
  return copy;
}

export function getPath(obj, path) {
  return path.split(".").reduce((node, key) => (node == null ? undefined : node[key]), obj);
}

/** Log-log interpolation of y(x) at x0 on ascending x; null outside the range or for non-positive values. */
export function interpolateLogLog(xs, ys, x0) {
  if (!xs?.length || !(x0 > 0) || x0 < xs[0] || x0 > xs.at(-1)) return null;
  let i = 1;
  while (i < xs.length && xs[i] < x0) i += 1;
  if (i >= xs.length) return ys.at(-1);
  const [x1, x2, y1, y2] = [xs[i - 1], xs[i], ys[i - 1], ys[i]];
  if (!(x1 > 0 && x2 > 0 && y1 > 0 && y2 > 0)) return null;
  if (x2 === x1) return y1;
  const t = Math.log(x0 / x1) / Math.log(x2 / x1);
  return Math.exp(Math.log(y1) + t * Math.log(y2 / y1));
}
