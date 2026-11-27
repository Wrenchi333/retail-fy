// The invoice form's editable state ("draft") and how it becomes an API request.
// Inputs are kept as strings while the user types; numbers are parsed only in toPayload/validate.
import { newLine, paiseFrom, type LineDraft } from "@/lib/invoice";
import { formatINR } from "@/lib/money";
import type { Invoice, Kind, PaymentStatus } from "@/lib/types";
import { gstinSchema } from "@/lib/validation";

// GST 2.0 slabs (from 22 Sep 2025). 12% and 28% are kept so older bills can still be entered.
export const GST_OPTIONS = ["0", "0.25", "3", "5", "18", "40"];
export const OLD_GST_OPTIONS = ["12", "28"];

/** Formats an amount held in paise (1 rupee = 100 paise) as ₹1,234.50. */
export const inr = (paise: number) => formatINR(paise / 100, 2);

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

/** Today's date as YYYY-MM-DD in the browser's local time zone (toISOString alone would give the UTC date). */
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

/** "5.000" → "5", "2.50" → "2.5": the API sends fixed decimals, the form shows short numbers. */
export const trimDec = (v: string) => (v.includes(".") ? v.replace(/\.?0+$/, "") : v);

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

/** Builds the POST/PUT body. Blank lines are dropped; empty optional fields become null. */
export function toPayload(d: InvoiceDraft, interState: boolean, allowDuplicate = false) {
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
    // true after the user saw the "already saved" warning and chose Save anyway
    allow_duplicate: allowDuplicate,
    lines: d.lines
      .filter((l) => l.name.trim() || l.rate_before_gst.trim())
      .map((l) => ({
        product_id: d.kind === "expense" ? null : l.product_id, // expenses are not stock items
        name: l.name.trim(),
        hsn: l.hsn.replace(/\D/g, "") || null,
        qty: l.qty.trim().replace(/,/g, ""),
        unit: l.unit.trim() || "pcs",
        rate_before_gst: l.rate_before_gst.trim().replace(/,/g, ""),
        gst_percent: l.gst_percent,
      })),
  };
}

export type InvoicePayload = ReturnType<typeof toPayload>;

/** Client-side checks before sending (the API validates again). Keys are field names, or `lines.<i>.<field>`. */
export function validate(d: InvoiceDraft): Record<string, string> {
  const e: Record<string, string> = {};
  if (!d.date) e.date = "Enter the invoice date";
  else if (d.date > todayIso()) e.date = "Date is in the future";
  else if (d.date < "2017-07-01") e.date = "Date is before GST began (1 Jul 2017)";
  const g = gstinSchema.safeParse(d.party_gstin);
  if (!g.success) e.party_gstin = g.error.issues[0].message;
  // the first 2 digits of a GSTIN are the state code
  else if (g.data && d.party_state_code && !g.data.startsWith(d.party_state_code)) e.party_gstin = "GSTIN doesn't match the state";
  if (d.payment_status === "unpaid" && d.due_date && d.due_date < d.date) e.due_date = "Due date is before the invoice date";
  if (d.printed_total.trim() && paiseFrom(d.printed_total.replace(/,/g, "")) === null) e.printed_total = "Enter an amount like 1234.50";
  // the API accepts round-off between -10 and +10 rupees
  if (!/^-?\d{0,2}(\.\d{0,2})?$/.test(d.round_off.trim() || "0")) e.round_off = "Round-off is at most ±10";
  const used = d.lines.filter((l) => l.name.trim() || l.rate_before_gst.trim());
  if (!used.length) e.lines = "Add at least one line";
  d.lines.forEach((l, i) => {
    if (!(l.name.trim() || l.rate_before_gst.trim())) return; // untouched blank line: ignored, not an error
    if (!l.name.trim()) e[`lines.${i}.name`] = "Enter the item";
    if (!/^\d{0,7}(\.\d{0,3})?$/.test(l.qty.trim()) || !(Number(l.qty) > 0)) e[`lines.${i}.qty`] = "Qty > 0";
    if (!/^\d{1,9}(\.\d{0,2})?$/.test(l.rate_before_gst.trim().replace(/,/g, ""))) e[`lines.${i}.rate_before_gst`] = "Enter a rate";
  });
  return e;
}
