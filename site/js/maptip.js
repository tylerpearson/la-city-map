// Map tooltip content for a hovered parcel, grid cell or Census tract. The active mode's value
// leads; the rest follow as quieter lines, one per mode group (the break in dollars or as a share).
// Years are worded in the feature's own region (its `rg`), whatever region the legend shows.
import { MODES, BURNED_CELL, scaleFor, hiddenProps } from "./scales.js";
import { money, gapWords, kindLabel, estimate, count, burnedIn, taxYear, exemptLabel } from "./format.js";
import { yearLabels } from "./regions.js";
import { h } from "./dom.js";

// Each parcel fact as [value, words after it], or null when the parcel lacks it.
const PARCEL_FACTS = {
  tax: (p) => (p.tax == null ? null : [money(p.tax), " tax on value"]),
  by: (p, region) => (p.by == null ? null : [`Tax set in ${taxYear(p.by, { region })}`, ""]),
  gap: (p) => (p.gap != null ? gapWords(p.gap) : p.nq ? ["Not estimated", ""] : null),
  share: (p) => (p.share != null ? [`${p.share}%`, " of a new buyer's tax"] : p.nq ? ["Not estimated", ""] : null),
  tpsf: (p) => (p.tpsf == null ? null : [MODES.tpsf.format(p.tpsf), " tax per sq ft"]),
};

// A cell summarizes the parcels in it, by the props pipeline/grid.py writes.
const CELL_FACTS = {
  gap: (c) => (c.gap == null ? null : [estimate(c.gap), " typical break per house"]),
  share: (c) => (c.share == null ? null : [`${c.share}%`, " typical share of a new buyer's tax"]),
  pre: (c, region) => (c.pre == null ? null : [`${c.pre}%`, ` tax set ${yearLabels(region).pre}`]),
  tpsf: (c) => (c.tpsf == null ? null : [MODES.tpsf.format(c.tpsf), " typical tax per sq ft"]),
  burnedPct: (c) => (c.burnedPct == null ? null : [`${c.burnedPct}%`, " burned"]),
};

// `regions` is regions.js's createRegions result.
export function tipContent(f, mode, regions) {
  if (f.type === "tract") return tractTip(f, mode);
  const region = regions.get(f.rg);
  if (f.type === "cell") {
    // A cell drawn as burned leads with how much of it burned.
    const lead = (f.burnedPct ?? 0) >= BURNED_CELL ? "burnedPct" : scaleFor(mode, "cells").prop;
    return factsTip(CELL_FACTS, f, region, mode, lead, `${count(f.n)} parcels`);
  }
  if (f.burned) return burnedTip(f, region);
  if (f.ex) return [h("strong", {}, f.addr || "—"), h("span", {}, exemptLabel(f.ex))];
  return factsTip(PARCEL_FACTS, f, region, mode, MODES[mode].prop, `${f.addr || "—"} · ${kindLabel(f.kind, f.units)}`,
    f.hox ? "Homeowner's exemption" : null);
}

// A burned lot, in every mode: the fire, the address, and the tax its land still carries.
function burnedTip(f, region) {
  const lines = f.ex ? [exemptLabel(f.ex)] : [`${money(f.tax)} tax on value`, `Tax set in ${taxYear(f.by, { region })}`];
  return [h("strong", {}, burnedIn(f.burned)), h("span", {}, f.addr || "—"), ...lines.map((line) => h("span", {}, line))];
}

// The fact for `lead` in bold, then the feature's other facts `mode` shows, then the `after` lines.
function factsTip(table, f, region, mode, lead, ...after) {
  const hidden = hiddenProps(mode);
  const facts = Object.entries(table).filter(([prop]) => !hidden.has(prop))
    .map(([prop, fact]) => [prop, fact(f, region)]).filter(([, fact]) => fact);
  const leadAt = Math.max(0, facts.findIndex(([prop]) => prop === lead));
  const [value, words] = facts.splice(leadAt, 1)[0]?.[1] ?? ["—", ""];
  return [
    h("strong", {}, value, h("span", {}, words)),
    ...facts.map(([, [v, w]]) => h("span", {}, v + w)),
    ...after.filter(Boolean).map((line) => h("span", {}, line)),
  ];
}

// The active tract mode leads, then the tract's name and its other measures.
function tractTip(t, mode) {
  const line = (m) => `${m.label}: ${t[m.ok] ? m.format(t[m.prop]) : "too few to say"}`;
  const others = Object.entries(MODES)
    .filter(([key, m]) => key !== mode && m.source === "tracts" && m.prop in t)
    .map(([, m]) => h("span", {}, line(m)));
  return [h("strong", {}, line(MODES[mode])), h("span", {}, t.name), ...others];
}
