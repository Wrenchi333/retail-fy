"use client";

import { AlertTriangle } from "lucide-react";

import { rupeeRoundOff, type Totals } from "@/lib/invoice";

import { inr } from "./draft";

/** The dark "Totals" card: GST split, editable round-off, and the printed-total check for scanned bills. */
export function TotalsPanel({
  totals,
  interState,
  roundOff,
  printedTotal,
  printed,
  mismatch,
  errors,
  onRoundOffChange,
  onPrintedTotalChange,
}: {
  totals: Totals;
  interState: boolean;
  roundOff: string;
  printedTotal: string;
  /** printedTotal parsed to paise, or null when empty/invalid */
  printed: number | null;
  mismatch: boolean;
  errors: Record<string, string>;
  onRoundOffChange: (v: string) => void;
  onPrintedTotalChange: (v: string) => void;
}) {
  return (
    <section aria-labelledby="tot-heading" className="rounded-xl bg-fg p-5 text-bg sm:p-6">
      <h2 id="tot-heading" className="text-sm font-semibold uppercase tracking-wider opacity-70">
        Totals
      </h2>
      <dl className="mt-3 divide-y divide-current/15 text-[15px]">
        <Row label="Before GST" value={inr(totals.taxable)} />
        {/* Other state: one IGST line. Same state: the tax is split equally into CGST and SGST. */}
        {interState ? (
          <Row label="IGST" value={inr(totals.igst)} />
        ) : (
          <>
            <Row label="CGST" value={inr(totals.cgst)} />
            <Row label="SGST" value={inr(totals.sgst)} />
          </>
        )}
        <div className="flex items-center justify-between gap-3 py-2">
          <dt>
            <label htmlFor="round-off" className="opacity-80">
              Round-off
            </label>
            <button
              type="button"
              className="ml-1 inline-flex min-h-11 min-w-11 items-center justify-center px-1 text-xs underline opacity-70 hover:opacity-100"
              // fills in the round-off that makes the total a whole rupee
              onClick={() => onRoundOffChange((rupeeRoundOff(totals.taxable + totals.tax) / 100).toFixed(2))}
            >
              to ₹1
            </button>
          </dt>
          <dd>
            <input
              id="round-off"
              inputMode="decimal"
              value={roundOff}
              onChange={(e) => onRoundOffChange(e.target.value)}
              aria-invalid={!!errors.round_off}
              className="min-h-11 w-24 rounded-md border border-current/25 bg-transparent px-2 text-right tabular"
            />
          </dd>
        </div>
      </dl>
      <div className="mt-2 flex items-baseline justify-between border-t border-current/25 pt-3">
        <span className="font-semibold">Total</span>
        <span className="font-display text-2xl" aria-live="polite">
          {inr(totals.total)}
        </span>
      </div>
      <div className="mt-5">
        <label htmlFor="printed-total" className="mb-1 block text-sm opacity-80">
          Total printed on the bill (optional)
        </label>
        <input
          id="printed-total"
          inputMode="decimal"
          value={printedTotal}
          onChange={(e) => onPrintedTotalChange(e.target.value)}
          aria-invalid={!!errors.printed_total || mismatch}
          aria-describedby={mismatch ? "mismatch-note" : undefined}
          className="block min-h-11 w-full rounded-lg border border-current/25 bg-transparent px-3 text-base tabular"
        />
        {errors.printed_total && <p className="mt-1 text-sm">{errors.printed_total}</p>}
        {/* A big gap usually means a quantity, rate or GST % was misread or mistyped. */}
        {mismatch && printed != null && (
          <p id="mismatch-note" role="status" className="mt-2 flex gap-2 rounded-md bg-accent px-3 py-2 text-sm text-accent-fg">
            <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
            <span>
              Printed total {inr(printed)} differs from the computed {inr(totals.total)} by more than 1%. Check quantities, rates and GST.
            </span>
          </p>
        )}
      </div>
    </section>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-2">
      <dt className="opacity-80">{label}</dt>
      <dd className="tabular">{value}</dd>
    </div>
  );
}
