// "Same street, different bill": one side of a block. Two receipts set the houses with the lowest
// and highest tax per square foot against each other; the row draws every house with a bar for
// its yearly tax and a tick for a new buyer's tax (the tax at today's value). A table carries the
// same values.
import { colorFor, MODES, RAMP } from "./scales.js";
import { money, estimate, gapWords, perSqft, times, taxYear, blockTitle, count } from "./format.js";
import { h, s } from "./dom.js";

const houseNumber = (addr) => addr.split(" ")[0];
const rate = (x) => x.tax / x.sqft;
const built = (x) => `${x.yb ?? "—"}${x.remod ? " · remodeled" : ""}`;

// `mode` is the parcel mode the houses are colored by (scales.houseMode).
export function renderBlock(root, block, { onClose, onHover, focus, mode, compare = [] }) {
  const houses = block.houses.filter(Boolean);
  const pair = receiptPair(houses);

  const view = h("div", { class: "block-view" });
  const body = h("div", { class: "block-body" }, receipts(pair), view);
  const tabs = ["Row", "Table"].map((label) =>
    h("button", { role: "tab", "aria-selected": String(label === "Row"), onclick: () => show(label) }, label)
  );
  const show = (label) => {
    tabs.forEach((t) => t.setAttribute("aria-selected", String(t.textContent === label)));
    if (label === "Row") {
      const wrap = h("div", { class: "row-wrap" });
      view.replaceChildren(wrap, rowLegend(mode));
      drawRow(wrap, houses, { pair, focus, mode, compare }, onHover);
    } else {
      view.replaceChildren(houseTable(houses, focus));
    }
  };

  root.dataset.view = "block";
  root.replaceChildren(
    h("header", { class: "block-head" },
      h("div", {},
        h("h2", {}, blockTitle(block)),
        blockGap(houses)),
      h("div", { class: "seg view", role: "tablist" }, tabs),
      h("button", { class: "close", "aria-label": "Close", onclick: onClose }, "×")),
    ...[yourHouse(houses, focus)].filter(Boolean),
    body
  );
  root.classList.toggle("has-focus", houses.some((x) => x.addr === focus));
  show("Row");
}

// How much less the block's houses pay a year than new buyers of the same houses would.
function blockGap(houses) {
  const priced = houses.filter((x) => x.mktTax != null);
  if (!priced.length) return null;
  const gap = priced.reduce((sum, x) => sum + x.mktTax - x.tax, 0);
  const [amount, words] = gapWords(gap, "new buyers");
  return h("p", { class: "range" }, amount, h("span", {}, words && ` a year${words}`));
}

// The pair the receipts compare: the lowest and highest tax per square foot on the block, so a
// big house is never set against a small one on size alone. `ratio` is how many times more the
// higher one pays per square foot. With fewer than two sized houses, the lowest and highest
// bills, with no multiple.
export function receiptPair(houses) {
  const sized = houses.filter((x) => x.tax != null && x.sqft > 0).sort((a, b) => rate(a) - rate(b));
  if (sized.length >= 2) {
    const low = sized[0];
    const high = sized.at(-1);
    return { low, high, ratio: rate(low) > 0 ? rate(high) / rate(low) : null };
  }
  const byTax = [...houses].sort((a, b) => a.tax - b.tax);
  return { low: byTax[0], high: byTax.at(-1), ratio: null };
}

function receipts({ low, high, ratio }) {
  const line = (k, v) => h("div", { class: "line" }, h("span", {}, k), h("span", {}, v));
  // The shadow sits on the outer box: the torn-edge mask on the paper would clip it.
  const receipt = (x) => h("article", { class: "receipt" }, h("div", { class: "paper" },
    h("h3", {}, x.addr),
    line("Tax set in", taxYear(x.by, { short: true })),
    line("Size", `${count(x.sqft)} sq ft`),
    line("Per sq ft", x.sqft > 0 ? perSqft(rate(x)) : "—"),
    h("div", { class: "total" }, h("span", {}, "Yearly tax"), h("strong", {}, money(x.tax)))));
  return h("div", { class: "receipts" },
    receipt(low),
    ratio != null && low !== high ? h("div", { class: "times" }, times(ratio), h("span", {}, " more per sq ft")) : null,
    low !== high ? receipt(high) : null);
}

