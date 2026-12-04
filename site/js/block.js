// "Same street, different bill": one side of a block. Two receipts set the standing houses with the
// lowest and highest tax per square foot against each other, each worked as taxable value × rate =
// tax on value, ÷ size, with the house's estimated worth below;
// the row below draws every house as a bar of its tax on value inside an outline of a new buyer's
// tax. A burned lot (pipeline/fire.py) keeps its place in the row and table, in ash, but is never
// compared. A table carries the same values.
import { houseColor } from "./scales.js";
import { scale } from "./legend.js";
import { money, newBuyerTax, worth, ratePct, gapWords, perSqft, times, taxYear, blockTitle, count } from "./format.js";
import { yearLabels } from "./regions.js";
import { h, s } from "./dom.js";

const houseNumber = (addr) => addr.split(" ")[0];
const rate = (x) => x.tax / x.sqft;
const built = (x) => `${x.yb ?? "—"}${x.remod ? " · remodeled" : ""}`;
const standing = (houses) => houses.filter((x) => !x.burned);

// `mode` is the parcel mode the bars are colored by (scales.houseMode). The row carries its own
// key, shown (app.css) only while the panel has the "needs-key" class: when the map's legend
// shows another scale.
// `region` is the block's own region (regions.js), whatever the map shows: its years word every
// year and the newcomer line's cutoffs, and its breaks color the row.
export function renderBlock(root, block, { onClose, focus, mode, region }) {
  const houses = block.houses.filter(Boolean);
  const pair = receiptPair(houses);
  const year = (by, short) => taxYear(by, { short, region });

  const view = h("div", { class: "block-view" });
  const body = h("div", { class: "block-body" }, receipts(pair, year), view);
  const tabs = ["Row", "Table"].map((label) => h("button", { onclick: () => show(label) }, label));
  const show = (label) => {
    tabs.forEach((t) => t.setAttribute("aria-pressed", String(t.textContent === label)));
    if (label === "Row") {
      const wrap = h("div", { class: "row-wrap" });
      const key = scale(mode, "parcels", region, { titled: true, burned: houses.some((x) => x.burned) });
      view.replaceChildren(h("div", { class: "row-key" }, key), wrap);
      drawRow(wrap, houses, { pair, focus, mode, region, year });
    } else {
      view.replaceChildren(houseTable(houses, focus, year));
    }
  };

  root.dataset.view = "block";
  root.replaceChildren(
    h("header", { class: "block-head" },
      h("div", {}, h("h2", {}, blockTitle(block)), headLines(block, houses, region)),
      h("div", { class: "seg view", role: "group", "aria-label": "Show houses as" }, tabs),
      h("button", { class: "close", "aria-label": "Close", onclick: onClose }, "×")),
    ...[yourHouse(houses, focus, year)].filter(Boolean),
    body
  );
  root.classList.toggle("has-focus", houses.some((x) => x.addr === focus));
  show("Row");
}

// The lines under the block's title: where it is (its area, pipeline/areas.py), then its figures.
// Lines a block has nothing for are left out.
export function headLines(block, houses, region) {
  return [
    block.area ? h("p", { class: "area" }, block.area) : null,
    burnedLine(houses),
    blockGap(houses),
    newcomerLine(block, region),
  ].filter(Boolean);
}

// "9 of 12 burned in the Eaton fire", on a block with burned lots.
function burnedLine(houses) {
  const burned = houses.filter((x) => x.burned);
  if (!burned.length) return null;
  const fires = [...new Set(burned.map((x) => x.burned))];
  const where = fires.length > 1 ? `the ${fires.join(" and ")} fires` : `the ${fires[0]} fire`;
  return h("p", { class: "range" }, `${burned.length} of ${houses.length}`, h("span", {}, ` burned in ${where}`));
}

// How much less the block's standing houses pay a year than new buyers of the same houses would.
function blockGap(houses) {
  const priced = houses.filter((x) => x.mktTax != null);
  if (!priced.length) return null;
  const gap = priced.reduce((sum, x) => sum + x.mktTax - x.tax, 0);
  const [amount, words] = gapWords(gap, "new buyers");
  return h("p", { class: "range" }, amount, h("span", {}, words && ` a year${words}`));
}

// The block's newcomer premium (pipeline/blocks.py), on blocks that have one: the median tax per
// sq ft of houses bought since the region's recentSaleFrom against that of houses with tax set
// before its preYear. In dollars, so it never reads as a second N× beside the receipts'.
function newcomerLine(block, region) {
  if (block.premium == null) return null;
  const { new: since, old: before } = block.premium;
  return h("p", { class: "range" }, h("span", {}, `Tax set since ${region.recentSaleFrom}: `), perSqft(since),
    h("span", {}, ` per sq ft; ${yearLabels(region).pre}: `), perSqft(before));
}

