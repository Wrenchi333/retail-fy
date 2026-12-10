"use client";

import clsx from "clsx";
import { ArrowDownRight, ArrowRight, ArrowUpRight, Bot, Plus, ScanLine } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { useSession } from "@/components/AppShell";
import { ChartLegend, PLChart } from "@/components/charts/PLChart";
import { ForecastCard } from "@/components/ForecastCard";
import { KindBadge, PaymentBadge } from "@/components/invoice/badges";
import { Stat } from "@/components/Stat";
import { Alert } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate, MONTHS_LONG } from "@/lib/dates";
import { formatCompactINR, formatINR } from "@/lib/money";
import { n, type Dashboard } from "@/lib/types";

function Change({ now, before, label }: { now: number; before: number; label: string }) {
  if (before === 0 && now === 0) return <span>No data for {label}</span>;
  const diff = now - before;
  const up = diff >= 0;
  const Icon = up ? ArrowUpRight : ArrowDownRight;
  return (
    <span className="inline-flex items-center gap-1">
      <Icon className={clsx("size-4", up ? "text-positive" : "text-negative")} aria-hidden />
      <span className="sr-only">{up ? "Up" : "Down"}</span>
      {formatCompactINR(Math.abs(diff))} vs {label}
    </span>
  );
}

