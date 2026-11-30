// Color encodings shared by the map, legend and block view.
// Amber -> plum -> indigo, monotone light -> dark. Validated as an ordinal ramp against the
// basemap's land (#f7f4ee) with the dataviz validator: lightness falls at every step and the
// light end clears the surface.
export const RAMP = ["#dfa03a", "#dc7b3b", "#c95148", "#a2355f", "#6f286c", "#3a1f5c"];
export const NO_DATA = "#d9d6cf";
export const NOT_YET = "#ebe8e2"; // time-lapse: parcels whose current base year is still in the future

// Each mode: `breaks` are descending lower bounds, one per ramp step. The darkest step
// always means the biggest Prop 13 effect; `darkHigh` says whether that's the high end.
// `ticks` label the ramp from light to dark; `noData` says what the gray means. `source` is
// the map layer the mode colors.
export const MODES = {
  gap: {
    group: "Parcels", label: "Tax break", source: "parcels", prop: "gap", darkHigh: true,
    noData: "Not a single-family house",
    breaks: [15000, 10000, 6000, 3000, 1000, -1e9],
    ticks: ["<$1k", "$1k", "$3k", "$6k", "$10k", "$15k+"],
  },
  year: {
    group: "Parcels", label: "Year tax set", source: "parcels", prop: "by", darkHigh: false,
    noData: "Exempt or no data",
    breaks: [2020, 2010, 2000, 1990, 1980, 0],
    ticks: ["2020+", "2010s", "2000s", "1990s", "1980s", "≤1979"],
  },
  tpsf: {
    group: "Parcels", label: "Tax per sq ft", source: "parcels", prop: "tpsf", darkHigh: false,
    noData: "Exempt or no building",
    breaks: [9, 6, 4, 2.5, 1, 0],
    ticks: ["$9+", "$6", "$4", "$2.50", "$1", "<$1"],
  },
  renters: {
    group: "Neighborhoods", label: "Renters", source: "tracts", prop: "renterPct", ok: "renterOk", darkHigh: true,
    noData: "Too few households to say",
    breaks: [80, 70, 60, 45, 30, -1],
    ticks: ["<30%", "30%", "45%", "60%", "70%", "80%+"],
  },
  longtime: {
    group: "Neighborhoods", label: "Owners since <1990", source: "tracts", prop: "prePct", ok: "preOk", darkHigh: true,
    noData: "Too few owners to say",
    breaks: [40, 30, 22, 15, 8, -1],
    ticks: ["<8%", "8%", "15%", "22%", "30%", "40%+"],
  },
};

export const DEFAULT_MODE = "gap";

const step = (mode, i) => (MODES[mode].darkHigh ? RAMP[RAMP.length - 1 - i] : RAMP[i]);

export function colorFor(mode, value) {
  if (value == null) return NO_DATA;
  const i = MODES[mode].breaks.findIndex((b) => value >= b);
  return i === -1 ? NO_DATA : step(mode, i);
}

// MapLibre expression equivalent of colorFor. Exempt parcels and unreliable tract
// estimates draw as no-data.
export function colorExpression(mode) {
  const { prop, breaks, ok } = MODES[mode];
  const cases = breaks.flatMap((b, i) => [[">=", ["get", prop], b], step(mode, i)]);
  const unknown = ["any", ["has", "ex"], ["!", ["has", prop]], ...(ok ? [["!", ["get", ok]]] : [])];
  return ["case", unknown, NO_DATA, ...cases, NO_DATA];
}
