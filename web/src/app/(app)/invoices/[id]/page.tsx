"use client";

import { ArrowLeft, Pencil, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { KindBadge, PaymentBadge } from "@/components/invoice/badges";
import { draftFromInvoice } from "@/components/invoice/draft";
import { InvoiceForm } from "@/components/invoice/InvoiceForm";
import { Alert, Button, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import { formatINR } from "@/lib/money";
import { KIND_LABEL, n, PARTY_LABEL, type Invoice } from "@/lib/types";

const inr = (v: string) => formatINR(n(v), 2);

function InvoiceView() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const params = useSearchParams();
  const [inv, setInv] = useState<Invoice | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [saved, setSaved] = useState(params.get("saved") === "1");

  useEffect(() => {
    api<Invoice>(`/api/invoices/${id}`)
      .then(setInv)
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load invoice"));
  }, [id]);

  async function remove() {
    setDeleting(true);
    try {
      await api(`/api/invoices/${id}`, { method: "DELETE" });
      router.replace("/invoices");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not delete");
      setDeleting(false);
    }
  }

  if (error && !inv) {
    return (
      <>
        <PageHeader title="Invoice" />
        <Alert>{error}</Alert>
        <Link href="/invoices" className="mt-4 inline-flex min-h-11 items-center gap-2 font-semibold text-accent">
          <ArrowLeft className="size-4" aria-hidden /> All invoices
        </Link>
      </>
    );
  }
  if (!inv) return <p className="text-muted" role="status">Loading…</p>;

  if (editing) {
    return (
      <>
        <PageHeader title="Edit invoice" />
        <InvoiceForm
          initial={draftFromInvoice(inv)}
          submitLabel="Save changes"
          onCancel={() => setEditing(false)}
          onSubmit={async (payload) => {
            const updated = await api<Invoice>(`/api/invoices/${id}`, { method: "PUT", json: payload });
            setInv(updated);
            setEditing(false);
            setSaved(true);
            window.scrollTo({ top: 0 });
          }}
        />
      </>
    );
  }

  const title = inv.party_name || (inv.kind === "expense" ? inv.expense_category : null) || (inv.kind === "sale" ? "Walk-in customer" : KIND_LABEL[inv.kind]);
  const inter = inv.supply_type === "inter";
  return (
    <>
      <Link href="/invoices" className="mb-2 inline-flex min-h-11 items-center gap-2 text-sm font-semibold text-muted hover:text-fg">
        <ArrowLeft className="size-4" aria-hidden /> Invoices
      </Link>
      <PageHeader
        title={title}
        subtitle={`${KIND_LABEL[inv.kind]} · ${formatDate(inv.date)}${inv.invoice_number ? ` · ${inv.invoice_number}` : ""}`}
        actions={
          <>
            <Button variant="secondary" onClick={() => setEditing(true)}>
              <Pencil className="size-4" aria-hidden /> Edit
            </Button>
            {!confirmDelete ? (
              <Button variant="ghost" onClick={() => setConfirmDelete(true)}>
                <Trash2 className="size-4" aria-hidden /> Delete
              </Button>
            ) : (
              <span className="flex items-center gap-2 rounded-lg border border-negative/40 px-2" role="group" aria-label="Confirm delete">
                <span className="text-sm">Delete for good?</span>
                <Button variant="primary" loading={deleting} onClick={remove}>
                  Delete
                </Button>
                <Button variant="ghost" onClick={() => setConfirmDelete(false)}>
                  Keep
                </Button>
              </span>
            )}
          </>
        }
      />

      <div className="space-y-4">
        {saved && <Alert tone="success">Saved.</Alert>}
        {error && <Alert>{error}</Alert>}
        {inv.total_mismatch && inv.printed_total && (
          <Alert>
            The printed total {inr(inv.printed_total)} differs from the computed total {inr(inv.grand_total)} by more than 1%.
          </Alert>
        )}
      </div>

      <div className="mt-4 grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <section aria-labelledby="items-h" className="min-w-0 rounded-xl border border-border">
          <h2 id="items-h" className="border-b border-border px-4 py-3 font-display text-lg">
            Items
          </h2>
          <ul className="divide-y divide-border">
            {inv.items.map((i) => (
              <li key={i.id} className="flex items-start justify-between gap-4 px-4 py-3">
                <div className="min-w-0">
                  <p className="font-semibold">{i.name}</p>
                  <p className="text-sm text-muted">
                    {Number(i.qty)} {i.unit} × {inr(i.rate_before_gst)} · GST {Number(i.gst_percent)}%{i.hsn ? ` · HSN ${i.hsn}` : ""}
                  </p>
                </div>
                <p className="shrink-0 font-semibold tabular">{inr(i.line_total)}</p>
              </li>
            ))}
          </ul>
        </section>

        <aside className="space-y-4">
          <section aria-labelledby="tot-h" className="rounded-xl bg-fg p-5 text-bg">
            <h2 id="tot-h" className="text-sm font-semibold uppercase tracking-wider opacity-70">
              Total
            </h2>
            <p className="mt-1 font-display text-3xl">{inr(inv.grand_total)}</p>
            <dl className="mt-4 space-y-1.5 text-[15px]">
              <Line label="Before GST" value={inr(inv.taxable_value)} />
              {inter ? <Line label="IGST" value={inr(inv.igst)} /> : (
                <>
                  <Line label="CGST" value={inr(inv.cgst)} />
                  <Line label="SGST" value={inr(inv.sgst)} />
                </>
              )}
              {n(inv.round_off) !== 0 && <Line label="Round-off" value={inr(inv.round_off)} />}
              {inv.printed_total && <Line label="Printed total" value={inr(inv.printed_total)} />}
            </dl>
          </section>

          <section aria-labelledby="det-h" className="rounded-xl border border-border p-5">
            <h2 id="det-h" className="sr-only">Details</h2>
            <dl className="space-y-3 text-[15px]">
              <Detail label="Type"><KindBadge kind={inv.kind} /></Detail>
              <Detail label={PARTY_LABEL[inv.kind]}>{inv.party_name ?? "—"}</Detail>
              {inv.party_gstin && <Detail label="GSTIN"><span className="tabular">{inv.party_gstin}</span></Detail>}
              <Detail label="Supply">{inter ? "Other state (IGST)" : "Within state (CGST + SGST)"}</Detail>
              {inv.expense_category && <Detail label="Category">{inv.expense_category}</Detail>}
              <Detail label="Payment">
                <PaymentBadge inv={inv} />
                {inv.due_date && <span className="block text-sm text-muted">Due {formatDate(inv.due_date)}</span>}
              </Detail>
              <Detail label="Added">
                {inv.source === "upload" ? "Scanned bill" : inv.source === "seed" ? "Demo data" : "By hand"}
                {inv.upload_id && (
                  <a href={`/api/uploads/${inv.upload_id}/file`} target="_blank" rel="noreferrer" className="ml-2 font-semibold text-accent underline">
                    View original
                  </a>
                )}
              </Detail>
              {inv.notes && <Detail label="Notes"><span className="whitespace-pre-wrap">{inv.notes}</span></Detail>}
            </dl>
          </section>
        </aside>
      </div>
    </>
  );
}

function Line({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="opacity-80">{label}</dt>
      <dd className="tabular">{value}</dd>
    </div>
  );
}

function Detail({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs font-semibold uppercase tracking-wider text-muted">{label}</dt>
      <dd className="mt-0.5">{children}</dd>
    </div>
  );
}

export default function InvoicePage() {
  return (
    <Suspense>
      <InvoiceView />
    </Suspense>
  );
}
