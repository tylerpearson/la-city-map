// One shared state object. Views subscribe and re-render from it; nothing else holds UI state.
//   mode   color mode key from scales.MODES
//   block  open block key, or null
//   focus  searched address inside the open block, or null
//   year   time-lapse cursor (show only parcels whose tax was set by this year), or null
//   range  [lo, hi] base-year range highlighted on the map (chart hover or pin), or null
//   pinned [lo, hi] base-year range the reader clicked in the chart, or null
//   kind   property kind to isolate: "h" | "a" | "c", or null
//   cliffs 3D view on: parcels extruded by tax per sq ft
export function createStore(initial) {
  let state = { ...initial };
  const subscribers = new Set();
  return {
    get: () => state,
    set(patch) {
      const next = { ...state, ...patch };
      if (Object.keys(patch).every((k) => Object.is(next[k], state[k]))) return;
      const prev = state;
      state = next;
      subscribers.forEach((fn) => fn(state, prev));
    },
    subscribe(fn) {
      subscribers.add(fn);
      return () => subscribers.delete(fn);
    },
  };
}

// True when any of the named keys changed between two states.
export const changed = (state, prev, ...keys) => !prev || keys.some((k) => !Object.is(state[k], prev[k]));