// The pair the receipts compare: the lowest and highest tax per square foot among the block's
// standing houses, so a big house is never set against a small one on size alone. `ratio` is how
// many times more the higher one pays per square foot. With fewer than two sized houses, the
// lowest and highest bills, with no multiple. A house whose size on record is left out (no
// `tpsf`), or with no tax on its value (see receipt), is not compared. Null with
// fewer than two standing houses: burned lots are never compared.
export function receiptPair(houses) {
  const up = standing(houses);
  if (up.length < 2) return null;
  const sized = up.filter((x) => x.tpsf != null && x.tax > 0 && x.sqft > 0).sort((a, b) => rate(a) - rate(b));
  if (sized.length >= 2) {
    const low = sized[0];
    const high = sized.at(-1);
    return { low, high, ratio: rate(low) > 0 ? rate(high) / rate(low) : null };
  }
  const byTax = up.toSorted((a, b) => a.tax - b.tax);
  return { low: byTax[0], high: byTax.at(-1), ratio: null };
}

// One receipt works the sum the multiple compares: taxable value × rate = tax on value, ÷ size =
// tax per square foot. The rate is the house's own, tax ÷ taxable value, shown to as many decimals
// as the sum needs to check to the dollar; a house with no tax on its value (a rate area that lists
// no rate, or a value of a few dollars) has no sum to work. Below the total, the house's estimated
// worth (pipeline/parcels.py MarketEstimator), rounded; a house with none has no such line. `year`
// words a base year (taxYear).
export function receipt(x, year) {
  const line = (k, v, cls = "line") => h("div", { class: cls }, h("span", {}, k), h("span", {}, v));
  const valued = x.tv > 0 && x.tax > 0;
  // The shadow sits on the outer box: the torn-edge mask on the paper would clip it.
  return h("article", { class: "receipt" }, h("div", { class: "paper" },
    h("h3", {}, x.addr),
    line("Tax set in", year(x.by, true)),
    valued ? line("Taxable value", money(x.tv)) : null,
    valued ? line("× Rate", ratePct(x.tax, x.tv)) : null,
    line(valued ? "= Tax on value" : "Tax on value", money(x.tax)),
    line("÷ Size", `${count(x.sqft)} sq ft`),
    h("div", { class: "total" },
      h("span", {}, "= Per sq ft"),
      h("strong", {}, x.tpsf != null && x.sqft > 0 ? perSqft(rate(x)) : "—")),
    x.mkt != null && !x.nq && !x.burned ? line("Est. worth", worth(x), "est") : null));
}

function receipts(pair, year) {
  if (!pair) return null;
  const { low, high, ratio } = pair;
  return h("div", { class: "receipts" },
    receipt(low, year),
    ratio != null && low !== high ? h("div", { class: "times" }, times(ratio), h("span", {}, "more per sq ft")) : null,
    low !== high ? receipt(high, year) : null);
}

// The searched house against its block: its tax, the typical tax of the block's standing houses
// (none when every house burned), a new buyer's tax.
function yourHouse(houses, focus, year) {
  const mine = houses.find((x) => x.addr === focus);
  if (!mine) return null;
  const taxes = standing(houses).map((x) => x.tax).sort((a, b) => a - b);
  const mid = taxes.length % 2 ? taxes[(taxes.length - 1) / 2]
    : Math.round((taxes[taxes.length / 2 - 1] + taxes[taxes.length / 2]) / 2);
  const fig = (label, value) => h("div", { class: "fig" }, h("span", {}, label), h("strong", {}, value));
  return h("div", { class: "yours" },
    h("div", { class: "yours-addr" }, mine.addr),
    fig("Tax on value", money(mine.tax)),
    fig("Tax set in", year(mine.by)),
    taxes.length ? fig("Block typical", money(mid)) : null,
    fig("New buyer would pay", newBuyerTax(mine)));
}

// `hox` is left out when false.
const exemption = (x) => (x.hox ? "Yes" : "No");

// Clean axis steps so ticks read 0 / 10K / 20K.
function ticksFor(max) {
  const steps = [500, 1000, 2000, 2500, 5000, 10000, 20000, 25000, 50000, 100000];
  const step = steps.find((st) => max / st <= 4) ?? steps.at(-1);
  const out = [];
  for (let v = step; v <= max; v += step) out.push(v);
  return out;
}

const axisLabel = (v, top) => (top >= 10000 ? `$${v / 1000}k` : money(v));

// Bar with a 3px rounded data-end and a square base.
function barPath(x, y, w, hgt) {
  const r = Math.min(3, w / 2, hgt);
  return `M${x} ${y + hgt}V${y + r}Q${x} ${y} ${x + r} ${y}H${x + w - r}Q${x + w} ${y} ${x + w} ${y + r}V${y + hgt}Z`;
}

