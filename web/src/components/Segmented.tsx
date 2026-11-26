import clsx from "clsx";
import { useId } from "react";

/** Accessible segmented control built on native radio buttons. */
export function Segmented<T extends string>({
  legend,
  value,
  onChange,
  options,
  className,
}: {
  legend: string;
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string; hint?: string }[];
  className?: string;
}) {
  const name = useId();
  return (
    <fieldset className={className}>
      <legend className="mb-1.5 text-sm font-semibold">{legend}</legend>
      <div className="grid grid-flow-col auto-cols-fr gap-1 rounded-lg bg-surface p-1">
        {options.map((o) => (
          <label
            key={o.value}
            className={clsx(
              "flex min-h-11 cursor-pointer flex-col items-center justify-center rounded-md px-2 text-center text-sm font-semibold transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent",
              value === o.value ? "bg-bg text-fg shadow-sm" : "text-muted hover:text-fg",
            )}
          >
            <input
              type="radio"
              name={name}
              value={o.value}
              checked={value === o.value}
              onChange={() => onChange(o.value)}
              className="sr-only"
            />
            <span>{o.label}</span>
            {o.hint && <span className="text-xs font-normal text-muted">{o.hint}</span>}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
