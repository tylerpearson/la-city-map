import { test } from "node:test";
import assert from "node:assert/strict";
import "./fake_dom.mjs";
import { placeLine } from "../../site/js/parcelcard.js";

test("the line under the address is the area, else the city, else nothing", () => {
  assert.equal(placeLine({ addr: "4105 Degnan Blvd", area: "Leimert Park, Los Angeles", city: "Los Angeles" }).textContent,
    "Leimert Park, Los Angeles");
  const city = placeLine({ addr: "1 Elm St", area: null, city: "Avalon" });
  assert.equal(city.textContent, "Avalon");
  assert.equal(city.getAttribute("class"), "area");
  assert.equal(placeLine({ addr: "1 Elm St" }), null);
});

import { renderParcel } from "../../site/js/parcelcard.js";
import { la } from "./region_fixture.mjs";

const card = (parcel) => {
  const root = document.createElement("div");
  root.dataset = {};
  root.classList = { remove() {} };
  renderParcel(root, parcel, { onClose: () => {}, region: la });
  return root.textContent;
};

test("the card shows a parcel's taxable value before its tax", () => {
  const text = card({ addr: "1 3rd Pl", kind: "a", tax: 9035, tv: 765000, by: 2021, units: 12 });
  assert.ok(text.indexOf("Taxable value$765,000") < text.indexOf("Tax on value$9,035"));
});

test("an exempt parcel shows no taxable value", () => {
  const text = card({ addr: "1 Church St", kind: "o", ex: true });
  assert.ok(!text.includes("Taxable value"));
  assert.ok(text.includes("Tax on valueExempt"));
  assert.ok(!text.includes("Tax set in"));
});

test("a parcel that may be exempt says so and shows no tax", () => {
  const text = card({ addr: "1 College Ave", kind: "o", ex: "may" });
  assert.ok(text.includes("Tax on valueMay be exempt"));
  assert.ok(!text.includes("Taxable value"));
});
