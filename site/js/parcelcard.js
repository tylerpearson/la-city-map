// One searched parcel that has no block face (apartments, commercial, a house alone on its
// side of the street): its address and, when the search entry carries them, its tax on value,
// the year its tax was set, its type (or the fire that burned it) and, for a standing house, a
// new buyer's tax. It renders into the same panel slot as a block.
import { money, newBuyerTax, taxYear, kindLabel } from "./format.js";
import { h } from "./dom.js";

// `parcel` is what search.js hands its pick callback: { addr, city, kind, tax, by, mktTax, units, nq, burned },
// where every field but addr may be missing.
export function renderParcel(root, parcel, { onClose }) {
  const fig = (label, value) => h("div", { class: "fig" }, h("span", {}, label), h("strong", {}, value));
  const known = parcel.kind != null;
  const exempt = known && parcel.tax == null;
  const figs = known ? [
    fig("Tax on value", exempt ? "Exempt" : money(parcel.tax)),
    exempt ? null : fig("Tax set in", taxYear(parcel.by)),
    fig("Type", parcel.burned ? `Burned, ${parcel.burned} fire` : kindLabel(parcel.kind, parcel.units)),
    parcel.kind === "h" && !exempt ? fig("New buyer's tax", newBuyerTax(parcel)) : null,
  ].filter(Boolean) : [];

  root.dataset.view = "parcel";
  root.classList.remove("has-focus");
  root.replaceChildren(
    h("header", { class: "block-head" },
      h("div", {},
        h("h2", {}, parcel.addr),
        parcel.city ? h("p", { class: "range" }, h("span", {}, parcel.city)) : null),
      h("button", { class: "close", "aria-label": "Close", onclick: onClose }, "×")),
    ...(figs.length ? [h("div", { class: "parcel-figs" }, figs)] : [])
  );
}