// The searched house against its block: its tax, the block's typical tax, a new buyer's tax.
function yourHouse(houses, focus) {
  const mine = houses.find((x) => x.addr === focus);
  if (!mine) return null;
  const taxes = houses.map((x) => x.tax).sort((a, b) => a - b);
  const mid = taxes.length % 2 ? taxes[(taxes.length - 1) / 2]
    : Math.round((taxes[taxes.length / 2 - 1] + taxes[taxes.length / 2]) / 2);
  const fig = (label, value) => h("div", { class: "fig" }, h("span", {}, label), h("strong", {}, value));
  return h("div", { class: "yours" },
    h("div", { class: "yours-addr" }, mine.addr),
    fig("Pays now", money(mine.tax)),
    fig("Tax set in", taxYear(mine.by)),
    fig("Block typical", money(mid)),
    fig("New buyer would pay", estimate(mine.mktTax)));
}

// `oo` is left out when false.
const ownerLives = (x) => (x.oo ? "Yes" : "No");

// Clean axis steps so ticks read 0 / 10K / 20K.
function ticksFor(max) {
  const steps = [500, 1000, 2000, 2500, 5000, 10000, 20000, 25000, 50000, 100000];
  const step = steps.find((st) => max / st <= 4) ?? steps.at(-1);
  const out = [];
  for (let v = step; v <= max; v += step) out.push(v);
  return out;
}

const axisLabel = (v, top) => (top >= 10000 ? `$${v / 1000}k` : money(v));

// Bar with a 4px rounded data-end and a square base.
function barPath(x, y, w, hgt) {
  const r = Math.min(4, w / 2, hgt);
  return `M${x} ${y + hgt}V${y + r}Q${x} ${y} ${x + r} ${y}H${x + w - r}Q${x + w} ${y} ${x + w} ${y + r}V${y + hgt}Z`;
}

function drawRow(wrap, houses, { pair, focus, mode, compare }, onHover) {
  const AXIS = 40;
  // Fit the panel; scroll only when houses would get narrower than 48px.
  const W = Math.max(wrap.clientWidth - 24, AXIS + houses.length * 48);
  const H = 250;
  const ground = H - 34;
  const barBase = ground - 78;
  const barMax = barBase - 26;
  const maxVal = Math.max(...houses.map((x) => Math.max(x.tax, x.mktTax || 0)));
  const y = (v) => barBase - (v / maxVal) * barMax;

  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, class: "row", role: "img",
    "aria-label": `Estimated yearly property tax for ${houses.length} houses` });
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
  svg.append(
    s("line", { x1: AXIS, x2: W, y1: barBase, y2: barBase, class: "grid base" }),
    s("line", { x1: 0, x2: W, y1: ground, y2: ground, class: "ground" })
  );

  const slot = (W - AXIS) / houses.length;
  const sqfts = houses.map((x) => x.sqft);
  const sMin = Math.min(...sqfts);
  const sMax = Math.max(...sqfts);

  houses.forEach((house, i) => {
    const cx = AXIS + slot * i + slot / 2;
    const t = sMax > sMin ? (house.sqft - sMin) / (sMax - sMin) : 0.5;
    const hw = slot * (0.48 + 0.32 * t); // bigger house, wider footprint
    const bodyH = 34 + 14 * t;
    const fill = colorFor(mode, house[MODES[mode].prop]);
    const bx = cx - hw / 2;
    const by = ground - bodyH;
    const bw = Math.min(16, slot * 0.26);
    const onReceipt = house === pair.low || house === pair.high;

    const g = s("g", { class: house.addr === focus ? "house focus" : "house", tabindex: 0,
      "aria-label": `${house.addr}, ${money(house.tax)} a year` },
      s("rect", { x: bx, y: by, width: hw, height: bodyH, rx: 2, fill }),
      s("path", { d: `M${bx - 3} ${by + 1}L${cx} ${by - 18 - 6 * t}L${bx + hw + 3} ${by + 1}Z`, fill, class: "roof" }),
      s("rect", { x: cx - 4, y: ground - 14, width: 8, height: 14, rx: 1, class: "door" }),
      s("path", { d: barPath(cx - bw / 2, y(house.tax), bw, Math.max(2, barBase - y(house.tax))), class: "bar" }),
      house.mktTax ? s("line", { x1: cx - bw / 2 - 6, x2: cx + bw / 2 + 6, y1: y(house.mktTax), y2: y(house.mktTax), class: "ghost" }) : null,
      onReceipt
        ? s("text", { x: cx, y: Math.min(y(house.tax), house.mktTax ? y(house.mktTax) : Infinity) - 8, class: "val" }, money(house.tax))
        : null,
      s("text", { x: cx, y: ground + 18, class: "num" }, houseNumber(house.addr)),
      house.addr === focus ? s("circle", { cx, cy: ground + 27, r: 2.5, class: "pin" }) : null,
      s("rect", { x: AXIS + slot * i, y: 0, width: slot, height: H, class: "hit" }) // generous hit target
    );
    svg.append(g);

    const showTip = (evt) => {
      tip.replaceChildren(...tooltip(house, compare));
      tip.hidden = false;
      const r = wrap.getBoundingClientRect();
      const px = (evt.clientX ?? r.left + (cx / W) * r.width) - r.left + wrap.scrollLeft;
      tip.style.left = `${Math.min(px + 14, wrap.scrollWidth - 254)}px`;
      tip.style.top = "12px";
      g.classList.add("on");
      onHover?.(house);
    };
    const hideTip = () => {
      tip.hidden = true;
      g.classList.remove("on");
      onHover?.(null);
    };
    g.addEventListener("pointermove", showTip);
    g.addEventListener("focus", showTip);
    g.addEventListener("pointerleave", hideTip);
    g.addEventListener("blur", hideTip);
  });
}

