// Color encodings shared by the map, legend and block view.
//
// One meaning for color: in the parcel modes, darker always means more Prop 13 advantage (a
// bigger break, a smaller share of a new buyer's tax, an older tax, less tax per sq ft). Neighborhood (tract) modes describe people,
// not the tax, so they get their own single-hue ramp. Both ramps were validated as ordinal
// ramps against the basemap's land (#f7f4ee) with the dataviz validator: lightness falls at
// every step and the light end clears the land.
import { money } from "./format.js";
import { yearLabels } from "./regions.js";

export const RAMP = ["#dfa03a", "#dc7b3b", "#c95148", "#a2355f", "#6f286c", "#3a1f5c"]; // amber -> plum -> indigo
export const TRACT_RAMP = ["#78b7ad", "#5a9f97", "#3e8781", "#276e6b", "#145556", "#063b3e"]; // teal
export const NO_DATA = "#c2beb6"; // 1.7:1 against the land, so gray parcels read as parcels
// Burned lots (pipeline/fire.py) in every parcel mode: a cool ash (L* about 59, chroma about 2),
// darker than NO_DATA (L* about 77) and apart from every ramp step by hue.
export const BURNED = "#8c8f94";
// A grid cell draws as burned when at least this percent of its parcels are burned lots.
export const BURNED_CELL = 50;
const cellBurned = [">=", ["coalesce", ["get", "burnedPct"], 0], BURNED_CELL];

const pct = (n) => `${n}%`;

// Each scale has five ascending `breaks` between six color steps and a `ticks` label for each
// break (the legend puts them at the swatch boundaries). `darkLow` modes give the most
// advantage to low values, so their colors run dark -> light as values rise. `noData` names the
// gray. `housesOnly` modes say nothing about other property kinds. `ok` names a tract's
// reliability flag. `format` writes one value for tooltips. `source` is the map layer the
// mode colors. A mode's `cells` overrides the scale where the map draws grid cells; cells the
// mode has nothing to say about are left undrawn, so the cell scale has no gray. Modes that
// share a `group` sit under one legend button (GROUPS), each named by its `choice` or `label`.
// `labelFor(region)` titles a scale whose words depend on the region's years.
//
// The breaks are shared by every region, so the regions stay comparable. A region's
// content/regions.json `scales[mode]` replaces `breaks` and `ticks` (and `cells.breaks`,
// `cells.ticks`) where the shared ones would leave most of it in one color.
export const MODES = {
  gap: {
    label: "Tax break", group: "break", choice: "Dollars", source: "parcels", prop: "gap", housesOnly: true,
    noData: "No estimate",
    breaks: [1000, 3000, 6000, 10000, 15000],
    ticks: ["$1k", "$3k", "$6k", "$10k", "$15k"],
    format: money,
  },
  share: {
    label: "Share of new buyer's tax", group: "break", source: "parcels", prop: "share", housesOnly: true, darkLow: true,
    noData: "No estimate",
    breaks: [20, 35, 50, 70, 90],
    ticks: ["20%", "35%", "50%", "70%", "90%"],
    format: pct,
    // A cell's median share bunches around 50%; its own breaks keep the contrast.
    cells: { breaks: [40, 45, 50, 55, 65], ticks: ["40%", "45%", "50%", "55%", "65%"] },
  },
  year: {
    label: "Year tax set", source: "parcels", prop: "by", darkLow: true,
    noData: "Exempt",
    breaks: [1980, 1990, 2000, 2010, 2020],
    ticks: ["1980", "1990", "2000", "2010", "2020"],
    labelFor: (r) => (r.baseYearEstimated ? "Estimated year tax set" : "Year tax set"),
    // A cell's median year regresses to the 1990s-2000s everywhere; the share of old taxes
    // (pipeline/grid.py `pre`: base year before the region's preYear) keeps the contrast.
    cells: {
      prop: "pre", darkLow: false,
      breaks: [10, 15, 20, 25, 35],
      ticks: ["10%", "15%", "20%", "25%", "35%"],
      format: pct,
      labelFor: (r) => `Tax set ${yearLabels(r).pre}${r.baseYearEstimated ? ", estimated" : ""}`,
    },
  },
  tpsf: {
    label: "Tax per sq ft", source: "parcels", prop: "tpsf", darkLow: true,
    noData: "Exempt or size unknown",
    breaks: [1, 2.5, 4, 6, 9],
    ticks: ["$1", "$2.50", "$4", "$6", "$9"],
    format: (v) => `$${v.toFixed(2)}`,
  },
  income: {
    label: "Income", group: "tracts", source: "tracts", prop: "income", ok: "incomeOk",
    noData: "Too few to say",
    breaks: [55000, 70000, 90000, 110000, 140000],
    ticks: ["$55k", "$70k", "$90k", "$110k", "$140k"],
    format: money,
  },
  seniors: {
    label: "Owners 65+", group: "tracts", source: "tracts", prop: "senior65Pct", ok: "seniorOk",
    noData: "Too few to say",
    breaks: [20, 26, 32, 38, 45],
    ticks: ["20%", "26%", "32%", "38%", "45%"],
    format: pct,
  },
  longtime: {
    label: "Owners <1990", group: "tracts", source: "tracts", prop: "prePct", ok: "preOk",
    noData: "Too few to say",
    breaks: [8, 15, 22, 30, 40],
    ticks: ["8%", "15%", "22%", "30%", "40%"],
    format: pct,
  },
  renters: {
    label: "Renters", group: "tracts", source: "tracts", prop: "renterPct", ok: "renterOk",
    noData: "Too few to say",
    breaks: [30, 45, 60, 70, 80],
    ticks: ["30%", "45%", "60%", "70%", "80%"],
    format: pct,
  },
};

