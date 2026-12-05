// One shared state object. Views subscribe and re-render from it; nothing else holds UI state.
//   mode   color mode key from scales.MODES
//   level  what the map draws at its zoom: "cells" or "parcels" (set by map.syncLevel)
//   block  open block's reference (blockref.js: "<region>/<key>"), or null
//   focus  searched address inside the open block, or null
//   place  searched address outside any block (an entry.parseEntry result), or null
//   range  [lo, hi] base-year range highlighted on the map (chart hover or pin), or null
//   pinned [lo, hi] base-year range the reader clicked in the chart, or null
//   kind   property kind to isolate: "h" | "a" | "c", or null
//   cliffs 3D view on: parcels extruded by tax per sq ft
//   region the region the rail, legend and tour describe (regions.js): set at once by a switch
//          press, a search pick or an opened block, and otherwise following the camera
//
// `normalize(next, prev)` returns the state to keep for a change, so rules that tie keys
// together hold no matter which view made the change.
export function createStore(initial, normalize = (next) => next) {
  let state = { ...initial };
  const subscribers = new Set();
  return {
    get: () => state,
    set(patch) {
      const next = normalize({ ...state, ...patch }, state);
      if (Object.keys(next).every((k) => Object.is(next[k], state[k]))) return;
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
