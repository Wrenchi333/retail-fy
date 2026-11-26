"use client";

import clsx from "clsx";
import { Search, X } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState } from "react";

import { rateLabel, searchRates, type GstRate } from "@/lib/gstRates";

/** Combobox over the GST rate table (ARIA 1.2 pattern: input + listbox, arrow keys, Enter, Escape). */
export function ProductSearch({
  items,
  selected,
  onSelect,
  disabled,
}: {
  items: GstRate[];
  selected: GstRate | null;
  onSelect: (r: GstRate | null) => void;
  disabled?: boolean;
}) {
  const id = useId();
  const listId = `${id}-list`;
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const refocus = useRef(false);

  // After "clear", put the cursor back in the search box once it has rendered.
  useEffect(() => {
    if (!selected && refocus.current) {
      refocus.current = false;
      inputRef.current?.focus();
    }
  }, [selected]);

  const matches = useMemo(() => (query.trim() ? searchRates(items, query).slice(0, 8) : []), [items, query]);
  const showList = open && matches.length > 0;

  function choose(r: GstRate) {
    onSelect(r);
    setQuery("");
    setOpen(false);
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setOpen(true);
      setActive((a) => Math.min(a + 1, matches.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => Math.max(a - 1, 0));
    } else if (e.key === "Enter" && showList) {
      e.preventDefault();
      choose(matches[active]);
    } else if (e.key === "Escape") {
      setOpen(false);
    }
  }

  if (selected) {
    return (
      <div>
        <p className="mb-1.5 text-sm font-semibold">Product</p>
        <div className="flex min-h-11 items-start gap-3 rounded-lg border border-border bg-surface px-3 py-2">
          <div className="min-w-0 flex-1">
            <p className="font-semibold">{selected.item}</p>
            <p className="text-sm text-muted">
              HSN {selected.hsn} · {rateLabel(selected.rate)}
              {selected.note ? ` · ${selected.note}` : ""}
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              refocus.current = true;
              onSelect(null);
            }}
            className="-mr-2 grid size-11 shrink-0 place-items-center rounded-md text-muted hover:bg-bg hover:text-fg"
            aria-label={`Clear ${selected.item}`}
          >
            <X className="size-4" aria-hidden />
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="relative">
      <label htmlFor={id} className="mb-1.5 block text-sm font-semibold">
        Product <span className="font-normal text-muted">(optional — sets the rate)</span>
      </label>
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden />
        <input
          ref={inputRef}
          id={id}
          type="text"
          role="combobox"
          aria-expanded={showList}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={showList ? `${listId}-${active}` : undefined}
          autoComplete="off"
          placeholder={disabled ? "Loading rates…" : "e.g. ghee, biscuits, chini, 3401"}
          disabled={disabled}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setActive(0);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 120)}
          onKeyDown={onKeyDown}
          className="block min-h-11 w-full rounded-lg border border-border bg-bg pl-9 pr-3 text-base focus:border-fg"
        />
      </div>
      {showList && (
        <ul
          id={listId}
          role="listbox"
          aria-label="Matching items"
          className="absolute inset-x-0 top-full z-20 mt-1 max-h-80 overflow-auto rounded-lg border border-border bg-bg py-1 shadow-lg"
        >
          {matches.map((r, i) => (
            <li
              key={r.id}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => choose(r)}
              onMouseEnter={() => setActive(i)}
              className={clsx("flex min-h-11 cursor-pointer items-center gap-3 px-3 py-2", i === active && "bg-surface")}
            >
              <span className="min-w-0 flex-1">
                <span className="block truncate font-medium">{r.item}</span>
                <span className="block text-xs text-muted">
                  {r.category} · HSN {r.hsn}
                </span>
              </span>
              <span className="font-display text-sm tabular">{rateLabel(r.rate)}</span>
            </li>
          ))}
        </ul>
      )}
      {open && query.trim() && matches.length === 0 && (
        <p className="mt-1 text-sm text-muted" role="status">
          No match — pick a rate below instead.
        </p>
      )}
    </div>
  );
}
