/** Live invoice totals in the browser — same rounding as the API (which recomputes on save anyway). */

import { calculateGst, parseScaled } from "./gst";

export type LineDraft = {
  key: string;
  product_id: string | null;
  name: string;
  hsn: string;
  qty: string;
  unit: string;
  rate_before_gst: string;
  gst_percent: string;
};

export type Totals = {
  /** all in paise */
  taxable: number;
  cgst: number;
  sgst: number;
  igst: number;
  tax: number;
  roundOff: number;
  total: number;
  lineTotals: (number | null)[];
  validLines: number;
};

export function newLine(over: Partial<LineDraft> = {}): LineDraft {
  return {
    key: Math.random().toString(36).slice(2),
    product_id: null,
    name: "",
    hsn: "",
    qty: "1",
    unit: "pcs",
    rate_before_gst: "",
    gst_percent: "5",
    ...over,
  };
}

function signedPaise(v: string): number {
  const s = v.trim();
  const neg = s.startsWith("-");
  const p = parseScaled(neg ? s.slice(1) : s, 2);
  return p === null ? 0 : (neg ? -1 : 1) * Number(p);
}

export function invoiceTotals(lines: LineDraft[], interState: boolean, roundOff = "0"): Totals {
  const t = { taxable: 0, cgst: 0, sgst: 0, igst: 0 };
  const lineTotals: (number | null)[] = [];
  let validLines = 0;
  for (const l of lines) {
    const r = calculateGst({ price: l.rate_before_gst, qty: l.qty, rate: l.gst_percent, inclusive: false, interState });
    if (!r.ok) {
      lineTotals.push(null);
      continue;
    }
    validLines++;
    t.taxable += r.value.taxable;
    t.cgst += r.value.cgst;
    t.sgst += r.value.sgst;
    t.igst += r.value.igst;
    lineTotals.push(r.value.total);
  }
  const tax = t.cgst + t.sgst + t.igst;
  const ro = signedPaise(roundOff);
  return { ...t, tax, roundOff: ro, total: t.taxable + tax + ro, lineTotals, validLines };
}

/** Round-off that makes the total a whole rupee. */
export function rupeeRoundOff(totalPaise: number): number {
  const rounded = Math.floor((totalPaise + 50) / 100) * 100;
  return rounded - totalPaise;
}

/** More than 1 % apart (same rule as the API). */
export function totalMismatch(printedPaise: number | null, computedPaise: number): boolean {
  if (printedPaise == null) return false;
  if (computedPaise === 0) return printedPaise !== 0;
  return Math.abs(printedPaise - computedPaise) * 100 > Math.abs(computedPaise);
}

export function paiseFrom(v: string): number | null {
  const p = parseScaled(v, 2);
  return p === null ? null : Number(p);
}
