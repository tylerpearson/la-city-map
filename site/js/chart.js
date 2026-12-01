// Single-series column chart: thin columns with a 4px rounded top on one baseline, hairline
// grid with clean ticks, values labeled only at the extremes, a tooltip per column on hover
// and focus, and a visually hidden table with every value.
import { h, s } from "./dom.js";
import { money } from "./format.js";
import { anchorShift } from "./place.js";

function niceTicks(max) {
  const steps = [500, 1000, 2000, 2500, 5000, 10000, 20000, 25000, 50000];
  const step = steps.find((st) => max / st <= 4) ?? steps.at(-1);
  const out = [];
  for (let v = step; v <= max; v += step) out.push(v);
  return out;
}

// "$6k": short enough to sit inside the axis gutter.
const tickLabel = (v, top) => (top >= 1000 ? `$${v / 1000}k` : `$${v}`);

function columnPath(x, y, w, hgt) {
  const r = Math.min(4, w / 2, hgt);
  return `M${x} ${y + hgt}V${y + r}Q${x} ${y} ${x + r} ${y}H${x + w - r}Q${x + w} ${y} ${x + w} ${y + r}V${y + hgt}Z`;
}

// data: { labels: string[], values: number[], notes?: string[], edges?: string[] }. With `edges`
// (one more than the columns) the axis labels the bounds between columns, as a histogram does,
// instead of each column; `labels` still names each column in its tooltip and the table.
export function columnChart({ title, data, selected = null, onHover, onSelect }) {
  const W = 300;
  const H = 168;
  const AXIS = 34;
  const BASE = H - 22;
  const TOP = 18;
  const max = Math.max(...data.values.filter((v) => v != null));
  const y = (v) => BASE - (v / max) * (BASE - TOP);
  const slot = (W - AXIS) / data.values.length;
  const bw = Math.min(24, slot * 0.56);
  const hi = Math.max(...data.values);
  const lo = Math.min(...data.values);

  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "group", "aria-label": title });
  const ticks = niceTicks(max);
  for (const v of ticks) {
    svg.append(
      s("line", { x1: AXIS, x2: W, y1: y(v), y2: y(v), class: "grid" }),
      s("text", { x: AXIS - 6, y: y(v) + 3.5, class: "tick" }, tickLabel(v, ticks.at(-1)))
    );
  }
  svg.append(s("line", { x1: AXIS, x2: W, y1: BASE, y2: BASE, class: "grid base" }));

  const tip = h("div", { class: "chart-tip", hidden: true });
  data.values.forEach((v, i) => {
    const cx = AXIS + slot * i + slot / 2;
    const col = s("g", { class: `col${selected === i ? " sel" : ""}`, tabindex: 0, role: "button",
      "aria-pressed": String(selected === i), "aria-label": `${data.labels[i]}: ${money(v)}` },
      v != null ? s("path", { d: columnPath(cx - bw / 2, y(v), bw, BASE - y(v)), class: "column" }) : null,
      v === hi || v === lo ? s("text", { x: cx, y: y(v) - 6, class: "val" }, money(v)) : null,
      data.edges ? null : s("text", { x: cx, y: H - 6, class: "cat" }, data.labels[i]),
      s("rect", { x: AXIS + slot * i, y: 0, width: slot, height: H, class: "hit" }));
    const enter = () => {
      tip.replaceChildren(h("strong", {}, money(v)), h("span", {}, `${data.labels[i]}${data.notes ? ` · ${data.notes[i]}` : ""}`));
      // Anchored at the column, shifted by the same share of its own width, so it stays inside.
      tip.style.left = `${(cx / W) * 100}%`;
      tip.style.setProperty("--shift", `${anchorShift(cx / W) * -100}%`);
      tip.hidden = false;
      onHover?.(i);
    };
    const leave = () => {
      tip.hidden = true;
      onHover?.(null);
    };
    col.addEventListener("pointerenter", enter);
    col.addEventListener("focus", enter);
    col.addEventListener("pointerleave", leave);
    col.addEventListener("blur", leave);
    col.addEventListener("click", () => onSelect?.(selected === i ? null : i));
    col.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        onSelect?.(selected === i ? null : i);
      }
    });
    svg.append(col);
  });

  data.edges?.forEach((label, i) => {
    const anchor = i === 0 ? "first" : i === data.edges.length - 1 ? "last" : "";
    svg.append(s("text", { x: AXIS + slot * i, y: H - 6, class: anchor ? `cat ${anchor}` : "cat" }, label));
  });

  // A table won't shrink to the 1px sr-only box, so a div carries the class.
  const table = h("div", { class: "sr-only" }, h("table", {},
    h("caption", {}, title),
    h("tbody", {}, data.values.map((v, i) => h("tr", {}, h("th", { scope: "row" }, data.labels[i]), h("td", {}, money(v)))))));

  return h("figure", { class: "chart-wrap" }, tip, svg, table);
}