export const GROUPS = { break: "Tax break", tracts: "Neighborhoods" };

export const DEFAULT_MODE = "gap";
const ALL_KINDS_MODE = "year";

export const isTractMode = (mode) => MODES[mode].source === "tracts";

// The legend's top-level buttons in MODES order: one per ungrouped mode, one per group.
export function legendButtons() {
  const out = [];
  for (const [key, m] of Object.entries(MODES)) {
    const group = m.group && out.find((b) => b.group === m.group);
    if (group) group.modes.push(key);
    else out.push(m.group ? { group: m.group, label: GROUPS[m.group], modes: [key] } : { mode: key, label: m.label });
  }
  return out;
}

// The props of the grouped modes a tooltip leaves out in `mode`: of each group, it shows only the
// active mode's fact, or outside the group its first mode's.
export function hiddenProps(mode) {
  return new Set(legendButtons().filter((b) => b.group).flatMap((b) => {
    const shown = b.modes.includes(mode) ? mode : b.modes[0];
    return b.modes.filter((key) => key !== shown).map((key) => MODES[key].prop);
  }));
}

// A grouped mode's sub-button text.
export const choiceLabel = (mode) => MODES[mode].choice ?? MODES[mode].label;

// The parcel mode that colors a house outside the map (the block row): the active mode, or
// Year tax set while a neighborhood mode is on.
export const houseMode = (mode) => (isTractMode(mode) ? ALL_KINDS_MODE : mode);

const onCells = (mode, level) => level === "cells" && !isTractMode(mode);

// A region's break override for a mode at a level ({ breaks, ticks }), or null.
function override(mode, level, region) {
  const own = region?.scales?.[mode];
  const at = onCells(mode, level) ? own?.cells : own;
  return at?.breaks ? { breaks: at.breaks, ticks: at.ticks } : null;
}

