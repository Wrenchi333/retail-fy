"use client";

import clsx from "clsx";
import { AlertTriangle, Plus, Trash2 } from "lucide-react";
import { useEffect, useId, useMemo, useState } from "react";

import { useSession } from "@/components/AppShell";
import { Segmented } from "@/components/Segmented";
import { Alert, Button, SelectField, TextField } from "@/components/ui";
import { api, ApiError, type State } from "@/lib/api";
import { invoiceTotals, newLine, paiseFrom, rupeeRoundOff, totalMismatch, type LineDraft } from "@/lib/invoice";
import { formatINR } from "@/lib/money";
import { PARTY_LABEL, type Invoice, type Kind, type PaymentStatus } from "@/lib/types";
import { gstinSchema } from "@/lib/validation";

import { LineNameInput } from "./LineNameInput";

const GST_OPTIONS = ["0", "0.25", "3", "5", "18", "40"];
const OLD_GST_OPTIONS = ["12", "28"]; // bills dated before 22 Sep 2025
const inr = (paise: number) => formatINR(paise / 100, 2);

export type InvoiceDraft = {
  kind: Kind;
  invoice_number: string;
  date: string;
  party_name: string;
  party_gstin: string;
  party_state_code: string;
  /** Used only when the party's state is unknown (e.g. the bill shows IGST but no GSTIN). */
  supply_type: "" | "intra" | "inter";
  expense_category: string;
  payment_status: PaymentStatus;
  due_date: string;
  notes: string;
  printed_total: string;
  round_off: string;
  lines: LineDraft[];
};

