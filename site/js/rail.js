// Side rail: area total, bill-by-year chart, property-kind meters, history, links.
import { h } from "./dom.js";
import { columnChart } from "./chart.js";
import { compactMoney, count } from "./format.js";
import { changed } from "./state.js";

export function createRail(root, { meta, history, states, store }) {
  const total = h("div", { class: "stat" });
  const chart = h("div", {});
  const kinds = h("div", { class: "meters" });
  root.append(
    total,
    section("Typical house tax, by year the tax was set", chart),
    section("Tax set before 1990", kinds),
    states ? section("These houses' yearly tax at other states' rates", otherStates(meta.totals, states)) : null,
    history?.length ? section("How Prop 13 got here", timeline(history)) : null,
    h("nav", { class: "rail-links" },
      h("a", { href: "prop13.html" }, "What is Prop 13?"),
      h("a", { href: "method.html" }, "Method"))
  );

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

  return {
    // Total gap for houses in view; the whole-area figure when nothing narrower is known.
    setTotal(view, label) {
      const t = view ?? { gap: meta.totals.gap, houses: meta.totals.houses };
      total.replaceChildren(
        h("div", { class: "stat-value" }, compactMoney(t.gap)),
        h("div", { class: "stat-label" }, `less tax a year than new buyers would pay · ${count(t.houses)} houses · ${label}`));
    },
  };
}

// Area houses' actual Prop 13 bill against their estimated market value times each state's
// average effective rate (statewide averages, so an illustration rather than a bill).
function otherStates(totals, { states, source }) {
  const rows = [{ name: "California (Prop 13)", value: totals.paid, actual: true },
    ...states.map((st) => ({ name: `${st.name} ${st.ratePct.toFixed(2)}%`, value: totals.marketValue * st.ratePct / 100, cap: st.cap }))]
    .sort((a, b) => b.value - a.value);
  const max = rows[0].value;
  return h("div", { class: "bars" },
    rows.map((r) => h("div", { class: `bar-row${r.actual ? " actual" : ""}`, title: r.cap ?? "" },
      h("span", { class: "bar-name" }, r.name),
      h("span", { class: "bar-track" }, h("span", { class: "bar-fill", style: `width:${(r.value / max) * 100}%` })),
      h("span", { class: "bar-value" }, compactMoney(r.value)))),
    h("a", { class: "bar-source", href: source.url }, `Average effective rates: ${source.name.split(",")[0]}, ${source.year}`));
}

function section(title, body) {
  return h("section", { class: "rail-section" }, h("h3", {}, title), body);
}

function timeline(items) {
  return h("ol", { class: "timeline" }, items.map((it) =>
    h("li", {},
      h("span", { class: "tl-year" }, String(it.year)),
      h("div", {}, h("strong", {}, it.title), h("p", {}, it.text)))));
}