// A mode's scale at a map level ("cells": grid cells, below parcel zoom; or "parcels") in a
// region. Without a region it is the shared scale, titled by the mode's own label.
export function scaleFor(mode, level = "parcels", region = null) {
  const m = MODES[mode];
  const s = onCells(mode, level) ? { ...m, ...m.cells, noData: null } : m;
  const ramp = s.source === "tracts" ? TRACT_RAMP : RAMP;
  const label = region && s.labelFor ? s.labelFor(region) : s.label;
  return { ...s, ...override(mode, level, region), label, colors: s.darkLow ? ramp.toReversed() : ramp };
}

// What the legend (and any other key) shows: colors and ticks in ascending value order, left
// to right, with the ticks falling between colors.
export function legendScale(mode, level = "parcels", region = null) {
  const { label, ticks, colors, noData } = scaleFor(mode, level, region);
  return { label, ticks, colors, noData };
}

const stepOf = (breaks, value) => {
  const i = breaks.findIndex((b) => value < b);
  return i === -1 ? breaks.length : i;
};

export function colorFor(mode, value, level = "parcels", region = null) {
  if (value == null) return NO_DATA;
  const { breaks, colors } = scaleFor(mode, level, region);
  return colors[stepOf(breaks, value)];
}

// A block house's color in a parcel mode: ash when it burned, else its value's.
export const houseColor = (mode, x, region = null) =>
  (x.burned ? BURNED : colorFor(mode, x[MODES[mode].prop], "parcels", region));

// The features a mode draws over grid cells: those with its prop, and burned cells.
export const cellFilter = (mode) => ["any", ["has", scaleFor(mode, "cells").prop], cellBurned];

// MapLibre expression equivalent of colorFor for one layer's level, over `regions` (the region
// list, default first). Where no region overrides the mode's breaks it is one expression;
// otherwise it matches each feature's `rg`, and a feature without one (a tile cached before
// regions) takes the default region's.
export function colorExpression(mode, level = "parcels", regions = []) {
  if (!regions.some((r) => override(mode, level, r))) return regionExpression(mode, level, null);
  const [first, ...rest] = regions;
  return ["match", ["to-string", ["get", "rg"]],
    ...rest.flatMap((r) => [r.id, regionExpression(mode, level, r)]), regionExpression(mode, level, first)];
}

// Burned lots, and cells at least BURNED_CELL percent burned, draw as BURNED in every parcel
// mode. Exempt parcels, features without the mode's prop (other kinds in a houses-only mode,
// cells with no inputs) and unreliable tract estimates draw as no data.
function regionExpression(mode, level, region) {
  const { prop, breaks, colors, ok } = scaleFor(mode, level, region);
  const ramp = ["step", ["get", prop], colors[0], ...breaks.flatMap((b, i) => [b, colors[i + 1]])];
  if (isTractMode(mode)) return ["case", ["all", ["has", prop], ["to-boolean", ["get", ok]]], ramp, NO_DATA];
  if (level === "cells") return ["case", cellBurned, BURNED, ["has", prop], ramp, NO_DATA];
  return ["case", ["has", "burned"], BURNED, ["has", "ex"], NO_DATA, ["has", prop], ramp, NO_DATA];
}

// The property-kind filter applies to parcels, in parcel modes that cover every kind.
export const kindApplies = (mode, level = "parcels") => level === "parcels" && !isTractMode(mode) && !MODES[mode].housesOnly;

// The store's normalize (state.createStore): the kind filter clears wherever it doesn't apply,
// and 3D turns off over grid cells and in neighborhood modes, where there are no parcels to
// raise. A chart range belongs to one region's chart, so it clears when the region changes. The
// mode never changes on its own.
export function reconcile(next, prev) {
  let out = next;
  if (prev && next.region !== prev.region && (out.range || out.pinned)) out = { ...out, range: null, pinned: null };
  if (out.kind != null && !kindApplies(out.mode, out.level)) out = { ...out, kind: null };
  if (out.cliffs && (out.level === "cells" || isTractMode(out.mode))) out = { ...out, cliffs: false };
  return out;
}
