// Map tooltip content for a hovered parcel, grid cell or Census tract. The active mode's value
// leads; the rest follow as quieter lines.
import { MODES, scaleFor } from "./scales.js";
import { money, gapWords, kindLabel, estimate, count } from "./format.js";
import { h } from "./dom.js";

// Each parcel fact as [value, words after it], or null when the parcel lacks it.
const PARCEL_FACTS = {
  tax: (p) => (p.tax == null ? null : [money(p.tax), " tax on value"]),
  by: (p) => (p.by == null ? null : [`Tax set in ${MODES.year.format(p.by)}`, ""]),
  gap: (p) => (p.gap != null ? gapWords(p.gap) : p.nq ? ["Not estimated", ""] : null),
  tpsf: (p) => (p.tpsf == null ? null : [MODES.tpsf.format(p.tpsf), " tax per sq ft"]),
};

// A cell summarizes the parcels in it, by the props pipeline/grid.py writes.
const CELL_FACTS = {
  gap: (c) => (c.gap == null ? null : [estimate(c.gap), " typical break per house"]),
  pre: (c) => (c.pre == null ? null : [`${c.pre}%`, " tax set before 1990"]),
  tpsf: (c) => (c.tpsf == null ? null : [MODES.tpsf.format(c.tpsf), " typical tax per sq ft"]),
};

export function tipContent(f, mode) {
  if (f.type === "tract") return tractTip(f, mode);
  if (f.type === "cell") return factsTip(CELL_FACTS, f, scaleFor(mode, "cells").prop, `${count(f.n)} parcels`);
  if (f.ex) return [h("strong", {}, f.addr || "—"), h("span", {}, "Exempt")];
  return factsTip(PARCEL_FACTS, f, MODES[mode].prop, `${f.addr || "—"} · ${kindLabel(f.kind, f.units)}`,
    f.hox ? "Homeowner's exemption" : null);
}

// The fact for `lead` in bold, then the feature's other facts, then the `after` lines.
function factsTip(table, f, lead, ...after) {
  const facts = Object.entries(table).map(([prop, fact]) => [prop, fact(f)]).filter(([, fact]) => fact);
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
