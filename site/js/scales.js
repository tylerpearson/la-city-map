// Color encodings shared by the map, legend and block view.
//
// One meaning for color: in the parcel modes, darker always means more Prop 13 advantage (a
// bigger break, an older tax, less tax per sq ft). Neighborhood (tract) modes describe people,
// not the tax, so they get their own single-hue ramp. Both ramps were validated as ordinal
// ramps against the basemap's land (#f7f4ee) with the dataviz validator: lightness falls at
// every step and the light end clears the land.
import { money } from "./format.js";

export const RAMP = ["#dfa03a", "#dc7b3b", "#c95148", "#a2355f", "#6f286c", "#3a1f5c"]; // amber -> plum -> indigo
export const TRACT_RAMP = ["#78b7ad", "#5a9f97", "#3e8781", "#276e6b", "#145556", "#063b3e"]; // teal
export const NO_DATA = "#c2beb6"; // 1.7:1 against the land, so gray parcels read as parcels

const pct = (n) => `${n}%`;

// Each scale has five ascending `breaks` between six color steps and a `ticks` label for each
// break (the legend puts them at the swatch boundaries). `darkLow` modes give the most
// advantage to low values, so their colors run dark -> light as values rise. `noData` names the
// gray. `housesOnly` modes say nothing about other property kinds. `ok` names a tract's
// reliability flag. `format` writes one value for tooltips. `source` is the map layer the
// mode colors. A mode's `cells` overrides the scale where the map draws grid cells; cells the
// mode has nothing to say about are left undrawn, so the cell scale has no gray.
export const MODES = {
  gap: {
    label: "Tax break", source: "parcels", prop: "gap", housesOnly: true,
    noData: "Not a house or exempt",
    breaks: [1000, 3000, 6000, 10000, 15000],
    ticks: ["$1k", "$3k", "$6k", "$10k", "$15k"],
    format: money,
  },
  year: {
    label: "Year tax set", source: "parcels", prop: "by", darkLow: true,
    noData: "Exempt",
    breaks: [1980, 1990, 2000, 2010, 2020],
    ticks: ["1980", "1990", "2000", "2010", "2020"],
    format: (by) => (by <= 1975 ? "1975 or earlier" : String(by)),
    // A cell's median year regresses to the 1990s-2000s everywhere; the share of old taxes
    // keeps the contrast.
    cells: {
      label: "Tax set before 1990", prop: "pre", darkLow: false,
      breaks: [10, 15, 20, 25, 35],
      ticks: ["10%", "15%", "20%", "25%", "35%"],
      format: pct,
    },
  },
  tpsf: {
    label: "Tax per sq ft", source: "parcels", prop: "tpsf", darkLow: true,
    noData: "Exempt or no building",
    breaks: [1, 2.5, 4, 6, 9],
    ticks: ["$1", "$2.50", "$4", "$6", "$9"],
    format: (v) => `$${v.toFixed(2)}`,
  },
  income: {
    label: "Income", source: "tracts", prop: "income", ok: "incomeOk",
    noData: "Too few to say",
    breaks: [55000, 70000, 90000, 110000, 140000],
    ticks: ["$55k", "$70k", "$90k", "$110k", "$140k"],
    format: money,
  },
  seniors: {
    label: "Owners 65+", source: "tracts", prop: "senior65Pct", ok: "seniorOk",
    noData: "Too few to say",
    breaks: [20, 26, 32, 38, 45],
    ticks: ["20%", "26%", "32%", "38%", "45%"],
    format: pct,
  },
  longtime: {
    label: "Owners <1990", source: "tracts", prop: "prePct", ok: "preOk",
    noData: "Too few to say",
    breaks: [8, 15, 22, 30, 40],
    ticks: ["8%", "15%", "22%", "30%", "40%"],
    format: pct,
  },
  renters: {
    label: "Renters", source: "tracts", prop: "renterPct", ok: "renterOk",
    noData: "Too few to say",
    breaks: [30, 45, 60, 70, 80],
    ticks: ["30%", "45%", "60%", "70%", "80%"],
    format: pct,
  },
};

export const DEFAULT_MODE = "gap";
const ALL_KINDS_MODE = "year";

export const isTractMode = (mode) => MODES[mode].source === "tracts";

// The parcel mode that colors a house outside the map (the block row): the active mode, or
// Year tax set while a neighborhood mode is on.
export const houseMode = (mode) => (isTractMode(mode) ? ALL_KINDS_MODE : mode);

// A mode's scale at a map level: "cells" (grid cells, below parcel zoom) or "parcels".
export function scaleFor(mode, level = "parcels") {
  const m = MODES[mode];
  const s = level === "cells" && !isTractMode(mode) ? { ...m, ...m.cells, noData: null } : m;
  const ramp = s.source === "tracts" ? TRACT_RAMP : RAMP;
  return { ...s, colors: s.darkLow ? ramp.toReversed() : ramp };
}

// What the legend (and any other key) shows: colors and ticks in ascending value order, left
// to right, with the ticks falling between colors.
export function legendScale(mode, level = "parcels") {
  const { label, ticks, colors, noData } = scaleFor(mode, level);
  return { label, ticks, colors, noData };
}

const stepOf = (breaks, value) => {
  const i = breaks.findIndex((b) => value < b);
  return i === -1 ? breaks.length : i;
};

export function colorFor(mode, value, level = "parcels") {
  if (value == null) return NO_DATA;
  const { breaks, colors } = scaleFor(mode, level);
  return colors[stepOf(breaks, value)];
}

// MapLibre expression equivalent of colorFor for one layer's level. Exempt parcels, features
// without the mode's prop (other kinds in a houses-only mode, cells with no inputs) and
// unreliable tract estimates draw as no data.
export function colorExpression(mode, level = "parcels") {
  const { prop, breaks, colors, ok } = scaleFor(mode, level);
  const ramp = ["step", ["get", prop], colors[0], ...breaks.flatMap((b, i) => [b, colors[i + 1]])];
  const known = ok ? ["all", ["has", prop], ["to-boolean", ["get", ok]]] : ["has", prop];
  return ["case", ["has", "ex"], NO_DATA, known, ramp, NO_DATA];
}

// The property-kind filter applies to parcels, in parcel modes that cover every kind.
export const kindApplies = (mode, level = "parcels") => level === "parcels" && !isTractMode(mode) && !MODES[mode].housesOnly;

// The store's normalize (state.createStore): the kind filter clears wherever it doesn't apply,
// and 3D turns off over grid cells and in neighborhood modes, where there are no parcels to
// raise. The mode never changes on its own.
export function reconcile(next) {
  let out = next;
  if (out.kind != null && !kindApplies(out.mode, out.level)) out = { ...out, kind: null };
  if (out.cliffs && (out.level === "cells" || isTractMode(out.mode))) out = { ...out, cliffs: false };
  return out;
}
