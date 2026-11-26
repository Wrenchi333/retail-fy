import clsx from "clsx";

/** KPI tile. Hero figures use proportional digits (tabular only where numbers align in columns). */
export function Stat({
  label,
  value,
  note,
  tone,
  className,
}: {
  label: string;
  value: string;
  note?: React.ReactNode;
  tone?: "positive" | "negative";
  className?: string;
}) {
  return (
    <div className={clsx("min-w-0 rounded-xl border border-border p-4", className)}>
      <p className="text-sm font-semibold text-muted">{label}</p>
      <p className={clsx("mt-1 break-words font-display text-2xl leading-tight sm:text-[1.7rem]", tone === "negative" && "text-negative")}>{value}</p>
      {note && <p className="mt-1 text-sm text-muted">{note}</p>}
    </div>
  );
}
