// Three regions for the site's tests: LA County as the build describes it (meta.regions[0]'s
// year and cap fields), and a synthetic San Diego and San Francisco with the contract's years,
// joined with the real site/content/regions.json the way the site joins them.
import { readFileSync } from "node:fs";
import { createRegions } from "../../site/js/regions.js";

const LA = {
  id: "la", name: "LA County", rollYear: 2026, fiscalYear: "2026-27", recentSaleFrom: 2024,
  preYear: 1990, yearFloor: 1975, baseYearEstimated: false, bbox: [-118.9404, 32.8044, -117.6522, 34.8231],
  parcels: 2095431, burned: 10640, tpsfCap: 13.52,
  totals: { houses: 1341274, gap: 9359446978, gapLevy: 7928034777 },
  billByYear: { labels: ["≤1975", "1976–79", "1980s"], ranges: [[0, 1975], [1976, 1979], [1980, 1989]],
    median: [1000, 1500, 2500], count: [10, 20, 30] },
};

const SD = {
  id: "sd", name: "San Diego County", rollYear: 2026, fiscalYear: "2026-27", recentSaleFrom: 2024,
  preYear: 2001, yearFloor: 2000, baseYearEstimated: true, bbox: [-117.5911, 32.5346, -116.082, 33.5047],
  parcels: 748136, burned: 0, tpsfCap: 9.5,
  totals: { houses: 541781, gap: 4210840301, gapLevy: 3625543594 },
  billByYear: { labels: ["≤2000", "2001–07"], ranges: [[0, 2000], [2001, 2007]], median: [2999, 7212], count: [5, 6] },
};

const SF = {
  id: "sf", name: "San Francisco", rollYear: 2026, fiscalYear: "2026-27", recentSaleFrom: 2024,
  preYear: 2008, yearFloor: 2007, baseYearEstimated: true, bbox: [-122.5149, 37.7081, -122.357, 37.8324],
  parcels: 200000, burned: 0, tpsfCap: 9.5,
  totals: { houses: 94390, gap: 1500000000, gapLevy: 1200000000 },
  billByYear: { labels: ["≤2007", "2008–11"], ranges: [[0, 2007], [2008, 2011]], median: [3000, 6000], count: [5, 6] },
};

export const META = { build: { id: "test" }, regions: [LA, SD, SF] };
export const LA_ONLY = { build: { id: "test" }, regions: [LA] };
export const REGIONS_JSON = JSON.parse(readFileSync(new URL("../../site/content/regions.json", import.meta.url)));

export const regions = createRegions(META, REGIONS_JSON, {
  la: { tour: { stops: [{ block: "a-st-100-even-90001" }] } },
  sf: { tour: { stops: [{ block: "b-st-100-even-94110" }] } },
});
export const la = regions.byId("la");
export const sd = regions.byId("sd");
export const sf = regions.byId("sf");
