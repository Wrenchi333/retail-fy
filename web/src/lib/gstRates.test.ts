import { describe, expect, it } from "vitest";

import { rateLabel, searchRates, type GstRate } from "./gstRates";

const row = (item: string, extra: Partial<GstRate> = {}): GstRate => ({
  id: item,
  item,
  category: "Staples",
  hsn: "0000",
  rate: 5,
  previous_rate: null,
  note: null,
  keywords: null,
  ...extra,
});

const items = [
  row("Sugar", { hsn: "1701", keywords: "chini shakkar" }),
  row("Toothpaste", { category: "Personal care", hsn: "3306" }),
  row("Tooth powder", { category: "Personal care" }),
  row("Herbal toothpaste gel", { category: "Personal care" }),
  row("Safety matches", { hsn: "3605", keywords: "machis" }),
];

describe("searchRates", () => {
  it("returns everything for an empty query", () => {
    expect(searchRates(items, "  ")).toHaveLength(items.length);
  });
  it("finds by Hindi keyword and HSN", () => {
    expect(searchRates(items, "chini").map((r) => r.item)).toEqual(["Sugar"]);
    expect(searchRates(items, "3605").map((r) => r.item)).toEqual(["Safety matches"]);
  });
  it("ranks item-name prefix matches first", () => {
    expect(searchRates(items, "toothpaste").map((r) => r.item)).toEqual(["Toothpaste", "Herbal toothpaste gel"]);
  });
  it("requires every word to match", () => {
    expect(searchRates(items, "tooth powder").map((r) => r.item)).toEqual(["Tooth powder"]);
  });
});

describe("rateLabel", () => {
  it("shows Nil for zero", () => {
    expect(rateLabel(0)).toBe("Nil");
    expect(rateLabel(0.25)).toBe("0.25%");
  });
});
