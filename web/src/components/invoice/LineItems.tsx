"use client";

import clsx from "clsx";
import { Plus, Trash2 } from "lucide-react";
import { useId } from "react";

import { Button } from "@/components/ui";
import { newLine, type LineDraft } from "@/lib/invoice";
import type { Kind } from "@/lib/types";

import { GST_OPTIONS, inr, OLD_GST_OPTIONS, trimDec } from "./draft";
import { LineNameInput } from "./LineNameInput";

// One grid template for the heading row and every line, so the columns line up on wide screens.
const WIDE_COLUMNS = "@4xl:grid-cols-[minmax(0,3fr)_5.5rem_5rem_4.5rem_7rem_6rem_7rem_2.75rem]";

/** The "Items" section: one row per bill line, with the line amount (in paise) computed by the parent. */
export function LineItems({
  lines,
  kind,
  errors,
  lineTotals,
  setLines,
}: {
  lines: LineDraft[];
  kind: Kind;
  errors: Record<string, string>;
  lineTotals: (number | null)[];
  setLines: (update: (lines: LineDraft[]) => LineDraft[]) => void;
}) {
  const setLine = (i: number, patch: Partial<LineDraft>) => setLines((ls) => ls.map((l, j) => (j === i ? { ...l, ...patch } : l)));
  // Removing the last line leaves one empty line, so the form always has a row to type in.
  const removeLine = (i: number) => setLines((ls) => (ls.length > 1 ? ls.filter((_, j) => j !== i) : [newLine()]));
  // A new line starts with the previous line's GST rate: bills usually repeat it.
  const addLine = () => setLines((ls) => [...ls, newLine({ gst_percent: ls.at(-1)?.gst_percent ?? "5" })]);

  return (
    <section aria-labelledby="lines-heading" className="@container rounded-xl border border-border p-4 sm:p-6">
      <div className="mb-3 flex items-center justify-between">
        <h2 id="lines-heading" className="font-display text-lg">
          Items
        </h2>
        <span className="text-sm text-muted">Rates before GST</span>
      </div>
      {errors.lines && <p className="mb-3 text-sm text-negative">{errors.lines}</p>}

      {/* Column headings on wide screens; each field keeps its own label for screen readers */}
      <div className={clsx("hidden gap-2 border-b border-border pb-2 text-xs font-semibold uppercase tracking-wider text-muted @4xl:grid", WIDE_COLUMNS)} aria-hidden>
        <span>Item</span>
        <span>HSN</span>
        <span>Qty</span>
        <span>Unit</span>
        <span>Rate (₹)</span>
        <span>GST</span>
        <span className="text-right">Amount</span>
        <span />
      </div>

      <ol className="divide-y divide-border">
        {lines.map((l, i) => {
          const err = (f: string) => errors[`lines.${i}.${f}`];
          const lineTotal = lineTotals[i];
          // Keep an unusual rate (e.g. read from a scanned bill) selectable instead of silently changing it.
          const gstOptions = [...GST_OPTIONS, ...OLD_GST_OPTIONS];
          if (l.gst_percent && !gstOptions.includes(l.gst_percent)) gstOptions.push(l.gst_percent);
          return (
            <li key={l.key} className={clsx("grid grid-cols-2 gap-x-3 gap-y-3 py-4 @md:grid-cols-4 @4xl:items-start @4xl:gap-2 @4xl:py-3", WIDE_COLUMNS)}>
              <div className="col-span-2 @md:col-span-4 @4xl:col-span-1">
                <LineNameInput
                  label={`Item ${i + 1}`}
                  labelClassName="@4xl:sr-only"
                  value={l.name}
                  suggest={kind !== "expense"}
                  error={err("name")}
                  onChange={(v) => setLine(i, { name: v, product_id: null })}
                  onPick={(p) =>
                    // Picking a saved product fills in its HSN, unit and usual GST rate.
                    setLine(i, {
                      name: p.name,
                      product_id: p.id,
                      hsn: p.hsn ?? l.hsn,
                      unit: p.unit,
                      gst_percent: p.default_gst_percent != null ? trimDec(p.default_gst_percent) : l.gst_percent,
                    })
                  }
                />
              </div>
              <Cell label="HSN" error={err("hsn")}>
                {(id) => <input id={id} inputMode="numeric" value={l.hsn} maxLength={10} onChange={(e) => setLine(i, { hsn: e.target.value })} className={inputCls(err("hsn"))} />}
              </Cell>
              <Cell label="Qty" error={err("qty")}>
                {(id) => <input id={id} inputMode="decimal" value={l.qty} onChange={(e) => setLine(i, { qty: e.target.value })} className={inputCls(err("qty"))} />}
              </Cell>
              <Cell label="Unit" error={err("unit")}>
                {(id) => <input id={id} value={l.unit} maxLength={16} onChange={(e) => setLine(i, { unit: e.target.value })} className={inputCls(err("unit"))} />}
              </Cell>
              <Cell label="Rate (₹)" error={err("rate_before_gst")}>
                {(id) => (
                  <input id={id} inputMode="decimal" placeholder="0.00" value={l.rate_before_gst} onChange={(e) => setLine(i, { rate_before_gst: e.target.value })} className={inputCls(err("rate_before_gst"))} />
                )}
              </Cell>
              <Cell label="GST" error={err("gst_percent")}>
                {(id) => (
                  <select id={id} value={l.gst_percent} onChange={(e) => setLine(i, { gst_percent: e.target.value })} className={inputCls(err("gst_percent"))}>
                    {gstOptions.map((g) => (
                      <option key={g} value={g}>
                        {g}%{OLD_GST_OPTIONS.includes(g) ? " (old)" : ""}
                      </option>
                    ))}
                  </select>
                )}
              </Cell>
              <div className="flex min-h-11 flex-col justify-center @md:col-span-1 @4xl:items-end">
                <span className="text-xs text-muted @4xl:sr-only">Amount</span>
                <span className="tabular font-semibold">{lineTotal == null ? "—" : inr(lineTotal)}</span>
              </div>
              <div className="col-span-2 flex justify-end @md:col-span-1 @4xl:col-span-1">
                <button
                  type="button"
                  onClick={() => removeLine(i)}
                  className="grid size-11 place-items-center rounded-lg text-muted hover:bg-surface hover:text-negative"
                  aria-label={`Remove item ${i + 1}${l.name ? ` (${l.name})` : ""}`}
                >
                  <Trash2 className="size-4" aria-hidden />
                </button>
              </div>
            </li>
          );
        })}
      </ol>
      <Button type="button" variant="secondary" onClick={addLine}>
        <Plus className="size-4" aria-hidden /> Add item
      </Button>
    </section>
  );
}

const inputCls = (error?: string) =>
  clsx("block min-h-11 w-full rounded-lg border bg-bg px-2.5 text-base tabular", error ? "border-negative" : "border-border focus:border-fg");

/** A labelled input cell; the label is visible on small screens and screen-reader-only on wide ones. */
function Cell({ label, error, children }: { label: string; error?: string; children: (id: string) => React.ReactNode }) {
  const id = useId();
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="mb-1 block text-sm font-semibold @4xl:sr-only">
        {label}
      </label>
      {children(id)}
      {error && <p className="mt-1 text-xs text-negative">{error}</p>}
    </div>
  );
}
