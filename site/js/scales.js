// Color encodings shared by the map, legend and block view.
// Amber -> plum -> indigo, monotone light -> dark. Validated as an ordinal ramp against the
// basemap's land (#f7f4ee) with the dataviz validator: lightness falls at every step and the
// light end clears the surface.
import { money } from "./format.js";

export const RAMP = ["#dfa03a", "#dc7b3b", "#c95148", "#a2355f", "#6f286c", "#3a1f5c"];
export const NO_DATA = "#d9d6cf";
export const NOT_HOUSE = "#ebe8e2"; // parcels a houses-only mode has nothing to say about

const pct = (n) => `${n}%`;

// Every mode reads the same way: values rise left to right and light to dark, one ramp step
// each. `breaks` are the ascending thresholds between steps (one fewer than RAMP); `ticks`
// label the steps, lowest first. `noData` names the gray; `housesOnly` modes also draw other
// property kinds as NOT_HOUSE. `ok` names a tract's reliability flag. `format` writes a value
// for tooltips. `source` is the map layer the mode colors.
export const MODES = {
  gap: {
    group: "Parcels", label: "Tax break", source: "parcels", prop: "gap", housesOnly: true,
    noData: "Exempt or no data",
    breaks: [1000, 3000, 6000, 10000, 15000],
    ticks: ["<$1k", "$1k", "$3k", "$6k", "$10k", "$15k+"],
    format: money,
  },
  year: {
    group: "Parcels", label: "Year tax set", source: "parcels", prop: "by",
    noData: "Exempt or no data",
    breaks: [1980, 1990, 2000, 2010, 2020],
    ticks: ["≤1979", "1980s", "1990s", "2000s", "2010s", "2020+"],
    format: (by) => (by <= 1975 ? "1975 or earlier" : String(by)),
  },
  tpsf: {
    group: "Parcels", label: "Tax per sq ft", source: "parcels", prop: "tpsf",
    noData: "Exempt or no building",
    breaks: [1, 2.5, 4, 6, 9],
    ticks: ["<$1", "$1", "$2.50", "$4", "$6", "$9+"],
    format: (v) => `$${v.toFixed(2)}`,
  },
  renters: {
    group: "Neighborhoods", label: "Renters", source: "tracts", prop: "renterPct", ok: "renterOk",
    noData: "Too few households to say",
    breaks: [30, 45, 60, 70, 80],
    ticks: ["<30%", "30%", "45%", "60%", "70%", "80%+"],
    format: pct,
  },
  longtime: {
    group: "Neighborhoods", label: "Owners <1990", source: "tracts", prop: "prePct", ok: "preOk",
    noData: "Too few owners to say",
    breaks: [8, 15, 22, 30, 40],
    ticks: ["<8%", "8%", "15%", "22%", "30%", "40%+"],
    format: pct,
  },
  income: {
    group: "Neighborhoods", label: "Income", source: "tracts", prop: "income", ok: "incomeOk",
    noData: "Too few households to say",
    breaks: [55000, 70000, 90000, 110000, 140000],
    ticks: ["<$55k", "$55k", "$70k", "$90k", "$110k", "$140k+"],
    format: money,
  },
  seniors: {
    group: "Neighborhoods", label: "Owners 65+", source: "tracts", prop: "senior65Pct", ok: "seniorOk",
    noData: "Too few owners to say",
    breaks: [20, 26, 32, 38, 45],
    ticks: ["<20%", "20%", "26%", "32%", "38%", "45%+"],
    format: pct,
  },
};

export const DEFAULT_MODE = "gap";
const ALL_KINDS_MODE = "year"; // where a houses-only mode goes when another kind is picked

// The parcel mode that colors a house outside the map (the block row): the active mode, or
// Year tax set while a neighborhood mode is on.
export const houseMode = (mode) => (MODES[mode].source === "parcels" ? mode : ALL_KINDS_MODE);

export function colorFor(mode, value) {
  if (value == null) return NO_DATA;
  const { breaks } = MODES[mode];
  const i = breaks.findIndex((b) => value < b);
  return RAMP[i === -1 ? breaks.length : i];
}

// MapLibre expression equivalent of colorFor. Exempt parcels and unreliable tract estimates
// draw as no data; in a houses-only mode, other kinds draw as NOT_HOUSE. Cells carry no kind,
// so a cell without the prop has no houses to show.
export function colorExpression(mode) {
  const { prop, breaks, ok, housesOnly } = MODES[mode];
  const ramp = ["step", ["get", prop], RAMP[0], ...breaks.flatMap((b, i) => [b, RAMP[i + 1]])];
  const known = ok ? ["all", ["has", prop], ["to-boolean", ["get", ok]]] : ["has", prop];
  return ["case",
    ["has", "ex"], NO_DATA,
    known, ramp,
    ...(housesOnly ? [["!=", ["get", "kind"], "h"], NOT_HOUSE] : []),
    NO_DATA];
}

// Keeps the mode and the property kind compatible: picking another kind in a houses-only mode
// moves to a mode that covers it; picking a houses-only mode drops the other kind.
export function reconcileKind(next, prev) {
  if (next.kind != null && MODES[next.mode].source !== "parcels") return { ...next, kind: null };
  if (!MODES[next.mode].housesOnly || next.kind == null || next.kind === "h") return next;
  return next.mode !== prev.mode ? { ...next, kind: null } : { ...next, mode: ALL_KINDS_MODE };
}
