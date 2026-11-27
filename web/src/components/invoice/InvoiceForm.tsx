"use client";

// The add/edit bill form, used for manual entry, editing a saved bill and reviewing a scanned one.
// State and payload logic: ./draft.ts · items table: ./LineItems.tsx · totals card: ./TotalsPanel.tsx
import { useEffect, useId, useMemo, useState } from "react";

import { useSession } from "@/components/AppShell";
import { Segmented } from "@/components/Segmented";
import { Alert, Button, SelectField, TextField } from "@/components/ui";
import { api, ApiError, type State } from "@/lib/api";
import { invoiceTotals, paiseFrom, totalMismatch } from "@/lib/invoice";
import { PARTY_LABEL } from "@/lib/types";

import { todayIso, toPayload, validate, type InvoiceDraft, type InvoicePayload } from "./draft";
import { LineItems } from "./LineItems";
import { TotalsPanel } from "./TotalsPanel";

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
  /** Saves the bill; throw an ApiError to show its message (a 409 "duplicate_invoice" shows the duplicate warning). */
  onSubmit: (payload: InvoicePayload) => Promise<void>;
  onCancel?: () => void;
  extraActions?: React.ReactNode;
  banner?: React.ReactNode;
}) {
  const { me } = useSession();
  const notesId = useId();
  const [d, setD] = useState<InvoiceDraft>(initial);
  const [states, setStates] = useState<State[]>([]);
  const [categories, setCategories] = useState<string[]>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [duplicate, setDuplicate] = useState<{ id: string; message: string } | null>(null);

  useEffect(() => {
    // Dropdown lists; the form still works with defaults if these fail.
    api<State[]>("/api/meta/states").then(setStates).catch(() => undefined);
    api<string[]>("/api/meta/expense-categories").then(setCategories).catch(() => undefined);
  }, []);

  const set = <K extends keyof InvoiceDraft>(k: K, v: InvoiceDraft[K]) => setD((p) => ({ ...p, [k]: v }));

  // Party state: chosen, else the first 2 digits of their GSTIN. A different state from the shop's
  // means an inter-state bill (IGST); the same state means CGST + SGST.
  const gstinState = /^\d{2}/.test(d.party_gstin.trim()) ? d.party_gstin.trim().slice(0, 2) : "";
  const partyState = d.party_state_code || gstinState;
  const interState = partyState ? partyState !== me.shop.state_code : d.supply_type === "inter";

  // All amounts below are in paise.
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
      // The API found a saved bill with the same number and party: ask before saving it twice.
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

      <LineItems
        lines={d.lines}
        kind={d.kind}
        errors={errors}
        lineTotals={totals.lineTotals}
        setLines={(update) => setD((p) => ({ ...p, lines: update(p.lines) }))}
      />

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
            <label htmlFor={notesId} className="mb-1.5 block text-sm font-semibold">
              Notes (optional)
            </label>
            <textarea id={notesId} rows={3} maxLength={2000} value={d.notes} onChange={(e) => set("notes", e.target.value)} className="block w-full rounded-lg border border-border bg-bg px-3 py-2 text-base focus:border-fg" />
          </div>
        </section>

        <TotalsPanel
          totals={totals}
          interState={interState}
          roundOff={d.round_off}
          printedTotal={d.printed_total}
          printed={printed}
          mismatch={mismatch}
          errors={errors}
          onRoundOffChange={(v) => set("round_off", v)}
          onPrintedTotalChange={(v) => set("printed_total", v)}
        />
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
