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
