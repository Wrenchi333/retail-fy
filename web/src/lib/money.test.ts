import { describe, expect, it } from "vitest";

import { formatCompactINR, formatINR, formatIndianNumber, formatPercent } from "./money";

describe("formatINR", () => {
  it("uses Indian digit grouping", () => {
    expect(formatINR(123456)).toBe("₹1,23,456");
    expect(formatINR(12345678.9, 2)).toBe("₹1,23,45,678.90");
    expect(formatINR(999)).toBe("₹999");
    expect(formatINR(0, 2)).toBe("₹0.00");
  });
  it("puts the minus sign before the rupee symbol", () => {
    expect(formatINR(-4200)).toBe("-₹4,200");
    expect(formatINR(-0.001, 2)).toBe("₹0.00");
  });
  it("handles non-numbers", () => {
    expect(formatINR(Number.NaN)).toBe("—");
  });
});

describe("formatIndianNumber", () => {
  it("groups without the symbol", () => {
    expect(formatIndianNumber(1050000)).toBe("10,50,000");
  });
});

describe("formatCompactINR", () => {
  it.each([
    [0, "₹0"],
    [950, "₹950"],
    [999.6, "₹1k"],
    [4230, "₹4.2k"],
    [42300, "₹42k"],
    [99_960, "₹1 L"],
    [120_000, "₹1.2 L"],
    [270_000, "₹2.7 L"],
    [1_240_000, "₹12.4 L"],
    [9_996_000, "₹1 Cr"],
    [34_000_000, "₹3.4 Cr"],
    [12_300_000_000, "₹1,230 Cr"],
    [-42_000, "-₹42k"],
  ])("%d → %s", (amount, expected) => {
    expect(formatCompactINR(amount)).toBe(expected);
  });
});

describe("formatPercent", () => {
  it("formats with one decimal", () => {
    expect(formatPercent(12.345)).toBe("12.3%");
    expect(formatPercent(null)).toBe("—");
  });
});