export function todayIso(): string {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

export function emptyDraft(kind: Kind = "sale"): InvoiceDraft {
  return {
    kind,
    invoice_number: "",
    date: todayIso(),
    party_name: "",
    party_gstin: "",
    party_state_code: "",
    supply_type: "",
    expense_category: kind === "expense" ? "Other" : "",
    payment_status: "paid",
    due_date: "",
    notes: "",
    printed_total: "",
    round_off: "0",
    lines: [newLine()],
  };
}

const trimDec = (v: string) => (v.includes(".") ? v.replace(/\.?0+$/, "") : v);

export function draftFromInvoice(inv: Invoice): InvoiceDraft {
  return {
    kind: inv.kind,
    invoice_number: inv.invoice_number ?? "",
    date: inv.date,
    party_name: inv.party_name ?? "",
    party_gstin: inv.party_gstin ?? "",
    party_state_code: inv.party_state_code ?? "",
    supply_type: inv.party_state_code ? "" : inv.supply_type,
    expense_category: inv.expense_category ?? "",
    payment_status: inv.payment_status,
    due_date: inv.due_date ?? "",
    notes: inv.notes ?? "",
    printed_total: inv.printed_total ?? "",
    round_off: inv.round_off,
    lines: inv.items.map((i) =>
      newLine({
        product_id: i.product_id,
        name: i.name,
        hsn: i.hsn ?? "",
        qty: trimDec(i.qty),
        unit: i.unit,
        rate_before_gst: i.rate_before_gst,
        gst_percent: trimDec(i.gst_percent),
      }),
    ),
  };
}

function toPayload(d: InvoiceDraft, interState: boolean, allowDuplicate = false) {
  const gstin = gstinSchema.safeParse(d.party_gstin);
  return {
    kind: d.kind,
    invoice_number: d.invoice_number.trim() || null,
    date: d.date,
    party_name: d.party_name.trim() || null,
    party_gstin: gstin.success && gstin.data ? gstin.data : null,
    party_state_code: d.party_state_code || null,
    supply_type: interState ? "inter" : "intra",
    expense_category: d.kind === "expense" ? d.expense_category || "Other" : null,
    payment_status: d.payment_status,
    due_date: d.payment_status === "unpaid" && d.due_date ? d.due_date : null,
    notes: d.notes.trim() || null,
    printed_total: d.printed_total.trim() ? d.printed_total.trim().replace(/,/g, "") : null,
    round_off: d.round_off.trim() || "0",
    allow_duplicate: allowDuplicate,
    lines: d.lines
      .filter((l) => l.name.trim() || l.rate_before_gst.trim())
      .map((l) => ({
        product_id: d.kind === "expense" ? null : l.product_id,
        name: l.name.trim(),
        hsn: l.hsn.replace(/\D/g, "") || null,
        qty: l.qty.trim().replace(/,/g, ""),
        unit: l.unit.trim() || "pcs",
        rate_before_gst: l.rate_before_gst.trim().replace(/,/g, ""),
        gst_percent: l.gst_percent,
      })),
  };
}

/** Client-side checks before sending (the API validates again). */
function validate(d: InvoiceDraft): Record<string, string> {
  const e: Record<string, string> = {};
  if (!d.date) e.date = "Enter the invoice date";
  else if (d.date > todayIso()) e.date = "Date is in the future";
  else if (d.date < "2017-07-01") e.date = "Date is before GST began (1 Jul 2017)";
  const g = gstinSchema.safeParse(d.party_gstin);
  if (!g.success) e.party_gstin = g.error.issues[0].message;
  else if (g.data && d.party_state_code && !g.data.startsWith(d.party_state_code)) e.party_gstin = "GSTIN doesn't match the state";
  if (d.payment_status === "unpaid" && d.due_date && d.due_date < d.date) e.due_date = "Due date is before the invoice date";
  if (d.printed_total.trim() && paiseFrom(d.printed_total.replace(/,/g, "")) === null) e.printed_total = "Enter an amount like 1234.50";
  if (!/^-?\d{0,2}(\.\d{0,2})?$/.test(d.round_off.trim() || "0")) e.round_off = "Round-off is at most ±10";
  const used = d.lines.filter((l) => l.name.trim() || l.rate_before_gst.trim());
  if (!used.length) e.lines = "Add at least one line";
  d.lines.forEach((l, i) => {
    if (!(l.name.trim() || l.rate_before_gst.trim())) return;
    if (!l.name.trim()) e[`lines.${i}.name`] = "Enter the item";
    if (!/^\d{0,7}(\.\d{0,3})?$/.test(l.qty.trim()) || !(Number(l.qty) > 0)) e[`lines.${i}.qty`] = "Qty > 0";
    if (!/^\d{1,9}(\.\d{0,2})?$/.test(l.rate_before_gst.trim().replace(/,/g, ""))) e[`lines.${i}.rate_before_gst`] = "Enter a rate";
  });
  return e;
}

export function InvoiceForm({
  initial,
  submitLabel,
  onSubmit,
  onCancel,
  extraActions,
  banner,
}: {
  initial: InvoiceDraft;
  submitLabel: string;
  onSubmit: (payload: ReturnType<typeof toPayload>) => Promise<void>;
  onCancel?: () => void;
  extraActions?: React.ReactNode;
  banner?: React.ReactNode;
}) {
  const { me } = useSession();
  const ids = { notes: useId() };
  const [d, setD] = useState<InvoiceDraft>(initial);
  const [states, setStates] = useState<State[]>([]);
  const [categories, setCategories] = useState<string[]>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [duplicate, setDuplicate] = useState<{ id: string; message: string } | null>(null);

  useEffect(() => {
    api<State[]>("/api/meta/states").then(setStates).catch(() => undefined);
    api<string[]>("/api/meta/expense-categories").then(setCategories).catch(() => undefined);
  }, []);

  const set = <K extends keyof InvoiceDraft>(k: K, v: InvoiceDraft[K]) => setD((p) => ({ ...p, [k]: v }));
  const setLine = (i: number, patch: Partial<LineDraft>) =>
    setD((p) => ({ ...p, lines: p.lines.map((l, j) => (j === i ? { ...l, ...patch } : l)) }));

  // Party state: chosen, else from the GSTIN. Inter-state when it differs from the shop's state.
  const gstinState = /^\d{2}/.test(d.party_gstin.trim()) ? d.party_gstin.trim().slice(0, 2) : "";
  const partyState = d.party_state_code || gstinState;
  const interState = partyState ? partyState !== me.shop.state_code : d.supply_type === "inter";

  const totals = useMemo(() => invoiceTotals(d.lines, interState, d.round_off), [d.lines, interState, d.round_off]);
  const printed = d.printed_total.trim() ? paiseFrom(d.printed_total.replace(/,/g, "")) : null;
  const mismatch = totalMismatch(printed, totals.total);

  async function submit(e: React.FormEvent | null, allowDuplicate = false) {
    e?.preventDefault();
    setFormError(null);
    setDuplicate(null);
    const errs = validate(d);
    setErrors(errs);
    if (Object.keys(errs).length) {
      setFormError("Please fix the highlighted fields.");
      return;
    }
    setBusy(true);
    try {
      await onSubmit(toPayload(d, interState, allowDuplicate));
    } catch (err) {
      if (err instanceof ApiError && err.status === 409 && err.data?.code === "duplicate_invoice") {
        setDuplicate({ id: String(err.data.duplicate_of), message: err.message });
        setBusy(false);
        return;
      }
      if (err instanceof ApiError) {
        setErrors(err.fields);
        setFormError(err.message);
      } else setFormError("Could not save");
      setBusy(false);
    }
  }

  const partyLabel = PARTY_LABEL[d.kind];
  return (
    <form onSubmit={submit} noValidate className="@container space-y-6">
      {banner}
      {formError && <Alert>{formError}</Alert>}
      {duplicate && (
        <div role="alert" className="rounded-xl border border-accent/50 bg-accent-soft p-4">
          <p className="font-semibold">Looks like this bill is already saved</p>
          <p className="mt-1 text-sm">{duplicate.message} Saving it again would count it twice.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <a href={`/invoices/${duplicate.id}`} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center rounded-lg border border-border bg-bg px-3 text-sm font-semibold">
              Open the saved bill
            </a>
            <Button type="button" variant="secondary" loading={busy} onClick={() => submit(null, true)}>
              Save anyway
            </Button>
          </div>
        </div>
      )}

      <section aria-labelledby="hdr" className="rounded-xl border border-border p-4 sm:p-6">
        <h2 id="hdr" className="sr-only">
          Invoice details
        </h2>
        <Segmented
          legend="Type"
          value={d.kind}
          onChange={(k) => setD((p) => ({ ...p, kind: k, expense_category: k === "expense" ? p.expense_category || "Other" : "" }))}
          options={[
            { value: "sale", label: "Sale" },
            { value: "purchase", label: "Purchase" },
            { value: "expense", label: "Expense" },
          ]}
          className="max-w-md"
        />
        <div className="mt-5 grid gap-4 @lg:grid-cols-2 @3xl:grid-cols-3">
          <TextField label="Invoice / bill no." value={d.invoice_number} onChange={(e) => set("invoice_number", e.target.value)} maxLength={64} error={errors.invoice_number} />
          <TextField label="Date" type="date" value={d.date} max={todayIso()} onChange={(e) => set("date", e.target.value)} error={errors.date} />
          {d.kind === "expense" && (
            <SelectField label="Category" value={d.expense_category} onChange={(e) => set("expense_category", e.target.value)}>
              {(categories.length ? categories : ["Other"]).map((c) => (
                <option key={c}>{c}</option>
              ))}
            </SelectField>
          )}
          <TextField label={partyLabel} value={d.party_name} onChange={(e) => set("party_name", e.target.value)} maxLength={200} error={errors.party_name} />
          <TextField
            label={`${partyLabel} GSTIN (optional)`}
            value={d.party_gstin}
            onChange={(e) => set("party_gstin", e.target.value.toUpperCase())}
            maxLength={15}
            autoCapitalize="characters"
            spellCheck={false}
            error={errors.party_gstin}
          />
          <SelectField
            label={`${partyLabel} state`}
            value={partyState}
            onChange={(e) => setD((p) => ({ ...p, party_state_code: e.target.value, supply_type: "" }))}
            error={errors.party_state_code}
          >
            <option value="">Same as my shop</option>
            {states.map((s) => (
              <option key={s.code} value={s.code}>
                {s.name}
              </option>
            ))}
          </SelectField>
        </div>
        <p className="mt-3 text-sm text-muted" aria-live="polite">
          {interState ? "Other state → IGST" : `Within ${me.shop.state_name || "your state"} → CGST + SGST`}
        </p>
      </section>

      <section aria-labelledby="lines-heading" className="@container rounded-xl border border-border p-4 sm:p-6">
        <div className="mb-3 flex items-center justify-between">
          <h2 id="lines-heading" className="font-display text-lg">
            Items
          </h2>
          <span className="text-sm text-muted">Rates before GST</span>
        </div>
        {errors.lines && <p className="mb-3 text-sm text-negative">{errors.lines}</p>}

        {/* Column headings on wide screens; each field keeps its own label for screen readers */}
        <div className="hidden gap-2 border-b border-border pb-2 text-xs font-semibold uppercase tracking-wider text-muted @4xl:grid @4xl:grid-cols-[minmax(0,3fr)_5.5rem_5rem_4.5rem_7rem_6rem_7rem_2.75rem]" aria-hidden>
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
          {d.lines.map((l, i) => {
            const err = (f: string) => errors[`lines.${i}.${f}`];
            const lineTotal = totals.lineTotals[i];
            const gstOptions = [...GST_OPTIONS, ...OLD_GST_OPTIONS];
            if (l.gst_percent && !gstOptions.includes(l.gst_percent)) gstOptions.push(l.gst_percent);
            return (
              <li key={l.key} className="grid grid-cols-2 gap-x-3 gap-y-3 py-4 @md:grid-cols-4 @4xl:grid-cols-[minmax(0,3fr)_5.5rem_5rem_4.5rem_7rem_6rem_7rem_2.75rem] @4xl:items-start @4xl:gap-2 @4xl:py-3">
                <div className="col-span-2 @md:col-span-4 @4xl:col-span-1">
                  <LineNameInput
                    label={`Item ${i + 1}`}
                    labelClassName="@4xl:sr-only"
                    value={l.name}
                    suggest={d.kind !== "expense"}
                    error={err("name")}
                    onChange={(v) => setLine(i, { name: v, product_id: null })}
                    onPick={(p) =>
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
                    onClick={() => setD((p) => ({ ...p, lines: p.lines.length > 1 ? p.lines.filter((_, j) => j !== i) : [newLine()] }))}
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
        <Button type="button" variant="secondary" onClick={() => setD((p) => ({ ...p, lines: [...p.lines, newLine({ gst_percent: p.lines.at(-1)?.gst_percent ?? "5" })] }))}>
          <Plus className="size-4" aria-hidden /> Add item
        </Button>
      </section>

      <div className="grid gap-6 @4xl:grid-cols-[minmax(0,1fr)_24rem]">
        <section aria-labelledby="pay-heading" className="space-y-4 rounded-xl border border-border p-4 sm:p-6">
          <h2 id="pay-heading" className="font-display text-lg">
            Payment &amp; notes
          </h2>
          <Segmented
            legend="Payment"
            value={d.payment_status}
            onChange={(v) => set("payment_status", v)}
            options={[
              { value: "paid", label: "Paid" },
              { value: "unpaid", label: d.kind === "sale" ? "To receive" : "To pay" },
            ]}
            className="max-w-sm"
          />
          {d.payment_status === "unpaid" && (
            <TextField label="Due date (optional)" type="date" value={d.due_date} min={d.date} onChange={(e) => set("due_date", e.target.value)} error={errors.due_date} className="max-w-xs" />
          )}
          <div>
            <label htmlFor={ids.notes} className="mb-1.5 block text-sm font-semibold">
              Notes (optional)
            </label>
            <textarea id={ids.notes} rows={3} maxLength={2000} value={d.notes} onChange={(e) => set("notes", e.target.value)} className="block w-full rounded-lg border border-border bg-bg px-3 py-2 text-base focus:border-fg" />
          </div>
        </section>

        <section aria-labelledby="tot-heading" className="rounded-xl bg-fg p-5 text-bg sm:p-6">
          <h2 id="tot-heading" className="text-sm font-semibold uppercase tracking-wider opacity-70">
            Totals
          </h2>
          <dl className="mt-3 divide-y divide-current/15 text-[15px]">
            <Row label="Before GST" value={inr(totals.taxable)} />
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
                  onClick={() => {
                    const ro = rupeeRoundOff(totals.taxable + totals.tax);
                    set("round_off", (ro / 100).toFixed(2));
                  }}
                >
                  to ₹1
                </button>
              </dt>
              <dd>
                <input
                  id="round-off"
                  inputMode="decimal"
                  value={d.round_off}
                  onChange={(e) => set("round_off", e.target.value)}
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
              value={d.printed_total}
              onChange={(e) => set("printed_total", e.target.value)}
              aria-invalid={!!errors.printed_total || mismatch}
              aria-describedby={mismatch ? "mismatch-note" : undefined}
              className="block min-h-11 w-full rounded-lg border border-current/25 bg-transparent px-3 text-base tabular"
            />
            {errors.printed_total && <p className="mt-1 text-sm">{errors.printed_total}</p>}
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
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" loading={busy} className="min-w-40">
          {submitLabel}
        </Button>
        {onCancel && (
          <Button type="button" variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        )}
        <div className="ml-auto">{extraActions}</div>
      </div>
    </form>
  );
}

const inputCls = (error?: string) =>
  clsx("block min-h-11 w-full rounded-lg border bg-bg px-2.5 text-base tabular", error ? "border-negative" : "border-border focus:border-fg");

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

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-2">
      <dt className="opacity-80">{label}</dt>
      <dd className="tabular">{value}</dd>
    </div>
  );
}
