"use client";

// Dashboard card: expected units per product for the next 7 days, from the API's forecast model
// (api/app/services/forecast.py), with the model's measured error shown beside two simple baselines.
import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import type { Forecast } from "@/lib/types";

const SHOWN = 6;
const WEEKDAY = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const weekday = (iso: string) => WEEKDAY[new Date(`${iso}T12:00:00`).getDay()];
const units = (v: number) => (v >= 10 ? Math.round(v) : Math.round(v * 10) / 10).toLocaleString("en-IN");

export function ForecastCard() {
  const [f, setF] = useState<Forecast | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    api<Forecast>("/api/analytics/forecast")
      .then(setF)
      .catch(() => setError(true));
  }, []);

  return (
    <section aria-labelledby="fc-h" className="mt-6 rounded-xl border border-border p-4 sm:p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="fc-h" className="font-display text-lg">
          Next 7 days · expected sales
        </h2>
        {f && f.days.length > 0 && (
          <span className="text-sm text-muted">
            {formatDate(f.days[0], { year: false })} – {formatDate(f.days[f.days.length - 1], { year: false })}
          </span>
        )}
      </div>

      {error && <p className="mt-3 text-muted">The forecast couldn&apos;t be loaded.</p>}
      {!f && !error && <p className="mt-3 text-muted">Working out the forecast…</p>}
      {f?.message && <p className="mt-3 text-muted">{f.message}</p>}

      {f && f.products.length > 0 && (
        <>
          <table className="mt-3 w-full text-[15px]">
            <caption className="sr-only">Expected units sold per product for each of the next 7 days, with the change from the last 7 days</caption>
            <thead>
              <tr className="text-left text-xs text-muted">
                <th className="w-full py-1 font-medium">Product</th>
                <th className="hidden min-w-40 py-1 pr-3 font-medium sm:table-cell" aria-label="Day by day">
                  <span className="grid grid-cols-7 gap-1 text-center" aria-hidden>
                    {f.days.map((d) => (
                      <span key={d}>{weekday(d).slice(0, 2)}</span>
                    ))}
                  </span>
                </th>
                <th className="py-1 text-right font-medium">Next 7 days</th>
                <th className="py-1 text-right font-medium">vs last 7</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {f.products.slice(0, SHOWN).map((p) => {
                const peak = Math.max(...p.daily, 0.1);
                const change = p.last_7 > 0 ? Math.round(((p.next_7 - p.last_7) / p.last_7) * 100) : null;
                return (
                  <tr key={p.product_id}>
                    <td className="max-w-0 py-2.5 pr-3">
                      <span className="block truncate font-medium">{p.name}</span>
                    </td>
                    <td className="hidden min-w-40 py-2.5 pr-3 sm:table-cell">
                      <span className="grid h-8 grid-cols-7 items-end gap-1" aria-hidden>
                        {p.daily.map((v, i) => (
                          <span key={i} className="rounded-sm bg-series-1" style={{ height: `${Math.max(8, (v / peak) * 100)}%` }} title={`${weekday(f.days[i])}: about ${units(v)} ${p.unit}`} />
                        ))}
                      </span>
                      <span className="sr-only">{p.daily.map((v, i) => `${weekday(f.days[i])} ${units(v)}`).join(", ")}</span>
                    </td>
                    <td className="whitespace-nowrap py-2.5 text-right tabular">
                      ≈ {units(p.next_7)} {p.unit}
                    </td>
                    <td className="whitespace-nowrap py-2.5 pl-3 text-right tabular text-sm">
                      {change === null ? (
                        <span className="text-muted">new</span>
                      ) : (
                        <span className="inline-flex items-center gap-0.5">
                          {change >= 0 ? <ArrowUpRight className="size-4 text-positive" aria-hidden /> : <ArrowDownRight className="size-4 text-negative" aria-hidden />}
                          <span className="sr-only">{change >= 0 ? "up" : "down"}</span>
                          {Math.abs(change)}%
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>

          {!f.accuracy && (
            <p className="mt-3 text-xs text-muted">
              Machine-learning forecast (gradient-boosted trees) from your sales history, weekdays and festival weeks. Its
              accuracy is measured once there are 28 days of sales.
            </p>
          )}
          {f.accuracy && (
            <p className="mt-3 text-xs text-muted">
              Machine-learning forecast (gradient-boosted trees) from your sales history, weekdays and festival weeks. Tested on the last{" "}
              {f.accuracy.holdout_days} days, its weekly totals were off by {f.accuracy.wape_model}% on average, against{" "}
              {f.accuracy.wape_average}% for a {f.accuracy.average_days}-day average and {f.accuracy.wape_last_week}% for &ldquo;same as last week&rdquo;.
            </p>
          )}
        </>
      )}
    </section>
  );
}
