"use client";

// Stock in hand per product, worked out from saved bills (bought − sold) plus manual adjustments,
// with "days left" from the sales forecast. Backend: api/app/services/inventory.py.
import clsx from "clsx";
import { useCallback, useEffect, useRef, useState } from "react";

import { Stat } from "@/components/Stat";
import { Alert, Button, PageHeader, SelectField, TextField } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import { formatINR } from "@/lib/money";
import { n, type AdjustReason, type Inventory, type StockLine, type StockStatus } from "@/lib/types";

const REASONS: { value: AdjustReason; label: string; remove: boolean }[] = [
  { value: "opening", label: "Opening stock", remove: false },
  { value: "damaged", label: "Damaged or expired", remove: true },
  { value: "lost", label: "Lost or missing", remove: true },
  { value: "count", label: "Stock count correction", remove: false },
  { value: "other", label: "Other", remove: false },
];

const BADGE: Record<StockStatus, { label: string; className: string }> = {
  out: { label: "Out of stock", className: "bg-accent-soft text-negative" },
  low: { label: "Running low", className: "bg-surface text-negative" },
  ok: { label: "In stock", className: "bg-surface text-positive" },
};

const qty = (v: string) => Number(v).toLocaleString("en-IN", { maximumFractionDigits: 3 });

function DaysLeft({ s }: { s: StockLine }) {
  if (s.status === "out") return <span className="text-muted">—</span>;
  if (s.days_left === null) return <span className="text-muted">{s.expected_daily === null ? "No recent sales" : "—"}</span>;
  return <span>{s.days_left >= 60 ? "60+ days" : `≈ ${Math.max(1, Math.round(s.days_left))} days`}</span>;
}