// Each house is a small base with its tax on value as a bar standing on it, colored by the mode.
// A new buyer's tax is an outline of the same width, so the break is the empty part of the box.
function drawRow(wrap, houses, { pair, focus, mode, region, year }) {
  const AXIS = 40;
  const END = 16; // room past the last house for its value label
  const MIN_SLOT = 44;
  // Fit the panel; scroll only when houses would get narrower than MIN_SLOT.
  const W = Math.max(wrap.clientWidth - 24, AXIS + houses.length * MIN_SLOT + END);
  const H = Math.max(150, wrap.clientHeight);
  const ground = H - 24;
  const barBase = ground - 10; // top of the house base each bar stands on
  const barMax = barBase - 22; // room for a value label over the tallest bar
  const maxVal = Math.max(1, ...houses.map((x) => Math.max(x.tax ?? 0, x.mktTax ?? 0)));
  const y = (v) => barBase - (v / maxVal) * barMax;

  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, class: "row", role: "group",
    "aria-label": `Tax on value for ${houses.length} houses` });
  const tip = h("div", { class: "tip", hidden: true });
  wrap.append(tip, svg);

  // hairline value grid behind the bars
  const ticks = ticksFor(maxVal);
  const top = ticks.at(-1) ?? 0;
  for (const v of ticks) {
    svg.append(
      s("line", { x1: AXIS, x2: W, y1: y(v), y2: y(v), class: "grid" }),
      s("text", { x: AXIS - 6, y: y(v) + 4, class: "tick" }, axisLabel(v, top))
    );
  }
  svg.append(s("line", { x1: 0, x2: W, y1: ground, y2: ground, class: "ground" }));

  const slot = (W - AXIS - END) / houses.length;
  const bw = Math.min(40, slot * 0.64);

  houses.forEach((house, i) => {
    const cx = AXIS + slot * i + slot / 2;
    const bx = cx - bw / 2;
    const tax = house.tax ?? 0;
    const labeled = house === pair?.low || house === pair?.high || house.addr === focus;

    const g = s("g", { class: house.addr === focus ? "house focus" : "house", tabindex: 0,
      "aria-label": `${house.addr}, ${money(house.tax)} tax on value` },
      s("rect", { x: bx - 3, y: barBase, width: bw + 6, height: ground - barBase, rx: 1.5, class: "base" }),
      s("path", { d: barPath(bx, y(tax), bw, Math.max(2, barBase - y(tax))), class: "bar",
        fill: houseColor(mode, house, region) }),
      house.mktTax ? s("path", { d: barPath(bx, y(house.mktTax), bw, barBase - y(house.mktTax)), class: "ghost" }) : null,
      labeled ? s("text", { x: cx, y: y(tax) - 6, class: "val" }, money(house.tax)) : null,
      s("text", { x: cx, y: ground + 16, class: "num" }, houseNumber(house.addr)),
      house.addr === focus ? s("circle", { cx, cy: ground + 21, r: 2, class: "pin" }) : null,
      s("rect", { x: AXIS + slot * i, y: 0, width: slot, height: H, class: "hit" }) // generous hit target
    );
    svg.append(g);

    const showTip = (evt) => {
      tip.replaceChildren(...tooltip(house, year));
      tip.hidden = false;
      const r = wrap.getBoundingClientRect();
      const px = (evt.clientX ?? r.left + cx - wrap.scrollLeft) - r.left + wrap.scrollLeft;
      // Right of the pointer in the left half of the view, left of it in the right half.
      const flip = px > wrap.scrollLeft + wrap.clientWidth / 2;
      tip.style.left = `${flip ? px - 14 - tip.offsetWidth : px + 14}px`;
      g.classList.add("on");
    };
    const hideTip = () => {
      tip.hidden = true;
      g.classList.remove("on");
    };
    g.addEventListener("pointermove", showTip);
    g.addEventListener("focus", showTip);
    g.addEventListener("pointerleave", hideTip);
    g.addEventListener("blur", hideTip);
  });
}

// Value leads, label follows.
function tooltip(house, year) {
  const row = (k, v) => [h("dt", {}, k), h("dd", {}, v)];
  return [
    h("div", { class: "tip-value" }, money(house.tax), h("span", {}, " tax on value")),
    h("div", { class: "tip-label" }, house.addr),
    h("dl", {},
      row("Tax set in", year(house.by)),
      row("New buyer's tax", newBuyerTax(house)),
      row("Share of new buyer's tax", house.share != null ? `${house.share}%` : "—"),
      row("Per sq ft", house.tpsf != null ? perSqft(house.tpsf) : "—")),
  ];
}

export function houseTable(houses, focus, year) {
  const cols = ["Address", "Taxable value", "Tax on value", "Est. worth", "New buyer's tax", "Tax set in", "Built", "Sq ft",
    "Homeowner's exemption"];
  return h("div", { class: "table-wrap" },
    h("table", {},
      h("thead", {}, h("tr", {}, cols.map((c) => h("th", { scope: "col" }, c)))),
      h("tbody", {}, houses.map((x) =>
        h("tr", { class: x.addr === focus ? "focus" : null },
          h("th", { scope: "row" }, x.addr),
          h("td", {}, money(x.tv)),
          h("td", {}, money(x.tax)),
          h("td", {}, worth(x)),
          h("td", {}, newBuyerTax(x)),
          h("td", {}, year(x.by)),
          h("td", {}, built(x)),
          h("td", {}, x.sqft ? count(x.sqft) : "—"),
          h("td", {}, exemption(x)))))));
}
