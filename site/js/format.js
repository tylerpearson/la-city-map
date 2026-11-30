const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const cents = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2 });
const num = new Intl.NumberFormat("en-US");

export const money = (n) => (n == null ? "—" : usd.format(n));
export const count = (n) => (n == null ? "—" : num.format(n));

// An estimate, rounded to the nearest $100 so it doesn't claim to-the-dollar accuracy: "~$9,000".
export const estimate = (n) => (n == null ? "—" : `~${usd.format(Math.round(n / 100) * 100)}`);

// A house's new buyer's tax, or why it has none: it burned, or (`nq`) the roll can't support an
// estimate.
export const newBuyerTax = (x) => (x.burned ? "Burned" : x.nq ? "Not estimated" : estimate(x.mktTax));

// The line a burned lot leads with: "Burned in the Eaton fire".
export const burnedIn = (fire) => `Burned in the ${fire} fire`;

// A yearly gap against a new buyer's tax, as [amount, words after it].
export function gapWords(gap, buyers = "a new buyer") {
  if (Math.abs(gap) < 50) return [`About what ${buyers} would pay`, ""];
  return [estimate(Math.abs(gap)), ` ${gap > 0 ? "less" : "more"} than ${buyers} would pay`];
}

// Dollars per square foot: "$0.55".
export const perSqft = (n) => (n == null ? "—" : cents.format(n));

// A multiple: one decimal under 10 ("2.4×"), whole numbers above ("31×").
export const times = (r) => (r == null || !Number.isFinite(r) ? "—" : `${r < 10 ? Math.round(r * 10) / 10 : Math.round(r)}×`);

// The year a parcel's tax was set. Prop 13 rolled every value back to 1975, so 1975 means "or earlier".
export const taxYear = (by, { short = false } = {}) =>
  by == null ? "—" : by <= 1975 ? (short ? "≤1975" : "1975 or earlier") : String(by);

const KINDS = { h: "House", a: "Apartments", c: "Commercial", o: "Other" };

// A parcel's type from its tile or search `kind`: "Apartments, 12 units".
export const kindLabel = (kind, units) =>
  `${KINDS[kind] ?? "—"}${units > 1 ? `, ${count(units)} units` : ""}`;

// A large count in words: 1341274 -> "1.34 million".
export function countWords(n) {
  if (n == null) return "—";
  return n >= 1e6 ? `${(n / 1e6).toFixed(2)} million` : count(n);
}

export function compactMoney(n) {
  if (n == null) return "—";
  if (n >= 1e9) return `$${(n / 1e9).toFixed(n >= 1e10 ? 0 : 1)}B`;
  if (n >= 1e6) return `$${(n / 1e6).toFixed(n >= 1e7 ? 0 : 1)}M`;
  if (n >= 1e4) return `$${Math.round(n / 1e3)}k`;
  return usd.format(n);
}

export const blockTitle = (b) => `${b.hundred} block of ${b.street}`;
