"use client";

import clsx from "clsx";
import { ArrowDown, ArrowUp, Calculator, ExternalLink, Search } from "lucide-react";
import Link from "next/link";
import { useEffect, useId, useMemo, useState } from "react";

import { Alert, PageHeader, SelectField } from "@/components/ui";
import { CBIC_RATES_URL, formatAsOf, loadGstRates, rateLabel, searchRates, type GstRate, type GstRateTable } from "@/lib/gstRates";

function calcHref(r: GstRate) {
  return `/calculator?${new URLSearchParams({ item: r.id, rate: String(r.rate) })}`;
}

function Change({ r }: { r: GstRate }) {
  if (r.previous_rate == null || r.previous_rate === r.rate) return <span className="text-muted">—</span>;
  const down = r.rate < r.previous_rate;
  const Icon = down ? ArrowDown : ArrowUp;
  return (
    <span className={clsx("inline-flex items-center gap-1 tabular", down ? "text-positive" : "text-negative")}>
      <Icon className="size-3.5" aria-hidden />
      <span>
        <span className="sr-only">{down ? "Reduced from" : "Raised from"} </span>
        {rateLabel(r.previous_rate)}
      </span>
    </span>
  );
}

function RateBadge({ rate }: { rate: number }) {
  return (
    <span
      className={clsx(
        "inline-grid min-w-14 place-items-center rounded-md px-2 py-1 font-display text-sm tabular",
        rate === 40 ? "bg-accent text-accent-fg" : rate === 0 ? "bg-surface text-fg" : "bg-fg text-bg",
      )}
    >
      {rateLabel(rate)}
    </span>
  );
}

