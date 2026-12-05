// One searched parcel that has no block face (apartments, commercial, a house alone on its
// side of the street): its address and, when the search entry carries them, its taxable value,
// its tax on value, the year its tax was set, its type (or the fire that burned it) and, for a
// standing house, a new buyer's tax. It renders into the same panel slot as a block.
import { money, newBuyerTax, taxYear, kindLabel, exemptLabel } from "./format.js";
import { h } from "./dom.js";

// `parcel` is what search.js hands its pick callback (entry.parseEntry): { addr, city, area, kind, tax, tv,
// by, mktTax, units, nq, burned, ex }, where every field but addr may be missing. `region` is the
// parcel's own region (regions.js), which words its year.
export function renderParcel(root, parcel, { onClose, region }) {
  const fig = (label, value) => h("div", { class: "fig" }, h("span", {}, label), h("strong", {}, value));
  const known = parcel.kind != null;
  const exempt = known && parcel.ex != null;
  const figs = known ? [
    exempt || parcel.tv == null ? null : fig("Taxable value", money(parcel.tv)),
    fig("Tax on value", exempt ? exemptLabel(parcel.ex) : money(parcel.tax)),
    exempt ? null : fig("Tax set in", taxYear(parcel.by, { region })),
    fig("Type", parcel.burned ? `Burned, ${parcel.burned} fire` : kindLabel(parcel.kind, parcel.units)),
    parcel.kind === "h" && !exempt ? fig("New buyer's tax", newBuyerTax(parcel)) : null,
  ].filter(Boolean) : [];

  root.dataset.view = "parcel";
  root.classList.remove("has-focus");
  root.replaceChildren(
    h("header", { class: "block-head" },
      h("div", {},
        h("h2", {}, parcel.addr),
        placeLine(parcel)),
      h("button", { class: "close", "aria-label": "Close", onclick: onClose }, "×")),
    ...(figs.length ? [h("div", { class: "parcel-figs" }, figs)] : [])
  );
}

// The line under the address: its area, or its city outside every area; none when it has neither.
export function placeLine(parcel) {
  const place = parcel.area ?? parcel.city;
  return place ? h("p", { class: "area" }, place) : null;
}
