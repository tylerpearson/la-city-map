// Side rail: the area-wide headline, who gets the break, the break by neighborhood, where the
// money would go, bill-by-year chart, property-kind meters, other states and history. Each
// section is left out when its data is missing.
import { h } from "./dom.js";
import { columnChart } from "./chart.js";
import { compactMoney, count } from "./format.js";
import { changed } from "./state.js";

export function createRail(root, { meta, history, states, revenue, fairness, store }) {
  const chart = h("div", {});
  const kinds = h("div", { class: "meters" });
  root.append(...[
    headline(meta),
    section("Who gets the break", whoGetsBreak(meta.breakdown)),
    neighborhoods(fairness),
    section("Where the money would go", moneySplit(meta.totals.gapLevy, revenue)),
    section("Typical house tax, by year the tax was set", chart),
    section("Tax set before 1990", kinds),
    section("These houses' yearly tax at other states' rates", otherStates(meta.totals, states)),
    section("How Prop 13 got here", history?.length ? timeline(history) : null),
  ].filter(Boolean));

  const { billByYear, byKind } = meta;
  const drawChart = (state) => chart.replaceChildren(columnChart({
    title: "Median yearly tax for single-family houses, by assessment base year",
    data: { labels: billByYear.labels, values: billByYear.median,
      notes: billByYear.count.map((n) => `${count(n)} houses`) },
    selected: state.pinned ? billByYear.ranges.findIndex((r) => r[0] === state.pinned[0]) : null,
    onHover: (i) => store.set({ range: i == null ? store.get().pinned ?? null : billByYear.ranges[i] }),
    onSelect: (i) => store.set({ pinned: i == null ? null : billByYear.ranges[i],
      range: i == null ? null : billByYear.ranges[i] }),
  }));

  const drawKinds = (state) => kinds.replaceChildren(...Object.entries(byKind).map(([key, k]) =>
    h("button", { class: `meter${state.kind === key ? " sel" : ""}`, "aria-pressed": String(state.kind === key),
      onclick: () => store.set({ kind: state.kind === key ? null : key }) },
      h("span", { class: "meter-name" }, k.label),
      h("span", { class: "meter-track" }, h("span", { class: "meter-fill", style: `width:${k.pre1990Pct}%` })),
      h("span", { class: "meter-value" }, `${k.pre1990Pct}%`))));

  store.subscribe((state, prev) => {
    if (changed(state, prev, "pinned")) drawChart(state);
    if (changed(state, prev, "kind")) drawKinds(state);
  });
  drawChart(store.get());
  drawKinds(store.get());
}

// The whole area's yearly gap. It stays area-wide; the block panel carries local totals.
function headline({ totals, area }) {
  return h("div", { class: "stat" },
    h("div", { class: "stat-value" }, compactMoney(totals.gap)),
    h("div", { class: "stat-label" },
      `less tax a year under Prop 13 than new buyers would pay · ${count(totals.houses)} houses · ${area.name}`));
}

const pct = (part, whole) => Math.round((part / whole) * 100);

// Share of the summed break going to houses the owner doesn't live in (meta.breakdown).
function whoGetsBreak(breakdown) {
  const { ownerOccupied, notOwnerOccupied } = breakdown ?? {};
  if (!ownerOccupied || !notOwnerOccupied) return null;
  const whole = ownerOccupied.gap + notOwnerOccupied.gap;
  if (!(whole > 0)) return null;
  const row = (name, part) => ({ name, value: `${pct(part, whole)}%`, fill: pct(part, whole) });
  return meterList([
    row("Owner doesn't live there", notOwnerOccupied.gap),
  ].filter(Boolean));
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
    label: (g) => `$${thousands(g.from)}–${thousands(g.to)}k` },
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

// Area houses' actual Prop 13 bill against their estimated market value times each other
// state's average effective rate (statewide averages, so an illustration rather than a bill).
// California's own average already reflects Prop 13, so it is left out.
function otherStates(totals, data) {
  if (!data?.states?.length) return null;
  const { states, source } = data;
  const rows = [{ name: "Paid now (Prop 13)", value: totals.paid, actual: true },
    ...states.filter((st) => st.code !== "CA")
      .map((st) => ({ name: `${st.name} ${st.ratePct.toFixed(2)}%`, value: totals.marketValue * st.ratePct / 100, cap: st.cap }))]
    .sort((a, b) => b.value - a.value);
  const max = rows[0].value;
  return h("div", { class: "bars" },
    rows.map((r) => h("div", { class: `bar-row${r.actual ? " actual" : ""}`, title: r.cap ?? "" },
      h("span", { class: "bar-name" }, r.name),
      h("span", { class: "bar-track" }, h("span", { class: "bar-fill", style: `width:${(r.value / max) * 100}%` })),
      h("span", { class: "bar-value" }, compactMoney(r.value)))),
    h("a", { class: "rail-source", href: source.url }, `Average effective rates: ${source.name.split(",")[0]}, ${source.year}`));
}

// Read-only meter rows: name, bar, value. `fill` is the bar's width in percent.
function meterList(rows) {
  return h("div", { class: "meters static" }, rows.map((r) =>
    h("div", { class: "meter" },
      h("span", { class: "meter-name" }, r.name),
      h("span", { class: "meter-track" }, h("span", { class: "meter-fill", style: `width:${r.fill}%` })),
      h("span", { class: "meter-value" }, r.value))));
}

function section(title, body) {
  return body ? h("section", { class: "rail-section" }, h("h3", {}, title), body) : null;
}

function timeline(items) {
  return h("ol", { class: "timeline" }, items.map((it) =>
    h("li", {},
      h("span", { class: "tl-year" }, String(it.year)),
      h("div", {}, h("strong", {}, it.title), h("p", {}, it.text)))));
}