// Value leads, label follows.
function tooltip(house, compare) {
  const row = (k, v) => [h("dt", {}, k), h("dd", {}, v)];
  const elsewhere = house.mkt ? compare.map((st) => row(`At ${st.name} rates`, estimate(house.mkt * st.ratePct / 100))) : [];
  return [
    h("div", { class: "tip-value" }, money(house.tax), h("span", {}, " a year")),
    h("div", { class: "tip-label" }, house.addr),
    h("dl", {},
      row("New buyer's tax", estimate(house.mktTax)),
      elsewhere,
      row("Tax set in", taxYear(house.by)),
      row("Built", built(house)),
      row("Size", `${count(house.sqft)} sq ft`),
      row("Rooms", `${house.bd} bd · ${house.ba} ba`),
      row("Owner lives here", ownerLives(house))),
  ];
}

function houseTable(houses, focus) {
  const cols = ["Address", "Tax now", "New buyer's tax", "Tax set in", "Built", "Sq ft",
    "Owner lives here"];
  return h("div", { class: "table-wrap" },
    h("table", {},
      h("thead", {}, h("tr", {}, cols.map((c) => h("th", { scope: "col" }, c)))),
      h("tbody", {}, houses.map((x) =>
        h("tr", { class: x.addr === focus ? "focus" : null },
          h("th", { scope: "row" }, x.addr),
          h("td", {}, money(x.tax)),
          h("td", {}, estimate(x.mktTax)),
          h("td", {}, taxYear(x.by)),
          h("td", {}, built(x)),
          h("td", {}, count(x.sqft)),
          h("td", {}, ownerLives(x)))))));
}

function rowLegend(mode) {
  const { label, ticks } = MODES[mode];
  return h("div", { class: "row-legend" },
    h("span", {}, h("i", { class: "sw bar" }), "Tax now"),
    h("span", {}, h("i", { class: "sw ghost" }), "New buyer's tax"),
    h("span", { class: "ramp" },
      `${label} ${ticks.at(0)}`,
      RAMP.map((c) => h("i", { class: "sw house", style: `background:${c}` })),
      ticks.at(-1)));
}
