import { describe, expect, it } from "vitest";

import { calculateGst, divHalfUp, parseScaled, type GstInput } from "./gst";

const base: GstInput = { price: "100", qty: "1", rate: "18", inclusive: false, interState: false };

function calc(over: Partial<GstInput>) {
  const r = calculateGst({ ...base, ...over });
  if (!r.ok) throw new Error(r.error);
  return r.value;
}

describe("parseScaled", () => {
  it("parses decimals into scaled integers", () => {
    expect(parseScaled("99.5", 2)).toBe(9950n);
    expect(parseScaled("1,23,456.78", 2)).toBe(12345678n);
    expect(parseScaled(".5", 2)).toBe(50n);
    expect(parseScaled("1.25", 3)).toBe(1250n);
  });
  it("rejects bad input and excess precision", () => {
    for (const bad of ["", ".", "-1", "1e3", "abc", "1.005", "12.3.4"]) expect(parseScaled(bad, 2)).toBeNull();
  });
});

describe("divHalfUp", () => {
  it("rounds half up", () => {
    expect(divHalfUp(5n, 2n)).toBe(3n);
    expect(divHalfUp(7n, 4n)).toBe(2n);
    expect(divHalfUp(5n, 4n)).toBe(1n);
  });
});

describe("price before GST", () => {
  it("intra-state splits CGST and SGST", () => {
    const r = calc({});
    expect([r.taxable, r.cgst, r.sgst, r.igst, r.total]).toEqual([10000, 900, 900, 0, 11800]);
  });

  it("inter-state is all IGST", () => {
    const r = calc({ interState: true });
    expect([r.cgst, r.sgst, r.igst, r.total]).toEqual([0, 0, 1800, 11800]);
  });

  it("matches the API's rounding (3 × 33.33 @ 18%)", () => {
    const r = calc({ price: "33.33", qty: "3" });
    expect(r.taxable).toBe(9999);
    expect(r.cgst).toBe(900); // 8.9991 → 9.00
    expect(r.total).toBe(11799);
  });

  it("rounds each half: 10.10 @ 5% → 0.25 + 0.25", () => {
    const r = calc({ price: "10.10", rate: "5" });
    expect([r.cgst, r.sgst]).toEqual([25, 25]);
  });

  it("handles fractional quantity and avoids float error", () => {
    expect(calc({ price: "99.99", qty: "1.5", rate: "0" }).total).toBe(14999); // 149.985 → 149.99
    expect(calc({ price: "0.1", qty: "3", rate: "0" }).total).toBe(30);
  });

  it("supports 0.25% and 3% slabs", () => {
    expect(calc({ price: "100000", rate: "0.25" }).tax).toBe(25000);
    expect(calc({ price: "65000", rate: "3" }).cgst).toBe(97500);
  });

  it("gives per-unit figures", () => {
    const r = calc({ price: "25", qty: "4" });
    expect(r.perUnit).toEqual({ taxable: 2500, tax: 450, total: 2950 });
  });
});

describe("GST inclusive price", () => {
  it("backs out GST: 118 @ 18% → 100 + 18", () => {
    const r = calc({ price: "118", inclusive: true });
    expect([r.taxable, r.tax, r.cgst, r.sgst, r.total]).toEqual([10000, 1800, 900, 900, 11800]);
  });

  it("parts always add up to the entered total", () => {
    const r = calc({ price: "100", inclusive: true }); // 84.745… → 84.75, GST 15.25
    expect(r.taxable).toBe(8475);
    expect([r.cgst, r.sgst]).toEqual([763, 762]);
    expect(r.taxable + r.cgst + r.sgst).toBe(10000);
    expect(r.total).toBe(10000);
  });

  it("works inter-state and at 5%", () => {
    const r = calc({ price: "100", rate: "5", inclusive: true, interState: true });
    expect([r.taxable, r.igst, r.total]).toEqual([9524, 476, 10000]);
  });

  it("per-unit of a multi-quantity inclusive bill", () => {
    const r = calc({ price: "354", qty: "3", inclusive: true });
    expect(r.total).toBe(106200);
    expect(r.perUnit.total).toBe(35400);
    expect(r.perUnit.taxable).toBe(30000);
  });

  it("zero rate leaves the price unchanged", () => {
    const r = calc({ price: "28", rate: "0", inclusive: true });
    expect([r.taxable, r.tax]).toEqual([2800, 0]);
  });
});

describe("validation", () => {
  it.each([
    [{ price: "" }, "price"],
    [{ price: "-5" }, "price"],
    [{ price: "1.005" }, "price"],
    [{ qty: "0" }, "qty"],
    [{ qty: "1.0005" }, "qty"],
    [{ rate: "101" }, "rate"],
    [{ rate: "x" }, "rate"],
  ] as const)("%o → error on %s", (over, field) => {
    const r = calculateGst({ ...base, ...over });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.field).toBe(field);
  });
});