export default function DashboardPage() {
  const { me } = useSession();
  const [d, setD] = useState<Dashboard | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Dashboard>("/api/dashboard")
      .then(setD)
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load the dashboard"));
  }, []);

  const firstName = me.user.full_name.split(" ")[0];
  const month = d ? MONTHS_LONG[Number(d.today.slice(5, 7)) - 1] : "";
  const net = d ? n(d.month.net_profit) : 0;
  const sales = d ? n(d.month.sales) : 0;
  const empty = d && d.latest_invoices.length === 0;

  return (
    <>
      <header className="mb-6">
        <p className="text-muted">
          Namaste, {firstName} · {me.shop.name}
        </p>
        <h1 className="mt-1 font-display text-2xl leading-tight sm:text-4xl">
          {!d
            ? "Loading your numbers…"
            : empty
              ? "Let's add your first bill"
              : sales === 0
                ? `${month} so far: no sales recorded yet`
                : `${month} so far: net ${net < 0 ? "loss" : "profit"} ${formatCompactINR(Math.abs(net))} on ${formatCompactINR(sales)} sales`}
        </h1>
      </header>

      {error && <Alert>{error}</Alert>}

      <div className="grid gap-3 sm:grid-cols-3">
        <Link href="/scan" className="flex min-h-16 items-center gap-3 rounded-xl bg-accent px-4 text-accent-fg hover:brightness-110">
          <ScanLine className="size-6 shrink-0" aria-hidden />
          <span>
            <span className="block font-display">Scan invoice</span>
            <span className="text-sm opacity-85">Photo, PDF or Excel</span>
          </span>
        </Link>
        <Link href="/invoices/new" className="flex min-h-16 items-center gap-3 rounded-xl border border-border px-4 hover:bg-surface">
          <Plus className="size-6 shrink-0" aria-hidden />
          <span>
            <span className="block font-display">Add by hand</span>
            <span className="text-sm text-muted">Sale, purchase or expense</span>
          </span>
        </Link>
        <Link href="/assistant" className="flex min-h-16 items-center gap-3 rounded-xl border border-border px-4 hover:bg-surface">
          <Bot className="size-6 shrink-0" aria-hidden />
          <span>
            <span className="block font-display">Ask assistant</span>
            <span className="text-sm text-muted">GST, profit, loans</span>
          </span>
        </Link>
      </div>

      {d && d.overdue_count > 0 && (
        <div className="mt-4">
          <Alert>
            {d.overdue_count} unpaid {d.overdue_count === 1 ? "bill is" : "bills are"} past the due date.{" "}
            <Link href="/invoices?status=overdue" className="font-semibold underline">
              See overdue
            </Link>
          </Alert>
        </div>
      )}

      {d && (
        <>
          <section aria-label="Key figures" className="mt-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Today's sales" value={formatCompactINR(n(d.today_figures.sales))} note={`${d.today_figures.sale_count} bills`} />
            <Stat
              label={`${month} sales`}
              value={formatCompactINR(sales)}
              note={<Change now={sales} before={n(d.previous_month.sales)} label="last month" />}
            />
            <Stat
              label={net < 0 ? `${month} net loss` : `${month} net profit`}
              value={formatCompactINR(Math.abs(net))}
              tone={net < 0 ? "negative" : undefined}
              note={<Change now={net} before={n(d.previous_month.net_profit)} label="last month" />}
            />
            <Stat
              label={n(d.month.net_gst_payable) < 0 ? "GST credit" : "GST payable"}
              value={formatCompactINR(Math.abs(n(d.month.net_gst_payable)))}
              note={`${month} so far`}
            />
          </section>
          <p className="mt-2 text-xs text-muted">Changes compare with the same days of last month. Amounts are before GST.</p>

          <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
            <section aria-labelledby="six-h" className="min-w-0 rounded-xl border border-border p-4 sm:p-5">
              <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
                <h2 id="six-h" className="font-display text-lg">
                  Last 6 months
                </h2>
                <ChartLegend />
              </div>
              <PLChart
                buckets={d.six_months.buckets}
                height={240}
                summary={`Sales, costs and net profit for the last six months: ${d.six_months.buckets
                  .map((b) => `${b.label} sales ${formatINR(n(b.sales))}, net profit ${formatINR(n(b.net_profit))}`)
                  .join("; ")}.`}
              />
              <Link href="/sales" className="mt-2 inline-flex min-h-11 items-center gap-1 text-sm font-semibold text-accent">
                Full profit &amp; loss <ArrowRight className="size-4" aria-hidden />
              </Link>
            </section>

            <section aria-labelledby="gst-h" className="rounded-xl bg-fg p-5 text-bg">
              <h2 id="gst-h" className="font-display text-lg">
                GST · {month}
              </h2>
              <dl className="mt-4 space-y-3">
                <div className="flex justify-between gap-3">
                  <dt className="opacity-80">Output GST (sales)</dt>
                  <dd className="tabular">{formatINR(n(d.month.output_gst))}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="opacity-80">Input tax credit</dt>
                  <dd className="tabular">− {formatINR(n(d.month.itc))}</dd>
                </div>
                <div className="flex items-baseline justify-between gap-3 border-t border-current/25 pt-3">
                  <dt className="font-semibold">{n(d.month.net_gst_payable) < 0 ? "Credit" : "Net payable"}</dt>
                  <dd className="font-display text-2xl">{formatINR(Math.abs(n(d.month.net_gst_payable)))}</dd>
                </div>
              </dl>
              <p className="mt-4 text-xs opacity-70">Estimate from saved bills — confirm with your CA before filing.</p>
            </section>
          </div>

          <div className="mt-6 grid gap-6 lg:grid-cols-2">
            <section aria-labelledby="top-h" className="rounded-xl border border-border p-4 sm:p-5">
              <h2 id="top-h" className="font-display text-lg">
                Top products · {month}
              </h2>
              {d.top_products.length === 0 ? (
                <p className="mt-3 text-muted">No product sales this month yet.</p>
              ) : (
                <ol className="mt-4 space-y-3">
                  {d.top_products.map((p) => {
                    const share = n(p.revenue) / Math.max(...d.top_products.map((x) => n(x.revenue)));
                    return (
                      <li key={p.product_id}>
                        <div className="flex items-baseline justify-between gap-3 text-[15px]">
                          <span className="min-w-0 truncate font-medium">{p.name}</span>
                          <span className="shrink-0 tabular">{formatINR(n(p.revenue))}</span>
                        </div>
                        <div className="mt-1 h-1.5 rounded-full bg-surface" aria-hidden>
                          <div className="h-full rounded-full bg-series-1" style={{ width: `${Math.max(4, share * 100)}%` }} />
                        </div>
                        <p className="mt-0.5 text-xs text-muted">
                          {Number(p.units_sold).toLocaleString("en-IN")} {p.unit} sold
                          {p.margin_pct != null ? ` · ${Number(p.margin_pct).toFixed(1)}% margin` : ""}
                        </p>
                      </li>
                    );
                  })}
                </ol>
              )}
            </section>

            <section aria-labelledby="latest-h" className="rounded-xl border border-border p-4 sm:p-5">
              <div className="flex items-baseline justify-between">
                <h2 id="latest-h" className="font-display text-lg">
                  Latest invoices
                </h2>
                <Link href="/invoices" className="inline-flex min-h-11 items-center gap-1 text-sm font-semibold text-accent">
                  All <ArrowRight className="size-4" aria-hidden />
                </Link>
              </div>
              <ul className="mt-1 divide-y divide-border">
                {d.latest_invoices.map((inv) => (
                  <li key={inv.id}>
                    <Link href={`/invoices/${inv.id}`} className="flex min-h-14 items-center justify-between gap-3 py-2 hover:bg-surface/60">
                      <span className="min-w-0">
                        <span className="block truncate font-medium">{inv.party_name || inv.expense_category || "—"}</span>
                        <span className="flex items-center gap-2 text-xs text-muted">
                          <KindBadge kind={inv.kind} /> {formatDate(inv.date, { year: false })}
                        </span>
                      </span>
                      <span className="shrink-0 text-right">
                        <span className="block tabular font-semibold">{formatINR(n(inv.grand_total))}</span>
                        <PaymentBadge inv={inv} />
                      </span>
                    </Link>
                  </li>
                ))}
                {empty && <li className="py-3 text-muted">Nothing yet — scan a bill to get started.</li>}
              </ul>
            </section>
          </div>

          {!empty && <ForecastCard />}
        </>
      )}
    </>
  );
}
