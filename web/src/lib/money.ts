/** Indian money formatting: ₹1,23,456 · ₹1.2 L · ₹3.4 Cr. Amounts are in rupees. */

const groupers = new Map<number, Intl.NumberFormat>();

function grouper(decimals: number): Intl.NumberFormat {
  let f = groupers.get(decimals);
  if (!f) {
    f = new Intl.NumberFormat("en-IN", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
    groupers.set(decimals, f);
  }
  return f;
}

/** ₹1,23,456 (decimals = 0) or ₹1,23,456.50 (decimals = 2). Negative as -₹1,234. */
export function formatINR(amount: number, decimals: 0 | 2 = 0): string {
  if (!Number.isFinite(amount)) return "—";
  const abs = Math.abs(amount);
  const text = `₹${grouper(decimals).format(abs)}`;
  return amount < 0 && grouper(decimals).format(abs) !== grouper(decimals).format(0) ? `-${text}` : text;
}

/** Plain Indian-grouped number without the rupee sign: 1,23,456.50 */
export function formatIndianNumber(amount: number, decimals = 0): string {
  return grouper(decimals).format(amount);
}

function oneDecimal(x: number): string {
  const r = Math.round(x * 10) / 10;
  return Number.isInteger(r) ? String(r) : r.toFixed(1);
}

/**
 * Short form for headlines and chart axes:
 * ₹950 · ₹4.2k · ₹42k · ₹2.7 L · ₹12 L · ₹3.4 Cr · ₹1,230 Cr
 */
export function formatCompactINR(amount: number): string {
  if (!Number.isFinite(amount)) return "—";
  const sign = amount < 0 ? "-" : "";
  const abs = Math.abs(amount);

  let body: string;
  if (Math.round(abs) < 1_000) {
    body = String(Math.round(abs));
  } else if (abs < 1e5 && Math.round(abs / 100) < 1_000) {
    // thousands: one decimal below 10k, whole above (rounding can't reach 100k here)
    const k = abs / 1e3;
    body = k < 9.95 ? `${oneDecimal(k)}k` : `${Math.round(k)}k`;
  } else if (abs < 1e7 && Math.round(abs / 1e4) < 1_000) {
    body = `${oneDecimal(abs / 1e5)} L`;
  } else {
    const cr = abs / 1e7;
    body = cr < 99.95 ? `${oneDecimal(cr)} Cr` : `${grouper(0).format(Math.round(cr))} Cr`;
  }
  // "₹1000k" can't happen: values that round to 100k move to lakhs above.
  if (body === "100k") body = "1 L";
  return `${sign}₹${body}`;
}

/** Percent with one decimal, e.g. 12.5% (or "—" when undefined). */
export function formatPercent(value: number | null | undefined, decimals = 1): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${value.toFixed(decimals)}%`;
}