export function RateTable() {
  const searchId = useId();
  const [table, setTable] = useState<GstRateTable | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [slab, setSlab] = useState<number | "all">("all");
  const [category, setCategory] = useState("");

  useEffect(() => {
    loadGstRates()
      .then(setTable)
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load rates"));
  }, []);

  const rows = useMemo(() => {
    if (!table) return [];
    const filtered = table.items.filter((r) => (slab === "all" || r.rate === slab) && (!category || r.category === category));
    return searchRates(filtered, query);
  }, [table, query, slab, category]);

  return (
    <>
      <PageHeader
        title="GST rates"
        subtitle={
          table?.as_of
            ? `Common retail items under GST 2.0 · rates as of ${formatAsOf(table.as_of)}`
            : "Common retail items under GST 2.0"
        }
      />

      <Alert tone="info">
        A quick reference, not legal advice. Rates depend on the exact HSN code and description — confirm on the{" "}
        <a href={CBIC_RATES_URL} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-semibold underline">
          CBIC GST rate finder <ExternalLink className="size-3.5" aria-hidden />
          <span className="sr-only">(opens in a new tab)</span>
        </a>{" "}
        or with your CA before filing.
      </Alert>

      <div className="mt-5 grid gap-3 md:grid-cols-[minmax(0,1fr)_14rem]">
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
              placeholder="Item, Hindi name or HSN — e.g. ghee, chini, 3401"
              className="block min-h-11 w-full rounded-lg border border-border bg-bg pl-9 pr-3 text-base focus:border-fg"
            />
          </div>
        </div>
        <SelectField label="Category" value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="">All categories</option>
          {table?.categories.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </SelectField>
      </div>

      <fieldset className="mt-3">
        <legend className="sr-only">GST slab</legend>
        <div className="flex flex-wrap gap-2">
          {(["all", ...(table?.slabs ?? [])] as const).map((s) => {
            const on = slab === s;
            return (
              <label
                key={String(s)}
                className={clsx(
                  "grid min-h-11 min-w-14 cursor-pointer place-items-center rounded-full border px-3 text-sm font-semibold tabular has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent",
                  on ? "border-fg bg-fg text-bg" : "border-border hover:border-fg",
                )}
              >
                <input type="radio" name="slab" className="sr-only" checked={on} onChange={() => setSlab(s)} />
                {s === "all" ? "All slabs" : rateLabel(s)}
              </label>
            );
          })}
        </div>
      </fieldset>

      {error && (
        <div className="mt-6">
          <Alert>{error}</Alert>
        </div>
      )}
      {!table && !error && (
        <p className="mt-8 text-muted" role="status">
          Loading rates…
        </p>
      )}

      {table && (
        <>
          <p className="mb-3 mt-5 text-sm text-muted" role="status" aria-live="polite">
            Showing {rows.length} of {table.items.length} items
          </p>

          {rows.length === 0 ? (
            <div className="rounded-xl border border-dashed border-border p-8 text-center text-muted">
              No items match. Try another word, or use the{" "}
              <Link href="/calculator" className="font-semibold text-accent underline">
                calculator
              </Link>{" "}
              with a custom rate.
            </div>
          ) : (
            <>
              {/* Phones: stacked cards */}
              <ul className="space-y-3 md:hidden">
                {rows.map((r) => (
                  <li key={r.id} className="rounded-xl border border-border p-4">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="font-semibold">{r.item}</p>
                        <p className="mt-0.5 text-sm text-muted">
                          {r.category} · HSN {r.hsn}
                        </p>
                      </div>
                      <RateBadge rate={r.rate} />
                    </div>
                    {(r.previous_rate != null || r.note) && (
                      <p className="mt-2 text-sm text-muted">
                        {r.previous_rate != null && (
                          <span className="mr-2">
                            Earlier: <Change r={r} />
                          </span>
                        )}
                        {r.note}
                      </p>
                    )}
                    <Link
                      href={calcHref(r)}
                      className="mt-3 inline-flex min-h-11 items-center gap-2 rounded-lg border border-border px-3 text-sm font-semibold hover:bg-surface"
                    >
                      <Calculator className="size-4" aria-hidden /> Calculate
                    </Link>
                  </li>
                ))}
              </ul>

              {/* Tablet and up: full table */}
              <div className="hidden overflow-hidden rounded-xl border border-border md:block">
                <table className="w-full text-left text-[15px]">
                  <caption className="sr-only">GST rates for common retail items</caption>
                  <thead className="bg-surface text-xs uppercase tracking-wider text-muted">
                    <tr>
                      <th scope="col" className="px-4 py-3 font-semibold">Item</th>
                      <th scope="col" className="px-4 py-3 font-semibold">Category</th>
                      <th scope="col" className="px-4 py-3 font-semibold">HSN</th>
                      <th scope="col" className="px-4 py-3 font-semibold">Rate</th>
                      <th scope="col" className="px-4 py-3 font-semibold">Earlier</th>
                      <th scope="col" className="hidden px-4 py-3 font-semibold lg:table-cell">Note</th>
                      <th scope="col" className="px-4 py-3"><span className="sr-only">Calculate</span></th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {rows.map((r) => (
                      <tr key={r.id} className="align-top hover:bg-surface/60">
                        <th scope="row" className="px-4 py-3 font-semibold">
                          {r.item}
                          {r.note && <span className="mt-0.5 block text-sm font-normal text-muted lg:hidden">{r.note}</span>}
                        </th>
                        <td className="px-4 py-3 text-muted">{r.category}</td>
                        <td className="whitespace-nowrap px-4 py-3 tabular text-muted">{r.hsn}</td>
                        <td className="px-4 py-3"><RateBadge rate={r.rate} /></td>
                        <td className="px-4 py-3"><Change r={r} /></td>
                        <td className="hidden max-w-xs px-4 py-3 text-sm text-muted lg:table-cell">{r.note ?? ""}</td>
                        <td className="px-4 py-2 text-right">
                          <Link
                            href={calcHref(r)}
                            aria-label={`Calculate GST for ${r.item}`}
                            className="inline-flex min-h-11 items-center gap-2 whitespace-nowrap rounded-lg px-3 text-sm font-semibold text-accent hover:bg-accent-soft"
                          >
                            <Calculator className="size-4" aria-hidden /> Calculate
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </>
      )}
    </>
  );
}
