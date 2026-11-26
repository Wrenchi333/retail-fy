"use client";

import { Bar, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { formatCompactINR, formatINR } from "@/lib/money";
import { n, type Bucket } from "@/lib/types";

type Row = { label: string; sales: number; purchases: number; expenses: number; costs: number; net: number; margin: string | null };

const SERIES = [
  { key: "sales", name: "Sales", color: "var(--series-1)", mark: "bar" },
  { key: "costs", name: "Costs", color: "var(--series-2)", mark: "bar" },
  { key: "net", name: "Net profit", color: "var(--series-3)", mark: "line" },
] as const;

export function ChartLegend() {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted" aria-label="Legend">
      {SERIES.map((s) => (
        <li key={s.key} className="flex items-center gap-1.5">
          {s.mark === "bar" ? (
            <span className="inline-block size-2.5 rounded-sm" style={{ background: s.color }} aria-hidden />
          ) : (
            <span className="inline-block h-0.5 w-4 rounded" style={{ background: s.color }} aria-hidden />
          )}
          {s.name}
          {s.key === "costs" && <span className="text-xs">(purchases + expenses)</span>}
        </li>
      ))}
    </ul>
  );
}

function Tip({ active, payload }: { active?: boolean; payload?: { payload: Row }[] }) {
  if (!active || !payload?.length) return null;
  const r = payload[0].payload;
  return (
    <div className="min-w-48 rounded-lg border border-border bg-bg px-3 py-2 text-sm shadow-lg">
      <p className="mb-1 font-semibold">{r.label}</p>
      <dl className="space-y-0.5 tabular">
        <TipRow color="var(--series-1)" label="Sales" value={r.sales} />
        <TipRow color="var(--series-2)" label="Purchases" value={r.purchases} />
        <TipRow color="var(--series-2)" label="Expenses" value={r.expenses} />
        <TipRow color="var(--series-3)" label="Net profit" value={r.net} line />
      </dl>
      {r.margin != null && <p className="mt-1 text-muted">Margin {r.margin}%</p>}
    </div>
  );
}

function TipRow({ color, label, value, line }: { color: string; label: string; value: number; line?: boolean }) {
  return (
    <div className="flex items-center justify-between gap-4">
      <dt className="flex items-center gap-1.5 text-muted">
        <span className={line ? "h-0.5 w-3 rounded" : "size-2 rounded-sm"} style={{ background: color }} aria-hidden />
        {label}
      </dt>
      <dd className="text-fg">{formatINR(value)}</dd>
    </div>
  );
}

/** Grouped bars (sales vs costs) with a net-profit line on one rupee axis. Values are also in the statement table. */
export function PLChart({ buckets, height = 300, summary }: { buckets: Bucket[]; height?: number; summary: string }) {
  const rows: Row[] = buckets.map((b) => ({
    label: b.label,
    sales: n(b.sales),
    purchases: n(b.purchases),
    expenses: n(b.expenses),
    costs: n(b.purchases) + n(b.expenses),
    net: n(b.net_profit),
    margin: b.margin_pct,
  }));
  const hasNegative = rows.some((r) => r.net < 0);
  return (
    <figure className="m-0">
      <figcaption className="sr-only">{summary}</figcaption>
      <div style={{ height }} aria-hidden>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={rows} margin={{ top: 8, right: 4, left: 0, bottom: 0 }} barGap={2} barCategoryGap="22%">
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis
              dataKey="label"
              tickLine={false}
              axisLine={false}
              tick={{ fill: "var(--muted)", fontSize: 12 }}
              interval="preserveStartEnd"
              minTickGap={14}
              height={24}
            />
            <YAxis
              tickFormatter={(v: number) => formatCompactINR(v)}
              tickLine={false}
              axisLine={false}
              tick={{ fill: "var(--muted)", fontSize: 12 }}
              width={56}
            />
            {hasNegative && <ReferenceLine y={0} stroke="var(--muted)" strokeOpacity={0.6} />}
            <Tooltip content={<Tip />} cursor={{ fill: "var(--surface)" }} isAnimationActive={false} />
            <Bar dataKey="sales" name="Sales" fill="var(--series-1)" radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
            <Bar dataKey="costs" name="Costs" fill="var(--series-2)" radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
            <Line
              dataKey="net"
              name="Net profit"
              type="linear"
              stroke="var(--series-3)"
              strokeWidth={2}
              dot={rows.length <= 12 ? { r: 4, strokeWidth: 2, stroke: "var(--bg)", fill: "var(--series-3)" } : false}
              activeDot={{ r: 5, strokeWidth: 2, stroke: "var(--bg)", fill: "var(--series-3)" }}
              isAnimationActive={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}