function AdjustForm({ items, productId, onProduct, onSaved }: {
  items: StockLine[];
  productId: string;
  onProduct: (id: string) => void;
  onSaved: (name: string) => void;
}) {
  const [reason, setReason] = useState<AdjustReason>("opening");
  const [remove, setRemove] = useState(false);
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const product = items.find((i) => i.product_id === productId);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const value = Number(amount);
    if (!product) return setError("Choose a product");
    if (!(value > 0)) return setError("Enter a quantity above 0");
    setSaving(true);
    setError(null);
    try {
      await api("/api/inventory/adjustments", {
        method: "POST",
        json: { product_id: productId, qty: String(remove ? -value : value), reason, note: note.trim() || null },
      });
      setAmount("");
      setNote("");
      onSaved(product.name);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the change");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form id="adjust" onSubmit={submit} className="mt-6 scroll-mt-20 rounded-xl border border-border p-4 sm:p-5" aria-labelledby="adjust-h">
      <h2 id="adjust-h" className="font-display text-lg">Adjust stock</h2>
      <p className="mt-1 text-sm text-muted">For changes no bill shows: stock you had before using the app, damaged or missing items, or a physical count.</p>
      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <SelectField label="Product" value={productId} onChange={(e) => onProduct(e.target.value)}>
          <option value="">Choose…</option>
          {[...items].sort((a, b) => a.name.localeCompare(b.name)).map((i) => (
            <option key={i.product_id} value={i.product_id}>{i.name}</option>
          ))}
        </SelectField>
        <SelectField
          label="Reason"
          value={reason}
          onChange={(e) => {
            const r = REASONS.find((x) => x.value === e.target.value)!;
            setReason(r.value);
            setRemove(r.remove);
          }}
        >
          {REASONS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
        </SelectField>
        <SelectField label="Change" value={remove ? "remove" : "add"} onChange={(e) => setRemove(e.target.value === "remove")}>
          <option value="add">Add to stock</option>
          <option value="remove">Remove from stock</option>
        </SelectField>
        <TextField
          label={`Quantity${product ? ` (${product.unit})` : ""}`}
          type="number"
          inputMode="decimal"
          min="0"
          step="any"
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
          hint={product ? `Now ${qty(product.in_stock)} ${product.unit}` : undefined}
        />
      </div>
      <TextField className="mt-3" label="Note (optional)" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
      {error && <div className="mt-3"><Alert>{error}</Alert></div>}
      <Button type="submit" className="mt-4" loading={saving}>Save change</Button>
    </form>
  );
}

export function InventoryView() {
  const [inv, setInv] = useState<Inventory | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [productId, setProductId] = useState("");
  const formRef = useRef<HTMLDivElement>(null);

  const load = useCallback(() => {
    api<Inventory>("/api/inventory")
      .then(setInv)
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load stock"));
  }, []);
  useEffect(load, [load]);

  function adjust(id: string) {
    setProductId(id);
    setSaved(null);
    formRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  return (
    <>
      <PageHeader title="Inventory" subtitle="Stock in hand from your saved bills: bought − sold, plus your adjustments." />
      {error && <Alert>{error}</Alert>}
      {!inv && !error && <p className="text-muted">Working out your stock…</p>}

      {inv && (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <Stat label="Stock value at cost" value={formatINR(n(inv.stock_value))} note="Average purchase price, before GST" />
            <Stat label="Running low" value={String(inv.low_count)} note="Expected to sell out within 7 days" tone={inv.low_count ? "negative" : undefined} />
            <Stat label="Out of stock" value={String(inv.out_count)} note="Sold more than bought" tone={inv.out_count ? "negative" : undefined} />
          </div>

          {inv.forecast_message && (
            <div className="mt-4">
              <Alert tone="info">Days left needs the sales forecast. {inv.forecast_message}</Alert>
            </div>
          )}

          {inv.items.length === 0 ? (
            <p className="mt-6 text-muted">No products yet. They appear here once you save a purchase or sale bill.</p>
          ) : (
            <div className="mt-6 overflow-x-auto rounded-xl border border-border">
              <table className="w-full text-[15px]">
                <caption className="sr-only">Stock in hand per product, most urgent first</caption>
                <thead>
                  <tr className="border-b border-border text-left text-xs text-muted">
                    <th className="px-3 py-2 font-medium">Product</th>
                    <th className="px-3 py-2 text-right font-medium">In stock</th>
                    <th className="px-3 py-2 font-medium">Days left</th>
                    <th className="hidden px-3 py-2 text-right font-medium sm:table-cell">Value</th>
                    <th className="hidden px-3 py-2 font-medium md:table-cell">Last sold</th>
                    <th className="px-3 py-2"><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {inv.items.map((s) => (
                    <tr key={s.product_id}>
                      <td className="px-3 py-2.5">
                        <span className="block font-medium">{s.name}</span>
                        <span className={clsx("mt-0.5 inline-block rounded px-1.5 text-xs font-semibold", BADGE[s.status].className)}>
                          {BADGE[s.status].label}
                        </span>
                      </td>
                      <td className={clsx("whitespace-nowrap px-3 py-2.5 text-right tabular", n(s.in_stock) <= 0 && "text-negative")}>
                        {qty(s.in_stock)} {s.unit}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5"><DaysLeft s={s} /></td>
                      <td className="hidden whitespace-nowrap px-3 py-2.5 text-right tabular sm:table-cell">
                        {s.stock_value === null ? <span className="text-muted">—</span> : formatINR(n(s.stock_value))}
                      </td>
                      <td className="hidden whitespace-nowrap px-3 py-2.5 md:table-cell">
                        {s.last_sold ? formatDate(s.last_sold) : <span className="text-muted">Never</span>}
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        <Button variant="secondary" className="min-h-9 px-3 text-sm" onClick={() => adjust(s.product_id)} aria-label={`Adjust stock of ${s.name}`}>
                          Adjust
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {inv.items.length > 0 && (
            <div ref={formRef}>
              {saved && <div className="mt-6"><Alert tone="success">Stock of {saved} updated.</Alert></div>}
              <AdjustForm
                items={inv.items}
                productId={productId}
                onProduct={setProductId}
                onSaved={(name) => {
                  setSaved(name);
                  load();
                }}
              />
            </div>
          )}
        </>
      )}
    </>
  );
}
