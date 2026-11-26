import { describe, expect, it } from "vitest";

import { invoiceTotals, newLine, rupeeRoundOff, totalMismatch } from "./invoice";

describe("invoiceTotals", () => {
  const lines = [
    newLine({ qty: "2", rate_before_gst: "240", gst_percent: "5" }),
    newLine({ qty: "3", rate_before_gst: "30", gst_percent: "40" }),
  ];

  it("matches the API for an intra-state sale", () => {
    const t = invoiceTotals(lines, false);
    expect([t.taxable, t.cgst, t.sgst, t.igst, t.total]).toEqual([57000, 3000, 3000, 0, 63000]);
    expect(t.lineTotals).toEqual([50400, 12600]);
  });

  it("uses IGST for inter-state", () => {
    const t = invoiceTotals(lines, true);
    expect([t.igst, t.cgst, t.total]).toEqual([6000, 0, 63000]);
  });

  it("skips incomplete lines but keeps their slot", () => {
    const t = invoiceTotals([...lines, newLine({ rate_before_gst: "" })], false);
    expect(t.validLines).toBe(2);
    expect(t.lineTotals[2]).toBeNull();
    expect(t.total).toBe(63000);
  });

  it("applies a signed round-off", () => {
    expect(invoiceTotals(lines, false, "-0.40").total).toBe(62960);
    expect(invoiceTotals(lines, false, "0.6").total).toBe(63060);
  });
});

describe("rupeeRoundOff", () => {
  it("rounds to the nearest rupee, half up", () => {
    expect(rupeeRoundOff(16499)).toBe(1);
    expect(rupeeRoundOff(16449)).toBe(-49);
    expect(rupeeRoundOff(16450)).toBe(50);
    expect(rupeeRoundOff(16400)).toBe(0);
  });
});

describe("totalMismatch", () => {
  it("flags differences over 1 %", () => {
    expect(totalMismatch(10100, 10000)).toBe(false);
    expect(totalMismatch(10101, 10000)).toBe(true);
    expect(totalMismatch(null, 10000)).toBe(false);
    expect(totalMismatch(500, 0)).toBe(true);
  });
});
