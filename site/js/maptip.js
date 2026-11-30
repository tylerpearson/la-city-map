// Map tooltip content for a hovered parcel or Census tract. The active mode's value leads; the
// rest follow as quieter lines.
import { MODES } from "./scales.js";
import { money, gapWords, kindLabel } from "./format.js";
import { h } from "./dom.js";

// Each parcel fact as [value, words after it], or null when the parcel lacks it.
const PARCEL_FACTS = {
  tax: (p) => (p.tax == null ? null : [money(p.tax), " a year"]),
  by: (p) => (p.by == null ? null : [`Tax set in ${MODES.year.format(p.by)}`, ""]),
  gap: (p) => (p.gap == null ? null : gapWords(p.gap)),
  tpsf: (p) => (p.tpsf == null ? null : [MODES.tpsf.format(p.tpsf), " tax per sq ft"]),
};

export function tipContent(f, mode) {
  return f.type === "tract" ? tractTip(f, mode) : parcelTip(f, mode);
}

function parcelTip(p, mode) {
  if (p.ex) return [h("strong", {}, p.addr || "—"), h("span", {}, "Exempt")];
  const facts = Object.entries(PARCEL_FACTS).map(([prop, fact]) => [prop, fact(p)]).filter(([, f]) => f);
  const leadAt = Math.max(0, facts.findIndex(([prop]) => prop === MODES[mode].prop));
  const [value, words] = facts.splice(leadAt, 1)[0]?.[1] ?? ["—", ""];
  return [
    h("strong", {}, value, h("span", {}, words)),
    ...facts.map(([, [v, w]]) => h("span", {}, v + w)),
    h("span", {}, `${p.addr || "—"} · ${kindLabel(p.kind, p.units)}`),
    p.oo ? h("span", {}, "Owner lives here") : null,
  ].filter(Boolean);
}

// The active tract mode leads, then the tract's name and its other measures.
function tractTip(t, mode) {
  const line = (m) => `${m.label}: ${t[m.ok] ? m.format(t[m.prop]) : "too few to say"}`;
  const others = Object.entries(MODES)
    .filter(([key, m]) => key !== mode && m.source === "tracts" && m.prop in t)
    .map(([, m]) => h("span", {}, line(m)));
  return [h("strong", {}, line(MODES[mode])), h("span", {}, t.name), ...others];
}
