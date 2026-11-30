const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const num = new Intl.NumberFormat("en-US");

export const money = (n) => (n == null ? "—" : usd.format(n));
export const count = (n) => (n == null ? "—" : num.format(n));

export function compactMoney(n) {
  if (n == null) return "—";
  if (n >= 1e6) return `$${(n / 1e6).toFixed(n >= 1e7 ? 0 : 1)}M`;
  if (n >= 1e4) return `$${Math.round(n / 1e3)}k`;
  return usd.format(n);
}

export const blockTitle = (b) => `${b.hundred} block of ${b.street}`;

