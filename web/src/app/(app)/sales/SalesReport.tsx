"use client";

// Sales & P&L page: profit and loss for a daily / weekly / monthly / financial-year period (chosen in the
// URL as ?period=…), the GST position, a statement table and product performance. Figures come from
// api/app/services/analytics.py as decimal strings; profit is cash-basis (sales − purchases − expenses).
import clsx from "clsx";
import { Download } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { ChartLegend, PLChart } from "@/components/charts/PLChart";
import { Segmented } from "@/components/Segmented";
import { Stat } from "@/components/Stat";
import { Alert, PageHeader, SelectField } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import { formatCompactINR, formatINR } from "@/lib/money";
import { n, type Bucket, type Figures, type Period, type PL, type ProductStat } from "@/lib/types";

const PERIODS: { value: Period; label: string; hint: string }[] = [
  { value: "daily", label: "Daily", hint: "30 days" },
  { value: "weekly", label: "Weekly", hint: "12 weeks" },
  { value: "monthly", label: "Monthly", hint: "12 months" },
  { value: "annual", label: "Annual", hint: "Apr–Mar" },
];

const inr = (v: string | number) => formatINR(typeof v === "number" ? v : n(v));
const pct = (v: string | null) => (v == null ? "—" : `${Number(v).toFixed(1)}%`);

export function SalesReport() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const p = params.get("period");
  const period: Period = PERIODS.some((x) => x.value === p) ? (p as Period) : "monthly";

  const [pl, setPl] = useState<PL | null>(null);
  const [products, setProducts] = useState<ProductStat[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // `live` ignores a slow reply after the user has already switched to another period.
    let live = true;
    setLoading(true);
    // Load the P&L first, then the products for exactly the same date range.
    api<PL>(`/api/analytics/pl?period=${period}`)
      .then((res) => {
        if (!live) return;
        setPl(res);
        setError(null);
        return api<{ products: ProductStat[] }>(`/api/analytics/products?from=${res.start}&to=${res.end}`).then(
          (r) => live && setProducts(r.products),
        );
      })
      .catch((e) => live && setError(e instanceof Error ? e.message : "Could not load the report"))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [period]);

  const t = pl?.totals;
  const range = pl ? `${formatDate(pl.start)} – ${formatDate(pl.end)}` : "";

  return (
    <>
      <PageHeader title="Sales & profit" subtitle={range ? `${range} · amounts before GST` : "Amounts before GST"} />

      <div className="flex flex-wrap items-end justify-between gap-3">
        <Segmented
          legend="Period"
          value={period}
          onChange={(v) => router.replace(`${pathname}?period=${v}`, { scroll: false })}
          options={PERIODS}
          className="w-full max-w-xl"
        />
        <div className="flex gap-2">
          {(["csv", "xlsx"] as const).map((f) => (
            <a
              key={f}
              href={`/api/analytics/pl/export?period=${period}&format=${f}`}
              download
              className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-border px-3 text-sm font-semibold hover:bg-surface"
            >
              <Download className="size-4" aria-hidden /> {f === "csv" ? "CSV" : "Excel"}
            </a>
          ))}
        </div>
      </div>

      {error && (
        <div className="mt-5">
          <Alert>{error}</Alert>
        </div>
      )}

      <div className={clsx("transition-opacity", loading && pl && "opacity-60")} aria-busy={loading}>
        {t && (
          <div className="mt-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Sales" value={formatCompactINR(n(t.sales))} note={`${t.sale_count.toLocaleString("en-IN")} bills`} />
            <Stat label="Gross profit" value={formatCompactINR(n(t.gross_profit))} note="Sales − purchases" tone={n(t.gross_profit) < 0 ? "negative" : undefined} />
            <Stat
              label={n(t.net_profit) < 0 ? "Net loss" : "Net profit"}
              value={formatCompactINR(n(t.net_profit))}
              note={`Margin ${pct(t.margin_pct)}`}
              tone={n(t.net_profit) < 0 ? "negative" : undefined}
            />
            <Stat
              label={n(t.net_gst_payable) < 0 ? "GST credit" : "Net GST payable"}
              value={formatCompactINR(Math.abs(n(t.net_gst_payable)))}
              note={`Output ${formatCompactINR(n(t.output_gst))} − ITC ${formatCompactINR(n(t.itc))}`}
            />
          </div>
        )}

        {pl && (
          <section aria-labelledby="chart-h" className="mt-6 rounded-xl border border-border p-4 sm:p-5">
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
              <h2 id="chart-h" className="font-display text-lg">
                Sales vs costs
              </h2>
              <ChartLegend />
            </div>
            <PLChart buckets={pl.buckets} summary={chartSummary(pl)} />
          </section>
        )}

        {pl && t && <Statement pl={pl} totals={t} />}

        {pl && t && (
          <section aria-labelledby="gst-h" className="mt-6 grid gap-3 rounded-xl border border-border p-4 sm:grid-cols-3 sm:p-5">
            <h2 id="gst-h" className="font-display text-lg sm:col-span-3">
              GST for this range
            </h2>
            <GstFig label="Output GST (on sales)" value={inr(t.output_gst)} />
            <GstFig label="Input tax credit" value={inr(t.itc)} note="GST on bills from registered suppliers" />
            <GstFig
              label={n(t.net_gst_payable) < 0 ? "Credit carried forward" : "Net GST payable"}
              value={inr(Math.abs(n(t.net_gst_payable)))}
              strong
            />
            <p className="text-sm text-muted sm:col-span-3">
              An estimate from your saved bills. Check GSTR-1/3B figures with your CA or on the GST portal before filing.
            </p>
          </section>
        )}

        {products && pl && <ProductPerformance products={products} />}

        <p className="mt-6 text-sm text-muted">
          Profit here is <strong>sales − purchases − expenses</strong> for the period (no opening/closing stock adjustment), so a
          month with heavy stocking-up shows lower profit. GST you can&apos;t claim back counts as a cost.
        </p>
      </div>
    </>
  );
}

