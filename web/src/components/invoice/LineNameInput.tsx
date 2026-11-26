"use client";

import clsx from "clsx";
import { useEffect, useId, useRef, useState } from "react";

import { api } from "@/lib/api";
import type { Product } from "@/lib/types";

/** Free-text item name with suggestions from the shop's products (ARIA combobox). */
export function LineNameInput({
  value,
  onChange,
  onPick,
  suggest,
  label,
  labelClassName,
  error,
  id: idProp,
}: {
  value: string;
  onChange: (v: string) => void;
  onPick: (p: Product) => void;
  suggest: boolean;
  label: string;
  labelClassName?: string;
  error?: string;
  id?: string;
}) {
  const autoId = useId();
  const id = idProp ?? autoId;
  const listId = `${id}-list`;
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<Product[]>([]);
  const [active, setActive] = useState(0);
  const typed = useRef(false);

  useEffect(() => {
    if (!suggest || !typed.current || value.trim().length < 2) {
      setItems([]);
      return;
    }
    const t = setTimeout(() => {
      api<Product[]>(`/api/products?${new URLSearchParams({ q: value, limit: "6" })}`)
        .then((ps) => {
          setItems(ps.filter((p) => p.name.toLowerCase() !== value.trim().toLowerCase()));
          setActive(0);
        })
        .catch(() => setItems([]));
    }, 200);
    return () => clearTimeout(t);
  }, [value, suggest]);

  const show = open && items.length > 0;

  function pick(p: Product) {
    typed.current = false;
    onPick(p);
    setOpen(false);
    setItems([]);
  }

  return (
    <div className="relative">
      <label htmlFor={id} className={clsx("mb-1 block text-sm font-semibold", labelClassName)}>
        {label}
      </label>
      <input
        id={id}
        role="combobox"
        aria-expanded={show}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={show ? `${listId}-${active}` : undefined}
        aria-invalid={!!error}
        autoComplete="off"
        value={value}
        onChange={(e) => {
          typed.current = true;
          onChange(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 120)}
        onKeyDown={(e) => {
          if (!show) return;
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setActive((a) => Math.min(a + 1, items.length - 1));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((a) => Math.max(a - 1, 0));
          } else if (e.key === "Enter") {
            e.preventDefault();
            pick(items[active]);
          } else if (e.key === "Escape") setOpen(false);
        }}
        className={clsx(
          "block min-h-11 w-full rounded-lg border bg-bg px-3 text-base",
          error ? "border-negative" : "border-border focus:border-fg",
        )}
      />
      {show && (
        <ul id={listId} role="listbox" aria-label="Your products" className="absolute inset-x-0 top-full z-20 mt-1 rounded-lg border border-border bg-bg py-1 shadow-lg">
          {items.map((p, i) => (
            <li
              key={p.id}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => pick(p)}
              onMouseEnter={() => setActive(i)}
              className={clsx("flex min-h-11 cursor-pointer flex-col justify-center px-3 py-1.5", i === active && "bg-surface")}
            >
              <span className="font-medium">{p.name}</span>
              <span className="text-xs text-muted">
                {[p.hsn && `HSN ${p.hsn}`, p.default_gst_percent != null && `${Number(p.default_gst_percent)}% GST`, p.unit]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
            </li>
          ))}
        </ul>
      )}
      {error && <p className="mt-1 text-sm text-negative">{error}</p>}
    </div>
  );
}
