/**
 * GST calculator maths in exact integer paise (BigInt), matching the API's rounding:
 * half-up to the paisa, and for intra-state CGST = SGST = taxable × rate / 2 each.
 *
 * Price before GST:  taxable = price × qty;  GST on top.
 * GST inclusive:     total = price × qty;    taxable = total × 100 / (100 + rate);  GST = total − taxable,
 *                    split CGST = half (rounded up on an odd paisa), SGST = the rest, so the parts add up exactly.
 */

export const GST_SLABS = [0, 0.25, 3, 5, 18, 40] as const;

export type GstInput = {
  price: string;
  qty: string;
  rate: string;
  inclusive: boolean;
  interState: boolean;
};

/** All money values in paise (integers). */
export type GstBreakdown = {
  rate: number;
  taxable: number;
  cgst: number;
  sgst: number;
  igst: number;
  tax: number;
  total: number;
  perUnit: { taxable: number; tax: number; total: number };
};

export type GstResult = { ok: true; value: GstBreakdown } | { ok: false; error: string; field: keyof GstInput };

/** Parse a non-negative decimal string into a BigInt scaled by 10^scale. Null if invalid or too precise. */
export function parseScaled(input: string, scale: number): bigint | null {
  const s = input.trim().replace(/,/g, "");
  const m = /^(\d{0,12})(?:\.(\d*))?$/.exec(s);
  if (!m || (m[1] === "" && !m[2])) return null;
  const frac = m[2] ?? "";
  if (frac.length > scale) return null;
  return BigInt((m[1] || "0") + frac.padEnd(scale, "0"));
}

/** a / b rounded half-up, for a ≥ 0 and b > 0. */
export function divHalfUp(a: bigint, b: bigint): bigint {
  return (2n * a + b) / (2n * b);
}

export function calculateGst(input: GstInput): GstResult {
  const price = parseScaled(input.price, 2); // paise
  if (price === null) return { ok: false, field: "price", error: "Enter a price like 120 or 99.50" };
  const qty = parseScaled(input.qty, 3); // thousandths
  if (qty === null || qty === 0n) return { ok: false, field: "qty", error: "Quantity must be more than 0 (up to 3 decimals)" };
  const rateBp = parseScaled(input.rate, 2); // basis points (18% → 1800)
  if (rateBp === null || rateBp > 10000n) return { ok: false, field: "rate", error: "GST rate must be between 0 and 100%" };

  const gross = divHalfUp(price * qty, 1000n);
  let taxable: bigint, cgst: bigint, sgst: bigint, igst: bigint;

  if (!input.inclusive) {
    taxable = gross;
    if (input.interState) {
      igst = divHalfUp(taxable * rateBp, 10000n);
      cgst = sgst = 0n;
    } else {
      cgst = sgst = divHalfUp(taxable * rateBp, 20000n);
      igst = 0n;
    }
  } else {
    taxable = divHalfUp(gross * 10000n, 10000n + rateBp);
    const tax = gross - taxable;
    if (input.interState) {
      igst = tax;
      cgst = sgst = 0n;
    } else {
      cgst = divHalfUp(tax, 2n);
      sgst = tax - cgst;
      igst = 0n;
    }
  }

  const tax = cgst + sgst + igst;
  const total = taxable + tax;
  const perUnit = (v: bigint) => Number(divHalfUp(v * 1000n, qty));
  return {
    ok: true,
    value: {
      rate: Number(rateBp) / 100,
      taxable: Number(taxable),
      cgst: Number(cgst),
      sgst: Number(sgst),
      igst: Number(igst),
      tax: Number(tax),
      total: Number(total),
      perUnit: { taxable: perUnit(taxable), tax: perUnit(tax), total: perUnit(total) },
    },
  };
}

/** paise → rupees */
export const rupees = (paise: number) => paise / 100;
