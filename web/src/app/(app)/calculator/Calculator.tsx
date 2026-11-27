"use client";

// GST calculator: price × qty at a GST rate, either "before GST" (tax added on top) or "GST inclusive"
// (tax taken out of the price). Same state splits the tax into CGST + SGST; other state is IGST.
// The maths is in lib/gst.ts and works in paise. A rate can be preset from the URL (?rate=5).
import clsx from "clsx";
import { Check, Copy, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useId, useMemo, useState } from "react";

import { ProductSearch } from "@/components/ProductSearch";
import { Segmented } from "@/components/Segmented";
import { calculateGst, GST_SLABS, rupees, type GstBreakdown } from "@/lib/gst";
import { loadGstRates, rateLabel, type GstRate } from "@/lib/gstRates";
import { formatINR } from "@/lib/money";

const inr = (paise: number) => formatINR(rupees(paise), 2);
const pct = (rate: number) => `${rate}%`;

type Mode = "exclusive" | "inclusive";
type Supply = "intra" | "inter";

export function Calculator() {
  const params = useSearchParams();
  const ids = { price: useId(), qty: useId(), custom: useId() };

  const [rates, setRates] = useState<GstRate[]>([]);
  const [ratesError, setRatesError] = useState(false);
  const [product, setProduct] = useState<GstRate | null>(null);
  const [price, setPrice] = useState("");
  const [qty, setQty] = useState("1");
  const [rate, setRate] = useState(() => {
    const r = params.get("rate");
    return r && /^\d{1,3}(\.\d{1,2})?$/.test(r) ? r : "18";
  });
  // A rate that isn't a standard GST slab opens the "custom rate" input instead of the slab buttons.
  const [custom, setCustom] = useState(() => !GST_SLABS.map(String).includes(rate));
  const [mode, setMode] = useState<Mode>("exclusive");
  const [supply, setSupply] = useState<Supply>("intra");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    loadGstRates()
      .then((t) => {
        setRates(t.items);
        const id = params.get("item");
        const match = id ? t.items.find((r) => r.id === id) : null;
        if (match) selectProduct(match);
      })
      .catch(() => setRatesError(true));
    // Prefill once from the URL.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function selectProduct(r: GstRate | null) {
    setProduct(r);
    if (r) {
      setRate(String(r.rate));
      setCustom(!GST_SLABS.includes(r.rate as (typeof GST_SLABS)[number]));
    }
  }

  function chooseRate(r: string) {
    setRate(r);
    setCustom(false);
    if (product && String(product.rate) !== r) setProduct(null);
  }

  const result = useMemo(
    () => calculateGst({ price, qty, rate, inclusive: mode === "inclusive", interState: supply === "inter" }),
    [price, qty, rate, mode, supply],
  );
  const value: GstBreakdown | null = result.ok ? result.value : null;
  const fieldError = !result.ok && (result.field !== "price" || price.trim() !== "") ? result : null;

  async function copy() {
    if (!value) return;
    const lines = [
      product ? `${product.item} (HSN ${product.hsn})` : null,
      `${qty} × ₹${price} ${mode === "inclusive" ? "(GST inclusive)" : "(before GST)"} @ ${pct(value.rate)}`,
      `Before GST: ${inr(value.taxable)}`,
      supply === "intra"
        ? `CGST ${pct(value.rate / 2)}: ${inr(value.cgst)}\nSGST ${pct(value.rate / 2)}: ${inr(value.sgst)}`
        : `IGST ${pct(value.rate)}: ${inr(value.igst)}`,
      `Total GST: ${inr(value.tax)}`,
      `Total: ${inr(value.total)}`,
    ].filter(Boolean);
    try {
      await navigator.clipboard.writeText(lines.join("\n"));
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      /* clipboard blocked: nothing to do */
    }
  }

  function reset() {
    setProduct(null);
    setPrice("");
    setQty("1");
    setRate("18");
    setCustom(false);
    setMode("exclusive");
    setSupply("intra");
  }

  const showPerUnit = value && qty.trim() !== "" && Number(qty) !== 1;

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)] lg:items-start">
      <form className="space-y-5 rounded-xl border border-border p-4 sm:p-6" onSubmit={(e) => e.preventDefault()} noValidate>
        <ProductSearch items={rates} selected={product} onSelect={selectProduct} disabled={!rates.length && !ratesError} />
        {ratesError && <p className="text-sm text-muted">Couldn&apos;t load the rate list — choose a rate below.</p>}

        <div className="grid grid-cols-[minmax(0,2fr)_minmax(0,1fr)] gap-3">
          <div>
            <label htmlFor={ids.price} className="mb-1.5 block text-sm font-semibold">
              Price per unit (₹)
            </label>
            <input
              id={ids.price}
              inputMode="decimal"
              autoComplete="off"
              placeholder="0.00"
              value={price}
              onChange={(e) => setPrice(e.target.value)}
              aria-invalid={fieldError?.field === "price"}
              aria-describedby={fieldError?.field === "price" ? `${ids.price}-err` : undefined}
              className="block min-h-12 w-full rounded-lg border border-border bg-bg px-3 font-display text-xl tabular focus:border-fg"
            />
          </div>
          <div>
            <label htmlFor={ids.qty} className="mb-1.5 block text-sm font-semibold">
              Quantity
            </label>
            <input
              id={ids.qty}
              inputMode="decimal"
              autoComplete="off"
              value={qty}
              onChange={(e) => setQty(e.target.value)}
              aria-invalid={fieldError?.field === "qty"}
              aria-describedby={fieldError?.field === "qty" ? `${ids.qty}-err` : undefined}
              className="block min-h-12 w-full rounded-lg border border-border bg-bg px-3 font-display text-xl tabular focus:border-fg"
            />
          </div>
        </div>
        {fieldError && fieldError.field !== "rate" && (
          <p id={`${fieldError.field === "price" ? ids.price : ids.qty}-err`} className="-mt-3 text-sm text-negative">
            {fieldError.error}
          </p>
        )}

        <fieldset>
          <legend className="mb-1.5 text-sm font-semibold">GST rate</legend>
          <div className="flex flex-wrap gap-2">
            {GST_SLABS.map((s) => {
              const on = !custom && rate === String(s);
              return (
                <label
                  key={s}
                  className={clsx(
                    "grid min-h-11 min-w-14 cursor-pointer place-items-center rounded-full border px-3 font-display text-sm tabular transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent",
                    on ? "border-fg bg-fg text-bg" : "border-border hover:border-fg",
                  )}
                >
                  <input type="radio" name="rate" className="sr-only" checked={on} onChange={() => chooseRate(String(s))} />
                  {s}%
                </label>
              );
            })}
            <label
              className={clsx(
                "grid min-h-11 cursor-pointer place-items-center rounded-full border px-4 text-sm font-semibold has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent",
                custom ? "border-fg bg-fg text-bg" : "border-border hover:border-fg",
              )}
            >
              <input
                type="radio"
                name="rate"
                className="sr-only"
                checked={custom}
                onChange={() => {
                  setCustom(true);
                  setProduct(null);
                }}
              />
              Custom
            </label>
          </div>
          {custom && (
            <div className="mt-3 max-w-40">
              <label htmlFor={ids.custom} className="mb-1.5 block text-sm font-semibold">
                Custom rate (%)
              </label>
              <input
                id={ids.custom}
                inputMode="decimal"
                autoComplete="off"
                value={rate}
                onChange={(e) => setRate(e.target.value)}
                aria-invalid={fieldError?.field === "rate"}
                className="block min-h-11 w-full rounded-lg border border-border bg-bg px-3 tabular focus:border-fg"
              />
              {fieldError?.field === "rate" && <p className="mt-1 text-sm text-negative">{fieldError.error}</p>}
            </div>
          )}
        </fieldset>

        <Segmented
          legend="Price is"
          value={mode}
          onChange={setMode}
          options={[
            { value: "exclusive", label: "Before GST" },
            { value: "inclusive", label: "GST inclusive" },
          ]}
        />
        <Segmented
          legend="Buyer is"
          value={supply}
          onChange={setSupply}
          options={[
            { value: "intra", label: "Within state", hint: "CGST + SGST" },
            { value: "inter", label: "Other state", hint: "IGST" },
          ]}
        />

        <button type="button" onClick={reset} className="inline-flex min-h-11 items-center gap-2 text-sm font-semibold text-muted hover:text-fg">
          <RotateCcw className="size-4" aria-hidden /> Reset
        </button>
      </form>

      <section id="result" aria-labelledby="result-heading" className="scroll-mt-20 rounded-xl bg-fg p-5 text-bg sm:p-6 lg:sticky lg:top-8">
        <div className="flex items-start justify-between gap-3">
          <h2 id="result-heading" className="text-sm font-semibold uppercase tracking-wider opacity-70">
            {mode === "inclusive" ? "Bill total (incl. GST)" : "Total with GST"}
          </h2>
          <button
            type="button"
            onClick={copy}
            disabled={!value}
            className="-mr-2 -mt-2 inline-flex min-h-11 items-center gap-1.5 rounded-md px-3 text-sm font-semibold hover:bg-current/10 disabled:opacity-40"
          >
            {copied ? <Check className="size-4" aria-hidden /> : <Copy className="size-4" aria-hidden />}
            {copied ? "Copied" : "Copy"}
          </button>
        </div>

        <p className="mt-1 break-words font-display text-4xl leading-tight tabular sm:text-5xl" aria-live="polite">
          {value ? inr(value.total) : "₹0.00"}
        </p>
        <p className="mt-1 text-sm opacity-70">
          {value ? `incl. ${inr(value.tax)} GST at ${pct(value.rate)}` : "Enter a price to see the breakdown"}
        </p>

        <dl className="mt-5 divide-y divide-current/15 border-t border-current/15 text-[15px]">
          <Row label="Price before GST" value={value ? inr(value.taxable) : "—"} />
          {supply === "intra" ? (
            <>
              <Row label={`CGST ${value ? pct(value.rate / 2) : ""}`} value={value ? inr(value.cgst) : "—"} />
              <Row label={`SGST ${value ? pct(value.rate / 2) : ""}`} value={value ? inr(value.sgst) : "—"} />
            </>
          ) : (
            <Row label={`IGST ${value ? pct(value.rate) : ""}`} value={value ? inr(value.igst) : "—"} />
          )}
          <Row label="Total GST" value={value ? inr(value.tax) : "—"} />
          <Row label="Total" value={value ? inr(value.total) : "—"} strong />
        </dl>

        {showPerUnit && value && (
          <div className="mt-5 rounded-lg bg-current/10 p-4">
            <p className="text-sm font-semibold uppercase tracking-wider opacity-70">Per unit</p>
            <dl className="mt-2 grid grid-cols-3 gap-2 text-center">
              <Mini label="Before GST" value={inr(value.perUnit.taxable)} />
              <Mini label="GST" value={inr(value.perUnit.tax)} />
              <Mini label="With GST" value={inr(value.perUnit.total)} />
            </dl>
          </div>
        )}

        {product && (
          <p className="mt-4 text-sm opacity-70">
            {product.item}: {rateLabel(product.rate)}
            {product.previous_rate != null ? ` (earlier ${rateLabel(product.previous_rate)})` : ""}.{" "}
            <Link href="/rates" className="underline underline-offset-2">
              See all rates
            </Link>
          </p>
        )}
      </section>

      {/* Phones: keep the answer visible while typing */}
      {value && (
        <a
          href="#result"
          className="fixed inset-x-3 bottom-[calc(4rem+env(safe-area-inset-bottom))] z-20 flex min-h-12 items-center justify-between gap-3 rounded-xl bg-fg px-4 text-bg shadow-lg md:hidden"
        >
          <span className="text-sm opacity-80">GST {inr(value.tax)}</span>
          <span className="font-display text-lg tabular">{inr(value.total)}</span>
        </a>
      )}
      <div className="h-14 md:hidden" aria-hidden />
    </div>
  );
}

function Row({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-2.5">
      <dt className={clsx(strong ? "font-semibold" : "opacity-80")}>{label}</dt>
      <dd className={clsx("tabular", strong && "font-display text-lg")}>{value}</dd>
    </div>
  );
}

function Mini({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs opacity-70">{label}</dt>
      <dd className="break-words font-display text-sm tabular sm:text-base">{value}</dd>
    </div>
  );
}
