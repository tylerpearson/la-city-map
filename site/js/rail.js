// Side rail: the county-wide headline, the break by neighborhood, where the money would go, and
// the bill-by-year chart. Each section is left out when its data is missing.
import { h } from "./dom.js";
import { columnChart } from "./chart.js";
import { compactMoney, count, countWords } from "./format.js";
import { changed } from "./state.js";

export function createRail(root, { meta, revenue, fairness, store }) {
  const chart = h("div", {});
  const stat = headline(meta.totals);
  root.append(...[
    stat,
    neighborhoods(fairness),
    section("Where the money would go", moneySplit(meta.totals.gapLevy, revenue)),
    section("Typical tax on value, by year the tax was set", chart),
  ].filter(Boolean));

  const { billByYear } = meta;
  const drawChart = (state) => chart.replaceChildren(columnChart({
    title: "Median tax on value for single-family houses, by assessment base year",
    data: { labels: billByYear.labels.map(shortYears), values: billByYear.median,
      notes: billByYear.count.map((n) => `${count(n)} houses`) },
    selected: state.pinned ? billByYear.ranges.findIndex((r) => r[0] === state.pinned[0]) : null,
    onHover: (i) => store.set({ range: i == null ? store.get().pinned ?? null : billByYear.ranges[i] }),
    onSelect: (i) => store.set({ pinned: i == null ? null : billByYear.ranges[i],
      range: i == null ? null : billByYear.ranges[i] }),
  }));

  // With a block or address open, the county figure steps back to one small line.
  const fitStat = (state) => stat.classList.toggle("stat-small", Boolean(state.block || state.place));
  store.subscribe((state, prev) => {
    if (changed(state, prev, "pinned")) drawChart(state);
    if (changed(state, prev, "block", "place")) fitStat(state);
  });
  drawChart(store.get());
  fitStat(store.get());
}

// "≤1975" -> "≤’75", "1976–79" -> "’76–79": seven labels fit at 11px; decades stay whole.
const shortYears = (label) => label.replace(/^(≤?)19(\d\d)(?=–|$)/, "$1’$2");

// The county's yearly gap. It stays county-wide; the block panel carries local totals.
function headline(totals) {
  return h("div", { class: "stat" },
    h("div", { class: "stat-value" }, compactMoney(totals.gap)),
    h("div", { class: "stat-label" },
      `less tax a year than new buyers would pay, across LA County's ${countWords(totals.houses)} houses`));
}

// The 1% levy part of the county-wide break (meta.totals.gapLevy; voter-approved debt rates
// are left out) split the way the levy is (content/revenue.json). The split is county-wide, so
// it only ever applies to the county-wide total.
function moneySplit(total, revenue) {
  if (!revenue?.shares?.length || !(total > 0)) return null;
  const top = Math.max(...revenue.shares.map((s) => s.pct));
  return h("div", {},
    meterList(revenue.shares.map((s) => ({
      name: s.label, value: `~${compactMoney(total * s.pct / 100)}`, fill: (s.pct / top) * 100 }))),
    revenue.source ? h("a", { class: "rail-source", href: revenue.source.url },
      `Levy split: ${revenue.source.name.split(",")[0]}, ${revenue.fiscalYear}`) : null);
}

// Median break per house across neighborhood quintiles (data/fairness.json), by median
// household income or, when present, by share of owner households 65 and over.
const thousands = (v) => Math.round(v / 1000);
const VIEWS = [
  { key: "byIncome", tab: "Income", title: "Break per house by neighborhood income",
    label: (g) => `${thousands(g.from)}–${thousands(g.to)}k` }, // no "$", so five fit at 11px
  { key: "byOwnerAge", tab: "Owners 65+", title: "Break per house by share of owners 65+",
    label: (g) => `${Math.round(g.from)}–${Math.round(g.to)}%` },
];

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
      data: { labels: groups.map(view.label), values: groups.map((g) => g.breakMed),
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
