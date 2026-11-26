import clsx from "clsx";

import { KIND_LABEL, type InvoiceSummary, type Kind } from "@/lib/types";

export function KindBadge({ kind }: { kind: Kind }) {
  return (
    <span
      className={clsx(
        "inline-flex items-center rounded px-1.5 py-0.5 text-xs font-semibold",
        kind === "sale" ? "bg-fg text-bg" : kind === "purchase" ? "bg-surface text-fg ring-1 ring-border" : "text-muted ring-1 ring-border",
      )}
    >
      {KIND_LABEL[kind]}
    </span>
  );
}

/** Payment state: text + symbol, never colour alone. */
export function PaymentBadge({ inv }: { inv: Pick<InvoiceSummary, "kind" | "payment_status" | "overdue"> }) {
  if (inv.payment_status === "paid") return <span className="text-sm text-muted">✓ Paid</span>;
  const label = inv.kind === "sale" ? "To receive" : "To pay";
  return (
    <span className={clsx("text-sm font-semibold", inv.overdue ? "text-negative" : "text-fg")}>
      {inv.overdue ? `! Overdue · ${label.toLowerCase()}` : `○ ${label}`}
    </span>
  );
}
