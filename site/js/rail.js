// Side rail, for the region in view (store.region): its headline, the break by neighborhood,
// where the money would go, and the bill-by-year chart. Each section is left out when its data
// is missing. `regions` is regions.js's createRegions result.
import { h } from "./dom.js";
import { columnChart } from "./chart.js";
import { compactMoney, count, countWords } from "./format.js";
import { changed } from "./state.js";

export function createRail(root, { regions, store }) {
  let chart;
  let stat;
  let drawChart;
  const drawRegion = (state) => {
    const region = regions.get(state.region);
    const estimated = region.baseYearEstimated;
    chart = h("div", {});
    stat = headline(region);
    root.replaceChildren(...[
      stat,
      neighborhoods(region.fairness),
      section("Where the money would go", moneySplit(region.totals.gapLevy, region.revenue)),
      section(`Typical tax on value, by ${estimated ? "estimated " : ""}year the tax was set`, chart),
    ].filter(Boolean));
    drawChart = chartOf(region, chart, store);
    drawChart(state);
    fitStat(state);
  };

  // With a block or address open, the region's figure steps back to one small line.
  const fitStat = (state) => stat.classList.toggle("stat-small", Boolean(state.block || state.place));
  store.subscribe((state, prev) => {
    if (changed(state, prev, "region")) return drawRegion(state);
    if (changed(state, prev, "pinned")) drawChart(state);
    if (changed(state, prev, "block", "place")) fitStat(state);
  });
  drawRegion(store.get());
}

// Draws the region's bill-by-year chart into `chart` for a state; hovering and pinning a column
// highlight its years on the map.
function chartOf({ billByYear, baseYearEstimated }, chart, store) {
  return (state) => chart.replaceChildren(columnChart({
    title: `Median tax on value for single-family houses, by ${baseYearEstimated ? "estimated " : ""}assessment base year`,
    data: { labels: billByYear.labels.map(shortYears), values: billByYear.median,
      notes: billByYear.count.map((n) => `${count(n)} houses`) },
    selected: state.pinned ? billByYear.ranges.findIndex((r) => r[0] === state.pinned[0]) : null,
    onHover: (i) => store.set({ range: i == null ? store.get().pinned ?? null : billByYear.ranges[i] }),
    onSelect: (i) => store.set({ pinned: i == null ? null : billByYear.ranges[i],
      range: i == null ? null : billByYear.ranges[i] }),
  }));
}

// "≤1975" -> "≤’75", "1976–79" -> "’76–79", "2008–11" -> "’08–11", "2023+" -> "’23+": six or seven
// labels fit at 11px. Decades ("1980s", "2020s") stay whole.
export const shortYears = (label) => label.replace(/^(≤?)(?:19|20)(\d\d)(?=–|\+|$)/, "$1’$2");

// The region's yearly gap. It stays region-wide; the block panel carries local totals.
function headline({ name, totals }) {
  return h("div", { class: "stat" },
    h("div", { class: "stat-value" }, compactMoney(totals.gap)),
    h("div", { class: "stat-label" },
      `less tax a year than new buyers would pay, across ${name}'s ${countWords(totals.houses)} houses`));
}

// The 1% levy part of the region-wide break (totals.gapLevy; voter-approved debt rates are left
// out) split the way the levy is (content/<id>/revenue.json). The split is region-wide, so it
// only ever applies to the region-wide total.
function moneySplit(total, revenue) {
  if (!revenue?.shares?.length || !(total > 0)) return null;
  const top = Math.max(...revenue.shares.map((s) => s.pct));
  return h("div", {},
    meterList(revenue.shares.map((s) => ({
      name: s.label, value: `~${compactMoney(total * s.pct / 100)}`, fill: (s.pct / top) * 100 }))),
    revenue.source ? h("a", { class: "rail-source", href: revenue.source.url }, levySource(revenue)) : null);
}

// The split's source line: its publisher, then its fiscal year when the source names one.
export function levySource({ source, fiscalYear }) {
  return [`Levy split: ${source.name.split(",")[0]}`, fiscalYear].filter(Boolean).join(", ");
}

// Median break per house across neighborhood quintiles (data/fairness.json), by median
// household income or, when present, by share of owner households 65 and over.
// The axis marks the bounds between groups (the midpoint of one group's top and the next one's
// bottom), so a region's widest brackets still fit under five columns.
const thousands = (v) => Math.round(v / 1000);
const VIEWS = [
  { key: "byIncome", tab: "Income", title: "Break per house by neighborhood income",
    label: (g) => `$${thousands(g.from)}–${thousands(g.to)}k`, edge: (v) => `${thousands(v)}k` },
  { key: "byOwnerAge", tab: "Owners 65+", title: "Break per house by share of owners 65+",
    label: (g) => `${Math.round(g.from)}–${Math.round(g.to)}%`, edge: (v) => `${Math.round(v)}%` },
];

export function groupEdges(groups) {
  return [groups[0].from, ...groups.slice(1).map((g, i) => (groups[i].to + g.from) / 2), groups.at(-1).to];
}

function neighborhoods(fairness) {
  const views = VIEWS.filter((v) => fairness?.[v.key]?.length);
  if (!views.length) return null;
  const heading = h("h3", {});
  const body = h("div", {});
  const tabs = views.length > 1 ? h("div", { class: "seg", role: "group", "aria-label": "Group neighborhoods by" }) : null;
  const show = (view) => {
    const groups = fairness[view.key];
    heading.textContent = view.title;
    tabs?.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.key === view.key)));
    body.replaceChildren(columnChart({
      title: view.title,
      data: { labels: groups.map(view.label), edges: groupEdges(groups).map(view.edge),
        values: groups.map((g) => g.breakMed),
        notes: groups.map((g) => `${count(g.houses)} houses`) },
    }));
  };
  tabs?.append(...views.map((v) => h("button", { "data-key": v.key, onclick: () => show(v) }, v.tab)));
  show(views[0]);
  return h("section", { class: "rail-section" }, heading, tabs, body);
}

// Read-only meter rows: name, bar, value. `fill` is the bar's width in percent.
function meterList(rows) {
  return h("div", { class: "meters" }, rows.map((r) =>
    h("div", { class: "meter" },
      h("span", { class: "meter-name" }, r.name),
      h("span", { class: "meter-track" }, h("span", { class: "meter-fill", style: `width:${r.fill}%` })),
      h("span", { class: "meter-value" }, r.value))));
}

function section(title, body) {
  return body ? h("section", { class: "rail-section" }, h("h3", {}, title), body) : null;
}