function chartSummary(pl: PL): string {
  const best = pl.buckets.reduce<Bucket | null>((b, x) => (!b || n(x.sales) > n(b.sales) ? x : b), null);
  const t = pl.totals;
  const unit = { daily: "day", weekly: "week", monthly: "month", annual: "financial year" }[pl.period];
  return `Sales, costs and net profit by ${unit}. Total sales ${formatINR(
    n(t.sales),
  )}, net profit ${formatINR(n(t.net_profit))}.${best && n(best.sales) > 0 ? ` Highest sales: ${best.label}, ${formatINR(n(best.sales))}.` : ""} All values are in the statement table below.`;
}

function GstFig({ label, value, note, strong }: { label: string; value: string; note?: string; strong?: boolean }) {
  return (
    <div className={clsx("rounded-lg p-3", strong ? "bg-fg text-bg" : "bg-surface")}>
      <p className={clsx("text-sm", strong ? "opacity-80" : "text-muted")}>{label}</p>
      <p className="font-display text-xl">{value}</p>
      {note && <p className="text-xs text-muted">{note}</p>}
    </div>
  );
}

function Statement({ pl, totals }: { pl: PL; totals: Figures }) {
  const rows = [...pl.buckets].reverse(); // newest first
  const neg = (v: string) => (n(v) < 0 ? "text-negative" : undefined);
  return (
    <section aria-labelledby="stmt-h" className="mt-6">
      <h2 id="stmt-h" className="mb-3 font-display text-lg">
        Statement
      </h2>

      {/* Phones / tablets: cards */}
      <ul className="space-y-2 lg:hidden">
        <li className="rounded-xl bg-fg p-4 text-bg">
          <StmtCard label="Total" f={totals} inverse />
        </li>
        {rows.map((b) => (
          <li key={b.start} className="rounded-xl border border-border p-4">
            <StmtCard label={b.label} f={b} />
          </li>
        ))}
      </ul>

      {/* Desktop: table */}
      <div className="hidden overflow-hidden rounded-xl border border-border lg:block">
        <table className="w-full text-right text-sm tabular">
          <caption className="sr-only">Profit and loss statement, {pl.period}, newest first, with a totals row</caption>
          <thead className="bg-surface text-xs uppercase tracking-wider text-muted">
            <tr>
              <th scope="col" className="px-3 py-3 text-left font-semibold">Period</th>
              <th scope="col" className="px-3 py-3 font-semibold">Sales</th>
              <th scope="col" className="px-3 py-3 font-semibold">Purchases</th>
              <th scope="col" className="px-3 py-3 font-semibold">Expenses</th>
              <th scope="col" className="hidden px-3 py-3 font-semibold xl:table-cell">Gross profit</th>
              <th scope="col" className="px-3 py-3 font-semibold">Net profit</th>
              <th scope="col" className="px-3 py-3 font-semibold">Margin</th>
              <th scope="col" className="hidden px-3 py-3 font-semibold xl:table-cell">Output GST</th>
              <th scope="col" className="hidden px-3 py-3 font-semibold xl:table-cell">ITC</th>
              <th scope="col" className="px-3 py-3 font-semibold">Net GST</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rows.map((b) => (
              <tr key={b.start} className="hover:bg-surface/60">
                <th scope="row" className="whitespace-nowrap px-3 py-2.5 text-left font-semibold">{b.label}</th>
                <td className="px-3 py-2.5">{inr(b.sales)}</td>
                <td className="px-3 py-2.5">{inr(b.purchases)}</td>
                <td className="px-3 py-2.5">{inr(b.expenses)}</td>
                <td className={clsx("hidden px-3 py-2.5 xl:table-cell", neg(b.gross_profit))}>{inr(b.gross_profit)}</td>
                <td className={clsx("px-3 py-2.5 font-semibold", neg(b.net_profit))}>{inr(b.net_profit)}</td>
                <td className={clsx("px-3 py-2.5", neg(b.net_profit))}>{pct(b.margin_pct)}</td>
                <td className="hidden px-3 py-2.5 xl:table-cell">{inr(b.output_gst)}</td>
                <td className="hidden px-3 py-2.5 xl:table-cell">{inr(b.itc)}</td>
                <td className="px-3 py-2.5">{inr(b.net_gst_payable)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot className="border-t-2 border-fg font-semibold">
            <tr>
              <th scope="row" className="px-3 py-3 text-left">Total</th>
              <td className="px-3 py-3">{inr(totals.sales)}</td>
              <td className="px-3 py-3">{inr(totals.purchases)}</td>
              <td className="px-3 py-3">{inr(totals.expenses)}</td>
              <td className={clsx("hidden px-3 py-3 xl:table-cell", neg(totals.gross_profit))}>{inr(totals.gross_profit)}</td>
              <td className={clsx("px-3 py-3", neg(totals.net_profit))}>{inr(totals.net_profit)}</td>
              <td className="px-3 py-3">{pct(totals.margin_pct)}</td>
              <td className="hidden px-3 py-3 xl:table-cell">{inr(totals.output_gst)}</td>
              <td className="hidden px-3 py-3 xl:table-cell">{inr(totals.itc)}</td>
              <td className="px-3 py-3">{inr(totals.net_gst_payable)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </section>
  );
}

function StmtCard({ label, f, inverse }: { label: string; f: Figures; inverse?: boolean }) {
  const loss = n(f.net_profit) < 0;
  return (
    <>
      <div className="flex items-baseline justify-between gap-3">
        <p className="font-semibold">{label}</p>
        <p className={clsx("font-display tabular", loss && !inverse && "text-negative")}>
          {loss ? "Loss " : ""}
          {inr(Math.abs(n(f.net_profit)))}
        </p>
      </div>
      <dl className={clsx("mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-sm tabular sm:grid-cols-4", inverse ? "opacity-90" : "text-muted")}>
        <KV k="Sales" v={inr(f.sales)} />
        <KV k="Purchases" v={inr(f.purchases)} />
        <KV k="Expenses" v={inr(f.expenses)} />
        <KV k="Margin" v={pct(f.margin_pct)} />
        <KV k="Gross profit" v={inr(f.gross_profit)} />
        <KV k="Output GST" v={inr(f.output_gst)} />
        <KV k="ITC" v={inr(f.itc)} />
        <KV k="Net GST" v={inr(f.net_gst_payable)} />
      </dl>
    </>
  );
}

function KV({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-2 sm:block">
      <dt>{k}</dt>
      <dd className="text-fg sm:font-semibold">{v}</dd>
    </div>
  );
}

type SortKey = "revenue" | "gross_profit" | "margin_pct" | "units_sold";

function ProductPerformance({ products }: { products: ProductStat[] }) {
  const [sort, setSort] = useState<SortKey>("revenue");
  const sorted = useMemo(
    () => [...products].sort((a, b) => (b[sort] == null ? -Infinity : n(b[sort])) - (a[sort] == null ? -Infinity : n(a[sort]))),
    [products, sort],
  );
  const withMargin = products.filter((p) => p.margin_pct != null && p.gross_profit != null);
  const top = [...withMargin].sort((a, b) => n(b.gross_profit) - n(a.gross_profit)).slice(0, 5);
  const bottom = [...withMargin].sort((a, b) => n(a.margin_pct) - n(b.margin_pct)).slice(0, 5);

  if (!products.length) {
    return (
      <section className="mt-6 rounded-xl border border-dashed border-border p-8 text-center text-muted">
        No product sales in this range yet.
      </section>
    );
  }

  return (
    <section aria-labelledby="prod-h" className="mt-8">
      <h2 id="prod-h" className="font-display text-xl">
        Products
      </h2>
      <p className="mt-1 text-sm text-muted">Average prices are before GST. Buy price falls back to earlier purchases when none fall in this range.</p>

      <div className="mt-4 grid gap-3 md:grid-cols-2">
        <Performers title="Top earners" subtitle="Highest estimated gross profit" items={top} metric={(p) => inr(p.gross_profit ?? "0")} />
        <Performers title="Lowest margins" subtitle="Check prices or supplier rates" items={bottom} metric={(p) => pct(p.margin_pct)} />
      </div>

      <div className="mt-5 flex items-end justify-between gap-3">
        <p className="text-sm text-muted">{products.length} products sold</p>
        <SelectField label="Sort by" value={sort} onChange={(e) => setSort(e.target.value as SortKey)} className="w-48">
          <option value="revenue">Revenue</option>
          <option value="gross_profit">Gross profit</option>
          <option value="margin_pct">Margin %</option>
          <option value="units_sold">Units sold</option>
        </SelectField>
      </div>

      <ul className="mt-3 space-y-2 md:hidden">
        {sorted.map((p) => (
          <li key={p.product_id} className="rounded-xl border border-border p-4">
            <div className="flex items-baseline justify-between gap-3">
              <p className="min-w-0 font-semibold">{p.name}</p>
              <p className="shrink-0 font-display tabular">{inr(p.revenue)}</p>
            </div>
            <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-sm tabular text-muted">
              <KV k="Units sold" v={`${Number(p.units_sold).toLocaleString("en-IN")} ${p.unit}`} />
              <KV k="Margin" v={pct(p.margin_pct)} />
              <KV k="Avg buy" v={p.avg_buy ? formatINR(n(p.avg_buy), 2) : "—"} />
              <KV k="Avg sell" v={p.avg_sell ? formatINR(n(p.avg_sell), 2) : "—"} />
            </dl>
          </li>
        ))}
      </ul>

      <div className="mt-3 hidden overflow-hidden rounded-xl border border-border md:block">
        <table className="w-full text-right text-sm tabular">
          <caption className="sr-only">Product performance</caption>
          <thead className="bg-surface text-xs uppercase tracking-wider text-muted">
            <tr>
              <th scope="col" className="px-3 py-3 text-left font-semibold">Product</th>
              <th scope="col" className="px-3 py-3 font-semibold">Units</th>
              <th scope="col" className="px-3 py-3 font-semibold">Revenue</th>
              <th scope="col" className="hidden px-3 py-3 font-semibold lg:table-cell">Avg buy</th>
              <th scope="col" className="hidden px-3 py-3 font-semibold lg:table-cell">Avg sell</th>
              <th scope="col" className="px-3 py-3 font-semibold">Margin</th>
              <th scope="col" className="px-3 py-3 font-semibold">Gross profit</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {sorted.map((p) => (
              <tr key={p.product_id} className="hover:bg-surface/60">
                <th scope="row" className="px-3 py-2.5 text-left font-semibold">{p.name}</th>
                <td className="px-3 py-2.5">{Number(p.units_sold).toLocaleString("en-IN")}</td>
                <td className="px-3 py-2.5">{inr(p.revenue)}</td>
                <td className="hidden px-3 py-2.5 lg:table-cell">{p.avg_buy ? formatINR(n(p.avg_buy), 2) : "—"}</td>
                <td className="hidden px-3 py-2.5 lg:table-cell">{p.avg_sell ? formatINR(n(p.avg_sell), 2) : "—"}</td>
                <td className="px-3 py-2.5">{pct(p.margin_pct)}</td>
                <td className="px-3 py-2.5">{p.gross_profit ? inr(p.gross_profit) : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Performers({ title, subtitle, items, metric }: { title: string; subtitle: string; items: ProductStat[]; metric: (p: ProductStat) => string }) {
  return (
    <div className="rounded-xl border border-border p-4">
      <h3 className="font-semibold">{title}</h3>
      <p className="text-sm text-muted">{subtitle}</p>
      <ol className="mt-3 space-y-2">
        {items.map((p, i) => (
          <li key={p.product_id} className="flex items-baseline justify-between gap-3">
            <span className="min-w-0">
              <span className="mr-2 text-muted tabular">{i + 1}.</span>
              {p.name}
            </span>
            <span className="shrink-0 font-semibold tabular">{metric(p)}</span>
          </li>
        ))}
        {!items.length && <li className="text-sm text-muted">Not enough purchase data yet.</li>}
      </ol>
    </div>
  );
}
