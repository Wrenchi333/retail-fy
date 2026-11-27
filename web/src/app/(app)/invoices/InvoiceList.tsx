"use client";

import clsx from "clsx";
import { ChevronLeft, ChevronRight, Plus, ScanLine, Search } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useId, useState } from "react";

import { KindBadge, PaymentBadge } from "@/components/invoice/badges";
import { Alert, PageHeader, SelectField } from "@/components/ui";
import { api } from "@/lib/api";
import { dateRange, formatDate } from "@/lib/dates";
import { formatINR } from "@/lib/money";
import { n, PARTY_LABEL, type InvoicePage, type InvoiceSummary, type Kind } from "@/lib/types";

const TABS: { key: "" | Kind; label: string }[] = [
  { key: "", label: "All" },
  { key: "sale", label: "Sales" },
  { key: "purchase", label: "Purchases" },
  { key: "expense", label: "Expenses" },
];
const PAGE_SIZE = 25;

function party(inv: InvoiceSummary) {
  return inv.party_name || (inv.kind === "expense" ? inv.expense_category : null) || (inv.kind === "sale" ? "Walk-in customer" : "—");
}

export function InvoiceList() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const searchId = useId();

  const kind = (params.get("kind") ?? "") as "" | Kind;
  const range = params.get("range") ?? "";
  const status = params.get("status") ?? "";
  const page = Math.max(1, Number(params.get("page") ?? 1) || 1);
  const q = params.get("q") ?? "";

  const [query, setQuery] = useState(q);
  const [data, setData] = useState<InvoicePage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  function update(patch: Record<string, string>, resetPage = true) {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    if (resetPage) next.delete("page");
    router.replace(`${pathname}${next.size ? `?${next}` : ""}`, { scroll: false });
  }

  // Debounce search typing into the URL.
  useEffect(() => {
    if (query === q) return;
    const t = setTimeout(() => update({ q: query.trim() }), 300);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query]);

  useEffect(() => {
    const p = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
    if (kind) p.set("kind", kind);
    if (q) p.set("q", q);
    const r = dateRange(range);
    if (r.from) p.set("from", r.from);
    if (r.to) p.set("to", r.to);
    if (status === "overdue") p.set("overdue", "true");
    else if (status) p.set("payment_status", status);
    setLoading(true);
    let live = true;
    api<InvoicePage>(`/api/invoices?${p}`)
      .then((res) => live && (setData(res), setError(null)))
      .catch((e) => live && setError(e instanceof Error ? e.message : "Could not load invoices"))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [kind, q, range, status, page]);

  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  const first = data && data.total ? (page - 1) * PAGE_SIZE + 1 : 0;
  const last = data ? Math.min(page * PAGE_SIZE, data.total) : 0;

  return (
    <>
      <PageHeader
        title="Invoices"
        subtitle="Sales, purchases and expenses"
        actions={
          <>
            <Link href="/scan" className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-border px-4 font-semibold hover:bg-surface">
              <ScanLine className="size-4" aria-hidden /> Scan
            </Link>
            <Link href={`/invoices/new${kind ? `?kind=${kind}` : ""}`} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-accent px-4 font-semibold text-accent-fg hover:brightness-110">
              <Plus className="size-4" aria-hidden /> New invoice
            </Link>
          </>
        }
      />

      <nav aria-label="Invoice type" className="-mx-4 mb-4 overflow-x-auto px-4 sm:mx-0 sm:px-0">
        <ul className="flex min-w-max gap-1 border-b border-border">
          {TABS.map((t) => {
            const active = kind === t.key;
            const count = data ? data.counts[t.key || "all"] : null;
            return (
              <li key={t.key}>
                <button
                  type="button"
                  onClick={() => update({ kind: t.key })}
                  aria-current={active ? "page" : undefined}
                  className={clsx(
                    "-mb-px flex min-h-11 items-center gap-2 border-b-2 px-3 font-semibold",
                    active ? "border-accent text-fg" : "border-transparent text-muted hover:text-fg",
                  )}
                >
                  {t.label}
                  {count != null && <span className="rounded-full bg-surface px-2 text-xs tabular">{count}</span>}
                </button>
              </li>
            );
          })}
        </ul>
      </nav>

      <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_11rem_11rem]">
        <div>
          <label htmlFor={searchId} className="mb-1.5 block text-sm font-semibold">
            Search
          </label>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden />
            <input
              id={searchId}
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Party, bill no., category or GSTIN"
              className="block min-h-11 w-full rounded-lg border border-border bg-bg pl-9 pr-3 text-base focus:border-fg"
            />
          </div>
        </div>
        <SelectField label="Date" value={range} onChange={(e) => update({ range: e.target.value })}>
          <option value="">All dates</option>
          <option value="this-month">This month</option>
          <option value="last-month">Last month</option>
          <option value="90d">Last 90 days</option>
          <option value="this-fy">This financial year</option>
        </SelectField>
        <SelectField label="Payment" value={status} onChange={(e) => update({ status: e.target.value })}>
          <option value="">Any</option>
          <option value="paid">Paid</option>
          <option value="unpaid">Not yet paid</option>
          <option value="overdue">Overdue</option>
        </SelectField>
      </div>

      {error && (
        <div className="mt-5">
          <Alert>{error}</Alert>
        </div>
      )}

      <div className={clsx("mt-5 transition-opacity", loading && data && "opacity-60")} aria-busy={loading}>
        <p className="mb-3 text-sm text-muted" role="status">
          {!data
            ? "Loading…"
            : data.total
              ? // A rupee total only means something for one type (sales + purchases added together doesn't).
                `${first}–${last} of ${data.total}${kind ? ` · ${formatINR(n(data.total_amount))} total incl. GST` : ""}`
              : ""}
        </p>

        {data && data.total === 0 && (
          <div className="rounded-xl border border-dashed border-border p-10 text-center">
            <p className="font-semibold">No invoices {q || range || status ? "match these filters" : "yet"}</p>
            <p className="mt-1 text-muted">Scan a bill or add one by hand.</p>
          </div>
        )}

        {data && data.total > 0 && (
          <>
            {/* Phones: cards */}
            <ul className="space-y-2 md:hidden">
              {data.items.map((inv) => (
                <li key={inv.id}>
                  <Link href={`/invoices/${inv.id}`} className="block rounded-xl border border-border p-4 hover:bg-surface">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="truncate font-semibold">{party(inv)}</p>
                        <p className="mt-0.5 text-sm text-muted">
                          {formatDate(inv.date)}
                          {inv.invoice_number ? ` · ${inv.invoice_number}` : ""}
                        </p>
                      </div>
                      <p className="shrink-0 font-display tabular">{formatINR(n(inv.grand_total))}</p>
                    </div>
                    <div className="mt-2 flex items-center justify-between gap-2">
                      <KindBadge kind={inv.kind} />
                      <PaymentBadge inv={inv} />
                    </div>
                  </Link>
                </li>
              ))}
            </ul>

            {/* Tablet and up: table */}
            <div className="hidden overflow-hidden rounded-xl border border-border md:block">
              <table className="w-full text-left text-[15px]">
                <caption className="sr-only">Invoices</caption>
                <thead className="bg-surface text-xs uppercase tracking-wider text-muted">
                  <tr>
                    <th scope="col" className="px-4 py-3 font-semibold">Date</th>
                    <th scope="col" className="px-4 py-3 font-semibold">Party</th>
                    <th scope="col" className="hidden px-4 py-3 font-semibold lg:table-cell">Bill no.</th>
                    <th scope="col" className="px-4 py-3 font-semibold">Type</th>
                    <th scope="col" className="hidden px-4 py-3 text-right font-semibold lg:table-cell">GST</th>
                    <th scope="col" className="px-4 py-3 text-right font-semibold">Total</th>
                    <th scope="col" className="px-4 py-3 font-semibold">Payment</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {data.items.map((inv) => (
                    <tr key={inv.id} className="hover:bg-surface/60">
                      <td className="whitespace-nowrap px-4 py-3 text-muted">{formatDate(inv.date)}</td>
                      <th scope="row" className="max-w-56 px-4 py-3 font-semibold">
                        <Link href={`/invoices/${inv.id}`} className="block min-h-6 truncate hover:underline" title={party(inv)}>
                          {party(inv)}
                        </Link>
                        <span className="sr-only">, {PARTY_LABEL[inv.kind]}</span>
                      </th>
                      <td className="hidden max-w-40 truncate px-4 py-3 text-muted lg:table-cell">{inv.invoice_number ?? "—"}</td>
                      <td className="px-4 py-3"><KindBadge kind={inv.kind} /></td>
                      <td className="hidden px-4 py-3 text-right tabular text-muted lg:table-cell">{formatINR(n(inv.tax_total))}</td>
                      <td className="px-4 py-3 text-right font-semibold tabular">{formatINR(n(inv.grand_total))}</td>
                      <td className="whitespace-nowrap px-4 py-3"><PaymentBadge inv={inv} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {pages > 1 && (
              <nav aria-label="Pages" className="mt-4 flex items-center justify-between gap-3">
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => update({ page: String(page - 1) }, false)}
                  className="inline-flex min-h-11 items-center gap-1 rounded-lg border border-border px-3 font-semibold disabled:opacity-40"
                >
                  <ChevronLeft className="size-4" aria-hidden /> Newer
                </button>
                <span className="text-sm text-muted">
                  Page {page} of {pages}
                </span>
                <button
                  type="button"
                  disabled={page >= pages}
                  onClick={() => update({ page: String(page + 1) }, false)}
                  className="inline-flex min-h-11 items-center gap-1 rounded-lg border border-border px-3 font-semibold disabled:opacity-40"
                >
                  Older <ChevronRight className="size-4" aria-hidden />
                </button>
              </nav>
            )}
          </>
        )}
      </div>
    </>
  );
}
